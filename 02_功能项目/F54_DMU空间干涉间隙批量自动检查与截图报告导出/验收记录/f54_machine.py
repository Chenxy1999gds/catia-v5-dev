
import csv
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import win32com.client as win32

PROJECT = Path(__file__).resolve().parents[1]
BASE = PROJECT / "测试样件"
MACRO = PROJECT / "源码" / "F54_DMUClashReport.CATScript"
RECORD = PROJECT / "验收记录"
PARTS = [
    ("Housing", (100, 60, 40), (0, 0, 0), (87, 132, 178)),
    ("PinClash", (36, 20, 20), (94, 20, 10), (210, 65, 52)),
    ("PlateContact", (60, 40, 12), (10, 10, 40), (62, 174, 107)),
    ("BracketClearance", (40, 20, 30), (20, 62.5, 5), (229, 176, 44)),
    ("FarSensor", (20, 20, 20), (180, 0, 0), (148, 90, 186)),
]
PRODUCTS = ["F54_SubAsm_Drive", "F54_SubAsm_Cover", "F54_ClashBenchmark"]


def log(*values):
    print(*values, flush=True)


def model_paths(folder):
    return [folder / f"F54_{name}.CATPart" for name, *_ in PARTS] + [
        folder / f"{name}.CATProduct" for name in PRODUCTS
    ]


def make(catia, folder):
    paths = model_paths(folder)
    docs = catia.Documents
    for path, (name, (x, y, z), _, color) in zip(paths, PARTS):
        doc = docs.Add("Part")
        part = doc.Part
        doc.Product.PartNumber = "F54_" + name
        sketch = part.MainBody.Sketches.Add(part.OriginElements.PlaneXY)
        factory = sketch.OpenEdition()
        points = [(0, 0), (x, 0), (x, y), (0, y)]
        for first, second in zip(points, points[1:] + points[:1]):
            factory.CreateLine(*first, *second)
        sketch.CloseEdition()
        part.InWorkObject = sketch
        part.ShapeFactory.AddNewPad(sketch, z)
        part.Update()
        sel = doc.Selection
        sel.Add(part.MainBody)
        sel.VisProperties.SetRealColor(*color, 1)
        sel.Clear()
        doc.SaveAs(str(path))
        log("made", path.name)
    for path, members in zip(paths[5:], [(0, 1), (2, 3), (5, 6, 4)]):
        doc = docs.Add("Product")
        doc.Product.PartNumber = path.stem
        for index in members:
            component = doc.Product.Products.AddExternalComponent(docs.Item(paths[index].name))
            xyz = PARTS[index][2] if index < 5 else (0, 0, 0)
            component.Move.Apply((1., 0., 0., 0., 1., 0., 0., 0., 1., *map(float, xyz)))
        doc.Product.Update()
        doc.SaveAs(str(path))
        log("made", path.name)


def walk(product):
    for index in range(1, product.Products.Count + 1):
        child = product.Products.Item(index)
        yield child
        yield from walk(child)


def open_model(catia, folder):
    for path in model_paths(folder):
        doc = catia.Documents.Open(str(path))
    for child in walk(doc.Product):
        link = Path(child.ReferenceProduct.Parent.FullName)
        assert link.parent.resolve() == folder.resolve(), (child.Name, link)
        log("link", child.Name, link)
    return doc


def native(catia, macro, entry, *args, target=None):
    if target is not None:
        if catia.ActiveDocument.FullName != target.FullName:
            target.Activate()
        assert catia.ActiveDocument.FullName == target.FullName
    return catia.SystemService.ExecuteScript(str(macro.parent), 1, macro.name, entry, args)


def close_models(catia, folder):
    docs = catia.Documents
    for index in range(docs.Count, 0, -1):
        doc = docs.Item(index)
        filename = Path(doc.FullName)
        if filename.parent == folder:
            doc.Close()


def worker(mode, folder):
    catia = win32.GetActiveObject("CATIA.Application")
    log("CATIA", catia.SystemConfiguration.Release, catia.SystemConfiguration.ServicePack)
    old_alerts = catia.DisplayFileAlerts
    initial_count = catia.Documents.Count
    original = catia.ActiveDocument if initial_count else None
    catia.DisplayFileAlerts = False
    try:
        if mode == "make":
            make(catia, folder)
        elif mode == "probe":
            doc = open_model(catia, folder)
            probe = folder / "probe.CATScript"
            log(native(catia, probe, "Inspect", str(folder), target=doc))
            sample = native(catia, probe, "ReadCamera", target=doc)
            changed = native(catia, probe, "ChangeCamera", target=doc)
            log("Viewpoint3D before/custom", sample, changed)
            assert sample != changed
            log("instance parent types", native(catia, probe, "ReadParents", target=doc))
        else:
            verify(catia, folder)
    finally:
        try:
            close_models(catia, folder)
            if original is not None:
                original.Activate()
            log("documents before/after", initial_count, catia.Documents.Count)
            for index in range(1, catia.Documents.Count + 1):
                assert Path(catia.Documents.Item(index).FullName).parent != folder
        finally:
            catia.DisplayFileAlerts = old_alerts


def excel_pids():
    result = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/FO", "CSV", "/NH"])
    return {row[1] for row in csv.reader(result.decode(errors="replace").splitlines())
            if len(row) > 1 and row[0].upper() == "EXCEL.EXE"}


def parent(mode):
    if mode == "make":
        if any(BASE.iterdir()):
            raise RuntimeError("Sample folder must be empty when creating the baseline")
        subprocess.run([sys.executable, "-u", __file__, "worker", mode, str(BASE)],
                       check=True, timeout=120)
        for path in model_paths(BASE):
            os.chmod(path, 0o444)
        return
    with tempfile.TemporaryDirectory(prefix="F54_") as name:
        folder = Path(name)
        for path in model_paths(BASE):
            shutil.copyfile(path, folder / path.name)
        if mode in ("probe", "verify"):
            (folder / "probe.CATScript").write_bytes(PROBE.replace("\n", "\r\n").encode("ascii"))
        before = excel_pids()
        subprocess.run([sys.executable, "-u", __file__, "worker", mode, name],
                       check=True, timeout=180)
        deadline = time.monotonic() + 30
        after = excel_pids()
        while after - before and time.monotonic() < deadline:
            time.sleep(1)
            after = excel_pids()
        log("EXCEL before/after", before, after)
        assert not (after - before)
    assert not folder.exists()
    log("temporary folder removed", folder.name)


PROBE = '''Language="VBSCRIPT"
Function Inspect(out)
    On Error Resume Next
    Dim doc, root, clashes, work, spa, groups, clash, c, i, a(2), b(2), result, fs
    Set doc = CATIA.ActiveDocument
    Set root = doc.Product
    Set clashes = root.GetTechnologicalObject("Clashes")
    result = "Clashes=" & clashes.Count & ":" & Err.Number
    Err.Clear
    Set work = doc.GetWorkbench("SPAWorkbench")
    Set spa = work.Clashes
    result = result & "|SPA=" & spa.Count & ":" & Err.Number
    Err.Clear
    Set groups = root.GetTechnologicalObject("Groups")
    result = result & "|Groups=" & groups.Count & ":" & Err.Number
    Err.Clear
    Set clash = clashes.Add
    clash.ComputationType = 0
    clash.InterferenceType = 1
    clash.Clearance = 5
    clash.Compute
    result = result & "|Compute=" & clash.Conflicts.Count & ":" & Err.Number
    Err.Clear
    For i = 1 To clash.Conflicts.Count
        Set c = clash.Conflicts.Item(i)
        Erase a
        Erase b
        c.GetFirstPointCoordinates a
        c.GetSecondPointCoordinates b
        result = result & "|" & c.Type & "," & c.Value & "," & c.FirstProduct.Name & "," & c.SecondProduct.Name & "," & Join(a, "/") & "," & Join(b, "/") & ":" & Err.Number
        Err.Clear
    Next
    clashes.Remove clashes.Count
    CATIA.ActiveWindow.ActiveViewer.Reframe
    CATIA.ActiveWindow.ActiveViewer.CaptureToFile 5, out & "\\probe.jpg"
    result = result & "|JPEG=" & Err.Number
    Err.Clear
    CATIA.ActiveWindow.ActiveViewer.CaptureToFile 4, out & "\\probe.bmp"
    result = result & "|BMP=" & Err.Number
    Set fs = CreateObject("Scripting.FileSystemObject")
    Inspect = result & "|JPEG-bytes=" & fs.GetFile(out & "\\probe.jpg").Size & "|BMP-bytes=" & fs.GetFile(out & "\\probe.bmp").Size
End Function

Function ReadCamera()
    Dim viewer, vp, p(2), d(2), u(2)
    Set viewer = CATIA.ActiveWindow.ActiveViewer
    Set vp = viewer.Viewpoint3D
    vp.GetOrigin p
    vp.GetSightDirection d
    vp.GetUpDirection u
    ReadCamera = Join(p, "|") & "|" & Join(d, "|") & "|" & Join(u, "|") & "|" & vp.FocusDistance & "|" & vp.Zoom
End Function

Function ChangeCamera()
    Dim viewer, vp, p(2)
    Set viewer = CATIA.ActiveWindow.ActiveViewer
    viewer.Rotate Array(0.0, 0.0, 1.0), 13
    Set vp = viewer.Viewpoint3D
    vp.GetOrigin p
    p(0) = p(0) + 11.25
    p(1) = p(1) - 7.5
    vp.PutOrigin p
    vp.FocusDistance = vp.FocusDistance * 1.12
    vp.Zoom = vp.Zoom * 1.27
    viewer.Viewpoint3D = vp
    viewer.Update
    ChangeCamera = ReadCamera()
End Function

Function ReadParents()
    Dim p, parent
    Set p = CATIA.ActiveDocument.Product.Products.Item(1).Products.Item(1)
    Set parent = p.Parent
    ReadParents = TypeName(parent) & "/" & TypeName(parent.Parent)
End Function
'''


def visibility(doc, product, state=None):
    sel = doc.Selection
    sel.Clear()
    sel.Add(product)
    props = sel.VisProperties
    if state is not None:
        props.SetShow(state)
    flag = props.GetShow()
    sel.Clear()
    return flag[-1] if isinstance(flag, tuple) else flag


def response_path(response):
    return Path(response.split("|report=", 1)[1].split("|warning=", 1)[0])


def far_sensor_pixels(path):
    from PIL import Image

    with Image.open(path) as image:
        rgb = image.convert("RGB")
        raw = rgb.tobytes()
        pixels = {(offset // 3 % rgb.width, offset // 3 // rgb.width)
                  for offset in range(0, len(raw), 3)
                  if raw[offset] > 78 and raw[offset] > raw[offset + 1] * 1.45
                  and raw[offset + 2] > raw[offset + 1] * 1.55}
    largest = 0
    while pixels:
        queue = [pixels.pop()]
        for x, y in queue:
            for point in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                if point in pixels:
                    pixels.remove(point)
                    queue.append(point)
        largest = max(largest, len(queue))
    log("largest FarSensor-color region", path.name, largest)
    return largest


def check_picture_anchors(report, count):
    excel = win32.DispatchEx("Excel.Application")
    book = None
    try:
        excel.DisplayAlerts = False
        book = excel.Workbooks.Open(str(report), 0, True)
        sheet = book.Worksheets.Item(2)
        assert sheet.Shapes.Count == count
        for index in range(1, count + 1):
            pic = sheet.Shapes.Item(index)
            cell = sheet.Cells(index + 1, 14)
            dx = abs((pic.Left - cell.Left) + (pic.Width - cell.Width) / 2)
            dy = abs((pic.Top - cell.Top) + (pic.Height - cell.Height) / 2)
            log("picture center error (pt)", index, dx, dy)
            assert dx <= .5 and dy <= .5
    finally:
        if book is not None:
            book.Close(False)
        excel.Quit()


def verify_resolution_and_selection(catia, doc, folder, data):
    path_only = folder / "path_only.CATScript"
    path_only.write_bytes(data.replace(b"If byName.Exists(product.Name) Then", b"If False Then"))
    arguments = ("ALL", "CLEARANCE", 5, 0, str(folder), "", "")
    response = native(catia, path_only, "RunDMUClashBatch", *arguments, target=doc)
    log("M6 forced parent-path fallback", response)
    assert response.startswith("OK|count=3|shots=0|")
    with (response_path(response).parent / "conflicts_raw.csv").open(encoding="utf-8-sig", newline="") as file:
        assert all("/F54_SubAsm_" in row[7] and "/F54_SubAsm_" in row[10]
                   for row in list(csv.reader(file))[1:])

    unresolved = folder / "unresolved.CATScript"
    unresolved.write_bytes(data.replace(b"ka = FindNode(a, nodes, pathToKey, byName)", b'ka = ""'))
    response = native(catia, unresolved, "RunDMUClashBatch", "ALL", "CLEARANCE", 5, 1, str(folder), "", "", target=doc)
    log("M6 unresolved conflict endpoint", response)
    assert response.startswith("OK|count=3|shots=0|")
    with (response_path(response).parent / "conflicts_raw.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))[1:]
        assert len(rows) == 3 and all(row[5] and row[6] and not row[7] and not row[13] for row in rows)

    part = catia.Documents.Item("F54_Housing.CATPart").Part
    feature = part.MainBody.Shapes.Item(1)
    doc.Selection.Add(feature)
    assert doc.Selection.Count2 == 1
    feature_type = doc.Selection.Item2(1).Type
    assert feature_type != "Product"
    response = native(catia, MACRO, "RunDMUClashBatch", *arguments, target=doc)
    log("M6 non-Product preselection", feature_type, response)
    assert response.startswith("OK|count=3|shots=0|")
    # Simulate a selected feature losing its Automation object before restoration.
    doc.Selection.Clear()
    doc.Selection.Add(feature)
    failed_restore = folder / "selection_failure.CATScript"
    failed_restore.write_bytes(data.replace(b"    saved = SaveSelection(sel)\r\n    camera",
                                            b"    saved = SaveSelection(sel)\r\n    Set saved(1) = Nothing\r\n    camera"))
    response = native(catia, failed_restore, "RunDMUClashBatch", *arguments, target=doc)
    log("M6 simulated restore failure", response)
    assert response.startswith("OK|count=3|shots=0|") and response.endswith("|warning=SELECTION_RESTORE:1")
    assert response_path(response).is_file()
    doc.Selection.Clear()

    # Exercise deterministic secondary ordering with two equal-severity contact rows.
    sorting = folder / "sorting.CATScript"
    sorting.write_bytes(data + b'''
Function InspectEqualSort()
    Dim rows(1), first
    rows(0) = Array(1, 0, 0, 0, "", "", "A", "", "", "Z", "", "", "", "1", "2")
    rows(1) = Array(1, 0, 0, 0, "", "", "A", "", "", "B", "", "", "", "1", "3")
    SortRows rows, 0, 1
    first = rows(0)
    InspectEqualSort = first(9)
End Function
'''.replace(b"\n", b"\r\n"))
    assert native(catia, sorting, "InspectEqualSort", target=doc) == "B"
    log("M6 equal severity path tie-break passed")

    root = doc.Product
    clashes = root.GetTechnologicalObject("Clashes")
    groups = root.GetTechnologicalObject("Groups")
    existing_clash = clashes.Add()
    existing_group = groups.Add()
    existing_clash.Name = "F54_VerifyExistingClash"
    existing_group.Name = "F54_VerifyExistingGroup"
    probe = folder / "probe.CATScript"
    products = list(walk(root))
    vis = [visibility(doc, item) for item in products]
    camera = native(catia, probe, "ReadCamera", target=doc)
    layout = catia.ActiveWindow.Layout
    failed_capture = folder / "capture_failure.CATScript"
    failed_capture.write_bytes(data.replace(b"                ApplyPair sel, nodes, row, 0\r\n",
                                            b"                ApplyPair sel, nodes, row, 0\r\n"
                                            b'                Err.Raise 520, "F54", "Injected capture failure"\r\n'))
    try:
        response = native(catia, failed_capture, "RunDMUClashBatch",
                          "BETWEEN_TWO", "CLEARANCE", 5, 1, str(folder), "1", "2", target=doc)
        log("M6 simulated capture failure with existing DMU nodes", response)
        assert response.startswith("ERR|code=CAPTURE|Injected capture failure|")
        assert clashes.Count == groups.Count == 1
        assert clashes.Item(1).Name == existing_clash.Name
        assert groups.Item(1).Name == existing_group.Name
        assert [visibility(doc, item) for item in products] == vis
        assert catia.ActiveWindow.Layout == layout
        after = native(catia, probe, "ReadCamera", target=doc)
        assert max(abs(float(a) - float(b)) for a, b in zip(camera.split("|"), after.split("|"), strict=True)) <= 1e-4
    finally:
        clashes.Remove(1)
        groups.Remove(1)


def verify(catia, folder):
    from PIL import Image
    from openpyxl import load_workbook

    data = MACRO.read_bytes()
    assert data.isascii() and b"\r" not in data.replace(b"\r\n", b"")
    assert b"\n" not in data.replace(b"\r\n", b"")
    assert data.splitlines()[:2] == [b'Language="VBSCRIPT"', b'Const SCRIPT_VERSION = "v0.2"']
    log("M1", len(data), data.count(b"\r\n"), hashlib.sha256(data).hexdigest())
    doc = open_model(catia, folder)
    assert native(catia, MACRO, "ProbeVersion", target=doc) == "v0.2"
    root = doc.Product
    clashes = root.GetTechnologicalObject("Clashes")
    groups = root.GetTechnologicalObject("Groups")
    start_counts = (clashes.Count, groups.Count)
    initial_layout = catia.ActiveWindow.Layout
    products = list(walk(root))
    leaves = [product for product in products if product.Products.Count == 0]
    probe = folder / "probe.CATScript"
    initial = [visibility(doc, item) for item in products]
    log("initial visibility", initial, "node counts", start_counts)
    results = {}
    cases = [
        ("M2", "ALL", "CLEARANCE", 5, 50, "", "", [0, 1, 2]),
        ("M3-contact", "ALL", "CONTACT", 0, 0, "", "", [0, 1]),
        ("M3-gap", "ALL", "CLEARANCE", 2, 0, "", "", [0, 1]),
        ("M3-repeat", "ALL", "CONTACT", 0, 0, "", "", [0, 1]),
        ("M4-between", "BETWEEN_TWO", "CLEARANCE", 5, 0, "1", "2", [1, 2]),
        ("M4-multi-between", "BETWEEN_TWO", "CLEARANCE", 5, 0, "1/1", "2/1;2/2", [1, 2]),
        ("M4-multi-against", "AGAINST_ALL", "CLEARANCE", 5, 0, "1/2;3", "", [0]),
        ("M4-inside", "INSIDE_ONE", "CLEARANCE", 5, 0, "1", "", [0]),
        ("M4-against", "AGAINST_ALL", "CLEARANCE", 5, 0, "3", "", []),
        ("M5", "ALL", "CLEARANCE", 5, 1, "", "", [0, 1, 2]),
    ]
    labels = ["硬干涉", "接触", "间隙不足"]
    peers = ["F54_PinClash", "F54_PlateContact", "F54_BracketClearance"]
    order = {}
    for case, scope, mode, gap, shots, a, b, expected in cases:
        doc.Activate()
        if case == "M5":
            assert visibility(doc, leaves[-1], 1) == 1
            initial = [visibility(doc, item) for item in products]
            before_camera = native(catia, probe, "ReadCamera", target=doc)
            camera = native(catia, probe, "ChangeCamera", target=doc)
            assert camera != before_camera
            doc.Selection.Add(leaves[-1])
        response = native(catia, MACRO, "RunDMUClashBatch", scope, mode, gap, shots, str(folder), a, b, target=doc)
        log(case, response)
        assert response.startswith(f"OK|count={len(expected)}|shots={min(shots, len(expected))}|")
        assert catia.ActiveWindow.Layout == initial_layout
        assert doc.Selection.Count2 == (1 if case == "M5" else 0)
        if case == "M5":
            assert doc.Selection.Item2(1).Value.Name == leaves[-1].Name
            actual = native(catia, probe, "ReadCamera", target=doc)
            errors = [abs(float(a) - float(b)) for a, b in zip(camera.split("|"), actual.split("|"), strict=True)]
            log("M5 viewpoint reference/after/max delta", camera, actual, max(errors))
            assert len(errors) == 11 and max(errors) <= 1e-4
        assert [visibility(doc, item) for item in products] == initial
        assert doc.Selection.Count2 == 0
        report = response_path(response)
        workbook = load_workbook(report)
        try:
            assert workbook.sheetnames == ["评审汇总", "冲突明细"], workbook.sheetnames
            assert workbook["评审汇总"]["B9"].value == len(expected)
            detail = workbook["冲突明细"]
            rows = list(detail.values)[1:]
            assert "Sag" in workbook["评审汇总"]["B17"].value
            assert detail.freeze_panes == "A2" and detail.auto_filter.ref == f"A1:P{len(expected) + 1}"
            for index in range(2, len(expected) + 2):
                assert detail[f"D{index}"].number_format == detail[f"E{index}"].number_format == "0.000"
                assert detail[f"H{index}"].alignment.wrap_text
                assert detail[f"H{index}"].alignment.vertical == "center"
                assert not detail[f"N{index}"].value
            if case in ("M2", "M5"):
                check_picture_anchors(report, min(shots, len(expected)))
        finally:
            workbook.close()
        assert len(rows) == len(expected)
        order[case] = [tuple(row[5:11]) for row in rows]
        if case == "M3-repeat":
            assert order[case] == order["M3-contact"] == order["M3-gap"]
        raw_csv = report.parent / "conflicts_raw.csv"
        assert raw_csv.read_bytes().startswith(b"\xef\xbb\xbf")
        with raw_csv.open(encoding="utf-8-sig", newline="") as file:
            raw_rows = list(csv.reader(file))[1:]
        assert len(raw_rows) == len(expected)
        for index, (row, raw, typ) in enumerate(zip(rows, raw_rows, expected), 1):
            assert row[1] == raw[1] == labels[typ]
            assert abs(row[3] - (6., 0., 2.5)[typ]) <= .05
            assert abs(float(raw[3]) - row[3]) < 1e-9
            assert sorted([row[6], row[9]]) == sorted(["F54_Housing", peers[typ]])
            assert bool(row[11]) == bool(row[12]) == (typ != 1)
            assert raw[13] == (f"images/conflict_{index:03}.jpg" if index <= shots else "")
            if typ != 1:
                for value, full in zip(row[11:13], raw[11:13]):
                    assert all(re.fullmatch(r"-?\d+\.\d{3}", part) for part in value.split("; "))
                    assert all(abs(float(a) - float(b)) <= .000501
                               for a, b in zip(value.split("; "), full.split("; ")))
            log("row", repr(row[:14]).encode("ascii", "backslashreplace").decode())
        images = list((report.parent / "images").glob("*.jpg"))
        assert len(images) == 1 + min(shots, len(expected))
        for image in images:
            with Image.open(image) as img:
                assert img.format == "JPEG"
                img.verify()
        with zipfile.ZipFile(report) as archive:
            from xml.etree import ElementTree as ET
            drawings = [name for name in archive.namelist() if
                        name.startswith("xl/drawings/drawing") and name.endswith(".xml")]
            embeds = [sum(child.tag.endswith("}pic") for child in ET.fromstring(archive.read(name)).iter())
                      for name in drawings]
            assert sorted(embeds) == sorted([1] + ([min(shots, len(expected))] if shots and expected else [])), embeds
            assert all(b'TargetMode="External"' not in archive.read(name)
                       for name in archive.namelist()
                       if name.startswith("xl/drawings/_rels/"))
        assert (clashes.Count, groups.Count) == start_counts
        if case == "M5":
            shown = far_sensor_pixels(results["M2"].parent / "images" / "overview.jpg")
            hidden = far_sensor_pixels(report.parent / "images" / "overview.jpg")
            assert shown > 100 and hidden < shown / 10
        results[case] = report
    snapshot = set(folder.iterdir())
    for scope, gap, path, a, b, code in [
        ("BAD", 5, folder, "", "", "SCOPE"),
        ("ALL", -1, folder, "", "", "CLEARANCE"),
        ("BETWEEN_TWO", 5, folder, "1", "", "GROUP"),
        ("BETWEEN_TWO", 5, folder, "1/1;3", "1", "GROUP"),
        ("AGAINST_ALL", 5, folder, "1;1/1", "", "GROUP"),
        ("AGAINST_ALL", 5, folder, "1/1;1/1", "", "GROUP"),
        ("ALL", 5, folder / "no-dir", "", "", "OUTPUT_PATH"),
    ]:
        response = native(catia, MACRO, "RunDMUClashBatch", scope, "CLEARANCE", gap, 1, str(path), a, b, target=doc)
        log("M6", response)
        assert response == "ERR|code=" + code
    part_doc = catia.Documents.Item(model_paths(folder)[0].name)
    response = native(catia, MACRO, "RunDMUClashBatch", "ALL", "CLEARANCE", 5, 1, str(folder), "", "",
                      target=part_doc)
    log("M6", response)
    assert response == "ERR|code=DOCUMENT"
    assert set(folder.iterdir()) == snapshot
    assert (clashes.Count, groups.Count) == start_counts
    doc.Activate()
    verify_resolution_and_selection(catia, doc, folder, data)
    fallback = folder / "fallback.CATScript"
    fallback.write_bytes(data.replace(b'CreateObject("Excel.Application")',
                                      b'CreateObject("F54.NoExcelTest")'))
    response = native(catia, fallback, "RunDMUClashBatch", "ALL", "CLEARANCE", 5, 1, str(folder), "", "", target=doc)
    log("fallback (simulated unavailable Excel)", response)
    assert response.startswith("OK|count=3|shots=1|")
    report = Path(response.split("|report=", 1)[1])
    assert report.suffix == ".html"
    html = report.read_text(encoding="utf-8-sig")
    for image in ("overview.jpg", "conflict_001.jpg"):
        assert f'src="images/{image}"' in html and (report.parent / "images" / image).is_file()
    assert (report.parent / "conflicts_raw.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    for path in model_paths(folder):
        shutil.copyfile(path, RECORD / "机验产物" / path.name)
    for case in ("M2", "M4-against", "M5"):
        shutil.copyfile(results[case], RECORD / "机验产物" / (case + ".xlsx"))
    shutil.copyfile(results["M2"].parent / "conflicts_raw.csv", RECORD / "机验产物" / "M2-conflicts_raw.csv")
    with Image.open(results["M5"].parent / "images" / "overview.jpg") as hidden:
        hidden.save(RECORD / "机验截图" / "overview_hidden.png")
    for image in (results["M2"].parent / "images").glob("*.jpg"):
        with Image.open(image) as img:
            img.save(RECORD / "机验截图" / (image.stem + ".png"))
            log("M7", image.name, img.size)
    assert data == MACRO.read_bytes(), "Macro changed during verification"


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        parent(sys.argv[1])
