"""F43 B33 SP4: python f43_machine.py probe | build | verify (pywin32, Pillow)."""
import csv
import hashlib
import json
import math
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pythoncom
import win32com.client as win32
from PIL import Image, ImageStat

REC = Path(__file__).resolve().parent
PROJECT = REC.parent
BASE = PROJECT / '测试样件'
SCRIPT = PROJECT / '源码/F43_DrawingDimAlignAudit.CATScript'
DATA, SHOTS, OUT = (REC / name for name in ('机验数据', '机验截图', '机验产物'))
PART = 'F43_BracketPart.CATPart'
MESSY, CLEAN, EDGE = ('F43_' + stem + '.CATDrawing' for stem in
                      ('MessyDims_Benchmark', 'Clean_NegativeControl', 'EdgeCases'))
BIN = Path(r'D:\Program Files\Dassault Systemes\B33\win_b64\code\bin')
ENV = Path(r'D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def record(case, values):
    values['time'] = datetime.now().astimezone().isoformat()
    values['release'] = 'V5-6R2023 B33 SP4'
    if case != 'M0':
        values['sha256'] = sha(SCRIPT)
    (DATA / f'{case}.json').write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding='utf8')
    print(case, 'PASS', flush=True)


def start(folder):
    key = folder / 'F43.key'
    key.write_text('F43', encoding='ascii')
    bridge = folder / 'F43_start.CATScript'
    bridge.write_text('Language="VBSCRIPT"\nSub CATMain()\nDim box\n'
                      'Set box = GetObject(CATIA.SystemService.Environ("F43_SESSION"))\n'
                      'box.Add "F43", CATIA\nEnd Sub\n', encoding='ascii', newline='\r\n')
    rot = pythoncom.GetRunningObjectTable()
    box = win32.Dispatch('Scripting.Dictionary')
    token = rot.Register(1, box._oleobj_, pythoncom.CreateFileMoniker(str(key)))
    try:
        proc = subprocess.Popen([str(BIN / 'CATSTART.exe'), '-run', f'CNEXT.exe -macro "{bridge}"',
                                 '-env', ENV.stem, '-direnv', str(ENV.parent), '-nowindow'],
                                env=dict(os.environ, F43_SESSION=str(key), __COMPAT_LAYER='RunAsInvoker'),
                                cwd=BIN, creationflags=subprocess.CREATE_NO_WINDOW)
        until = time.monotonic() + 95
        while not box.Exists('F43'):
            pythoncom.PumpWaitingMessages()
            time.sleep(.12)
            if time.monotonic() > until:
                raise TimeoutError(('CATSTART', proc.poll()))
        app = box.Item('F43')
        assert app.SystemService.Environ('F43_SESSION') == str(key)
        return app
    finally:
        rot.Revoke(token)
        box.RemoveAll()


def evaluate(app, body, *args):
    params = ','.join('arg' + str(index) for index in range(len(args)))
    source = f'Function ReadBack({params})\n{body}\nEnd Function'
    return app.SystemService.Evaluate(source, 0, 'ReadBack', args)


GEOM = '''
Dim box(7), segment(5), ext1(5), ext2(5), dirX, dirY, dirError
arg0.GetBoundaryBox box
arg0.GetDimLine.GetGeomInfo segment
On Error Resume Next
arg0.GetDimLine.GetDimLineDir dirX,dirY
dirError = Err.Number
Err.Clear
arg0.GetDimExtLine.GetGeomInfo 1,ext1
arg0.GetDimExtLine.GetGeomInfo 2,ext2
ReadBack = Join(box,",") & "|" & Join(segment,",") & "|" & Join(ext1,",") & "|" & Join(ext2,",") & "|" & Join(Array(dirX,dirY,dirError),",")
'''

META = '''
Dim kind, nam, up, lo, high, low, mode, pre, post, top, bot
Set value = arg0.GetValue
arg0.GetTolerances kind,nam,up,lo,high,low,mode
value.GetBaultText 1,pre,post,top,bot
ReadBack = Join(Array(kind,Trim(nam),up,lo,high,low,mode,pre,post,top,bot,value.GetFormatPrecision(1),Trim(value.GetFormatName(1)),value.GetFormatType(1),value.FakeDimType,value.GetFakeDimValue(1),arg0.DimStatus,value.Value),"|")
'''

COLOR = '''
Dim red,green,blue,inheritance,cs,ins
Set sel = CATIA.ActiveDocument.Selection
sel.Clear
sel.Add arg0
Set props = sel.VisProperties
If arg1 >= 0 Then props.SetRealColor arg1,arg2,arg3,arg4
cs = props.GetRealColor(red,green,blue)
ins = props.GetRealInheritance(2,inheritance)
sel.Clear
ReadBack = Join(Array(red,green,blue,inheritance,cs,ins),",")
'''


def geometry(app, dim):
    parts = evaluate(app, GEOM, dim).split('|')
    return {key: [float(val) if val else None for val in part.split(',')]
            for key, part in zip(('box', 'line', 'ext1', 'ext2', 'directionAndHRESULT'), parts)}


def color(app, dim, rgb=(-1, 0, 0, 0)):
    return list(map(int, evaluate(app, COLOR, dim, *rgb).split(',')))


def metadata(app, dim):
    keys = 'tolType tolName upper lower dUp dLow mode before after top bottom precision format formatType fakeType fakeValue status nominal'
    return dict(zip(keys.split(), evaluate(app, META, dim).split('|')))


def capture(app, path):
    viewer = app.ActiveWindow.ActiveViewer
    viewer.Update()
    time.sleep(.28)
    viewer.CaptureToFile(5, str(path))
    with Image.open(path) as image:
        assert max(ImageStat.Stat(image).stddev) > 1
        return [viewer._oleobj_.GetTypeInfo().GetDocumentation(-1)[0], image.size, sha(path)]


def linear(view, name, coords, target, rep=1):
    line = view.Factory2D.CreateLine(*coords)
    dim = view.Dimensions.Add(2, (line,), tuple(map(float, coords[:2])), rep)
    dim.Name = name
    dim.MoveValue(*target, 0, 0)
    return dim


def probe(app, folder):
    doc = app.Documents.Add('Drawing')
    sheet = doc.Sheets.ActiveSheet
    results = {'exe': app.FullName, 'sheetScale': sheet.Scale, 'views': []}
    for scale in (1., .5):
        view = sheet.Views.Add('Probe ' + str(scale))
        view.Activate()
        view.x, view.y, view.Scale = (60 if scale == 1 else 220), 70, scale
        result = dict(scale=scale, origin=[view.x, view.y], dimensions=[])
        results['views'].append(result)
        for name, coords, rep, initial, target in [
                ('H', (10, 20, 70, 20), 1, (36, 35), (40, 50)),
                ('V', (10, 20, 10, 80), 2, (-4, 45), (-20, 50)),
                ('O', (10, 20, 70, 50), 3, (30, 45), (30, 55))]:
            dim = linear(view, name, coords, initial, rep)
            row = dict(name=name, coords=coords, initial=initial, target=target, moves={})
            result['dimensions'].append(row)
            for sub in (0, 1, 2, -1):
                dim.MoveValue(*initial, 0, 0)
                before = geometry(app, dim)
                dim.MoveValue(*target, sub, 0)
                after = geometry(app, dim)
                row['moves'][sub] = dict(before=before, after=after)
                if sub == 0:
                    segment = after['line']
                    assert math.dist(target, [(segment[axis] + segment[axis + 2]) / 2 for axis in (0, 1)]) < .001
                    assert math.dist(after['ext1'][:2], coords[:2]) < .001
                print(scale, name, sub, after['line'][:4], after['box'][:4])
            row['default'] = metadata(app, dim)
        dim.SetTolerances(1, 'TOL_NUM2', '', '', .005, -.005, 0)
        value = dim.GetValue()
        value.SetBaultText(1, '(', ')', 'U', 'L')
        value.SetFormatPrecision(1, .001)
        value.FakeDimType = 2
        value.SetFakeDimValue(1, 'TEST')
        result['custom'] = metadata(app, dim)
        original = color(app, dim)
        result['colors'] = [original, color(app, dim, (220, 0, 0, 1)), color(app, dim, original[:4])]
        assert result['colors'][1][:3] == [220, 0, 0] and result['colors'][2] == original
        result['size'] = evaluate(app, 'Dim bounds(3)\narg0.Size bounds\nReadBack=Join(bounds,",")', view)
        print(result['custom'], result['colors'], result['size'])
    app.ActiveWindow.ActiveViewer.Reframe()
    results['capture'] = capture(app, SHOTS / 'M0.jpg')
    doc.Close()
    record('M0', results)


def bracket(app, folder):
    doc = app.Documents.Add('Part')
    part = doc.Part
    body = part.MainBody
    body.Name = 'Bracket'
    part.InWorkObject = body
    sketch = body.Sketches.Add(part.OriginElements.PlaneXY)
    sketch.Name = 'Stepped profile R6 C4 and mounting bores'
    factory = sketch.OpenEdition()
    points = [(0, 74), (0, 0), (156, 0), (160, 4), (160, 44), (124, 44), (100, 80), (6, 80)]
    for first, second in zip(points, points[1:]):
        factory.CreateLine(*first, *second)
    factory.CreateCircle(6, 74, 6, math.pi / 2, math.pi)
    for center in ((30, 22), (80, 22), (130, 22), (30, 60), (80, 60)):
        factory.CreateClosedCircle(*center, 8)
    sketch.CloseEdition()
    part.Update()
    part.InWorkObject = sketch
    pad = part.ShapeFactory.AddNewPad(sketch, 36.)
    pad.Name = 'Machined plate 36 mm'
    part.Update()
    assert part.IsUpToDate(pad)
    doc.SaveAs(str(folder / PART))
    return doc


def label(view, text, xpos, ypos, size, anchor=2):
    note = view.Texts.Add(text, xpos, ypos)
    note.AnchorPosition = anchor
    note.SetFontSize(0, 0, size)
    return note


def frame(sheet, title):
    sheet.PaperSize, sheet.Orientation = 5, 1
    background = sheet.Views.Item(2)
    background.Activate()
    for coords in [(12, 12, 408, 12), (408, 12, 408, 285), (408, 285, 12, 285),
                   (12, 285, 12, 12), (12, 44, 408, 44), (250, 12, 250, 44),
                   (328, 12, 328, 44), (328, 28, 408, 28), (12, 264, 408, 264)]:
        background.Factory2D.CreateLine(*coords)
    label(background, 'F43    /    '+title, 19, 275, 5.)
    label(background, 'DRAFTING     /     B33 SP4', 400, 275, 3.5, 8)
    label(background, 'MOUNTING BRACKET     /     160 x 80 x 36', 19, 33, 5.)
    label(background, '5 x THRU     /     R6     /     C4                                         UNITS : mm', 19, 21, 3.)
    label(background, 'DIMENSION AUDIT', 258, 33, 3.5)
    label(background, 'CONTROL SAMPLE', 258, 21, 3.)
    label(background, 'F43    -    001', 336, 36, 4.)
    label(background, 'A3        REV  0.1        1 / 1', 336, 20, 3.)
    background.SaveEdition()


def working(sheet, name, xpos, ypos, scale=1., part=None, top=False):
    view = sheet.Views.Add(name)
    if part is not None:
        behavior = view.GenerativeBehavior
        behavior.Document = part
        behavior.DefineFrontView(1., 0., 0., 0., float(not top), float(top))
        behavior.Update()
    view.Activate()
    view.Scale = scale
    view.xAxisData, view.yAxisData = xpos, ypos
    view.FrameVisualization = False
    return view


def distance(view, name, first, second, target, rep=1):
    points = tuple(view.Factory2D.CreatePoint(*point) for point in (first, second))
    dim = view.Dimensions.Add(0, points, tuple(map(float, first + second)), rep)
    dim.Name = name
    dim.MoveValue(*target, 0, 0)
    return dim


def special(view):
    factory = view.Factory2D
    hole = factory.CreateClosedCircle(30, 60, 8)
    radius = view.Dimensions.Add(5, (hole,), (38., 60.), 3)
    radius.Name = 'Radius'
    radius.MoveValue(48., 47., 0, 0)
    ramp = factory.CreateLine(124, 44, 100, 80)
    seat = factory.CreateLine(124, 44, 160, 44)
    angle = view.Dimensions.Add(4, (ramp, seat), (115., 57., 145., 44.), 3)
    angle.Name = 'Angle'
    angle.GetValue().SetFormatPrecision(1, .1)
    angle.MoveValue(136., 66., 0, 0)


def chain(view, prefix, height, scale):
    anchors = [(0, height if scale < 1 else 74), (60, height), (100, height),
               (160, height if scale < 1 else 44)]
    dims = []
    for index, (first, second) in enumerate(zip(anchors, anchors[1:])):
        coords = [(26., 29.), (80., 5.), (137., 22.)][index]
        dims.append(distance(view, prefix + 'ABC'[index], first, second,
                             (coords[0], height + coords[1] / scale)))
    dims.append(distance(view, prefix + 'Total', anchors[0], anchors[-1], (80, height + 5.4 / scale)))
    return dims


def messy(sheet, part):
    front = working(sheet, 'Front View', 60, 127, part=part)
    first, second, third, overall = chain(front, 'F_', 80, 1)
    first.GetValue().SetBaultText(1, '(', '', '', '')
    second.GetValue().FakeDimType = 1
    second.GetValue().SetFakeDimValue(1, '41')
    third.SetTolerances(1, 'TOL_NUM2', '', '', -.02, .03, 0)
    zero = distance(front, 'F_Zero', (0, 0), (30, 22), (11, -26))
    zero.SetTolerances(1, 'TOL_NUM2', '', '', 0., 0., 0)
    partial = distance(front, 'F_Partial', (30, 22), (80, 22), (50, -16))
    partial.GetValue().SetBaultText(1, '', '', '+0.1', '')
    precision = distance(front, 'F_Precision', (80, 22), (130, 22), (110, -23))
    precision.GetValue().SetFormatPrecision(1, .001)
    distance(front, 'F_Note', (130, 22), (156, 0), (144, -8))
    label(front, 'REF', 143, -6.25, 3.5, 5)
    mismatch = distance(front, 'F_Mismatch', (160, 4), (160, 44), (185, 27), 2)
    mismatch.SetTolerances(1, 'TOL_NUM2', '', '', .005, -.005, 0)
    exempt = distance(front, 'F_Exempt', (0, 0), (6, 80), (-17, 51), 2)
    exempt.GetValue().SetFormatPrecision(1, .001)
    exempt.SetTolerances(1, 'TOL_NUM2', '', '', .005, -.005, 0)
    special(front)
    factory = front.Factory2D
    base = factory.CreateLine(140, 0, 156, 0)
    bevel = factory.CreateLine(156, 0, 160, 4)
    chamfer = front.Dimensions.Add(14, (base, bevel), (152., 0., 158., 2.), 3)
    chamfer.Name = 'Chamfer'
    chamfer.MoveValue(180., -16., 0, 0)
    assert abs(chamfer.GetValue().Value - 4) < .001
    front.SaveEdition()
    top = working(sheet, 'Top View', 291, 156, .5, part, True)
    chain(top, 'T_', 36, .5)
    distance(top, 'T_Depth', (160, 0), (160, 36), (198, 18), 2)
    top.SaveEdition()
    background = sheet.Views.Item(2)
    background.Activate()
    label(background, '01     /     FRONT      1 : 1', 140, 73, 4., 5)
    label(background, '02     /     TOP      1 : 2', 331, 125, 4., 5)
    background.SaveEdition()
    front.Activate()


def clean(sheet, part):
    view = working(sheet, 'Front View', 125, 103, part=part)
    distance(view, 'Clean_A', (0, 74), (100, 80), (50, 90))
    distance(view, 'Clean_B', (100, 80), (160, 44), (130, 90))
    total = distance(view, 'Clean_Ref', (0, 74), (160, 44), (80, 98))
    total.GetValue().SetBaultText(1, '(', ')', '', '')
    distance(view, 'Clean_H', (0, 0), (6, 80), (-10, 40), 2)
    view.SaveEdition()


def edge(sheet):
    locked = working(sheet, 'Locked', 46, 182)
    locked_dim = linear(locked, 'L_One', (0, 0, 80, 0), (37, 27))
    locked_dim.GetValue().FakeDimType = 2
    locked_dim.GetValue().SetFakeDimValue(1, 'LOCK')
    linear(locked, 'L_Two', (0, 10, 112, 10), (40, 12))
    locked.SaveEdition()
    locked.LockStatus = True
    working(sheet, 'Empty', 230, 80).SaveEdition()
    angles = working(sheet, 'Nonlinear', 214, 136)
    special(angles)
    angles.SaveEdition()
    test = working(sheet, 'Selection', 46, 80)
    linear(test, 'S_Small', (0, 12, 48, 12), (18, 39))
    linear(test, 'S_Long', (0, 0, 110, 0), (60, 21))
    linear(test, 'S_Leave', (65, 12, 110, 12), (92, 35))
    linear(test, 'S_Slope', (0, 0, 30, 12), (2, 23), 3)
    test.SaveEdition()


def build(app, folder):
    assert not any(BASE.iterdir()), 'Never replace an existing benchmark set'
    part = bracket(app, folder)
    for filename, title in [(MESSY, 'LAYOUT BENCHMARK'), (CLEAN, 'REFERENCE LAYOUT'), (EDGE, 'SCOPE TEST')]:
        doc = app.Documents.Add('Drawing')
        sheet = doc.Sheets.ActiveSheet
        frame(sheet, title)
        if filename == EDGE:
            edge(sheet)
        elif filename == CLEAN:
            clean(sheet, part)
        else:
            messy(sheet, part)
        sheet.Update()
        app.ActiveWindow.ActiveViewer.Reframe()
        doc.SaveAs(str(folder / filename))
        print(filename, doc.Saved, sheet.Views.Count)
        doc.Close()
    part.Close()
    for name in (PART, MESSY, CLEAN, EDGE):
        shutil.copyfile(folder / name, BASE / name)
        (BASE / name).chmod(stat.S_IREAD)


HEADER = ('RecordID,ViewName,ViewScale,DimName,DimType,NominalValue,Action,SideBucket,TierIndex,'
          'BeforeX,BeforeY,AfterX,AfterY,ShiftMm,IssueSeverity,IssueCode,IssueDetail,Suggestion')
RGB = {'P1': [220, 0, 0], 'P2': [230, 120, 0], 'P3': [0, 110, 220]}
ALIGNED = 'F43_Aligned.CATDrawing'
EXPECTED = {'F_A': {'TOL_BRACKET_UNCLOSED'}, 'F_B': {'FAKE_DIM'},
            'F_C': {'TOL_INVERTED', 'OVERLAP_DIM_LINE'}, 'F_Note': {'OVERLAP_DIM_TEXT'},
            'F_Zero': {'TOL_ZERO_BAND'}, 'F_Partial': {'TOL_INCOMPLETE'},
            'F_Precision': {'PREC_TOO_MANY_DECIMALS'}, 'F_Mismatch': {'PREC_TOL_MISMATCH'}}
for prefix in ('F_', 'T_'):
    for suffix in ('A', 'B', 'C', 'Total'):
        EXPECTED.setdefault(prefix+suffix, set()).add('TOL_CLOSED_CHAIN')


def benchmarks():
    result = {}
    for name in (PART, MESSY, CLEAN, EDGE):
        path = BASE / name
        assert path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
        result[name] = sha(path)
    return result


def links(doc, directory):
    result = {}
    views = doc.Sheets.ActiveSheet.Views
    for index in range(3, views.Count + 1):
        view = views.Item(index)
        if view.IsGenerative():
            source = Path(view.GenerativeBehavior.Document.Parent.FullName)
            assert source.samefile(directory / PART), source
            assert not source.samefile(BASE / PART)
            result[view.Name] = str(source)
    return result


@contextmanager
def drawing(app, root, name):
    assert not app.Documents.Count
    with tempfile.TemporaryDirectory(dir=root, prefix='copy_') as work:
        directory = Path(work)
        for sample in (PART, name):
            shutil.copyfile(BASE / sample, directory / sample)
            assert sha(BASE / sample) == sha(directory / sample)
        part = app.Documents.Open(str(directory / PART))
        try:
            doc = app.Documents.Open(str(directory / name))
            try:
                sources = links(doc, directory)
                assert len(sources) == {MESSY: 2, CLEAN: 1, EDGE: 0}[name]
                assert doc.Saved
                yield doc, directory, sources
            finally:
                doc.Close()
        finally:
            part.Close()
        assert not app.Documents.Count


def run(app, scope='SHEET', mode='ALL', offset=10, step=8, linear_dec=2, angle_dec=1,
        check=1, apply=1, highlight=1, path='', script=SCRIPT, error=None):
    sync = app.HSOSynchronized
    response = app.SystemService.ExecuteScript(str(script.parent), 1, script.name, 'RunDimAlignAuditNoUI',
                                               (scope, mode, offset, step, linear_dec, angle_dec,
                                                check, apply, highlight, str(path)))
    assert sync == app.HSOSynchronized
    assert response.isascii() and '\n' not in response and '\r' not in response
    assert response.startswith('ERR|code='+error+'|' if error else 'OK|version=v0.1|'), response
    print(response, flush=True)
    fields = dict(field.split('=', 1) for field in response.split('|')[1:])
    return {key: int(value) if value.isdecimal() else value for key, value in fields.items()}


def snapshot(app, doc):
    result = {}
    views = doc.Sheets.ActiveSheet.Views
    sync = app.HSOSynchronized
    app.HSOSynchronized = False
    try:
        for index in range(3, views.Count + 1):
            view = views.Item(index)
            for num in range(1, view.Dimensions.Count + 1):
                dim = view.Dimensions.Item(num)
                geom = geometry(app, dim)
                assert dim.Name not in result
                result[dim.Name] = dict(view=view.Name, scale=view.Scale, kind=dim.DimType,
                                        box=geom['box'], line=geom['line'][:4], color=color(app, dim),
                                        meta=metadata(app, dim))
    finally:
        app.HSOSynchronized = sync
    return result


def compare(before, after, names=None):
    assert before.keys() == after.keys()
    maximum = 0.
    colors = []
    for name in names if names is not None else before:
        first, second = before[name], after[name]
        assert first['meta'] == second['meta'], (name, first['meta'], second['meta'])
        if first['color'] != second['color']:
            colors.append(name)
        for field in ('box', 'line'):
            for index in range(0, len(first[field]), 2):
                distance_mm = math.dist(first[field][index:index+2], second[field][index:index+2]) * first['scale']
                maximum = max(maximum, distance_mm)
    return dict(maxPaperMm=maximum, changedColors=colors)


def unchanged(before, after, names=None, threshold=.00001):
    delta = compare(before, after, names)
    assert delta['maxPaperMm'] < threshold and not delta['changedColors'], delta
    return delta


def box_center(row):
    return [sum(row['box'][axis::2])/4 for axis in (0, 1)]


def pairs(state):
    result = []
    for index, (name, first) in enumerate(state.items()):
        for other, second in list(state.items())[index+1:]:
            if first['view'] != second['view']:
                continue
            overlap = []
            for axis in (0, 1):
                bounds = [row['box'][axis::2] for row in (first, second)]
                overlap.append(max(0, min(map(max, bounds)) - max(map(min, bounds))))
            if math.prod(overlap)*first['scale']**2 > .001:
                result.append([name, other])
    return result


def tiers(state, spacing=8):
    results = {}
    for prefix, edge, scale in [('F_', 80., 1.), ('T_', 36., .5)]:
        group = [state[prefix+suffix] for suffix in ('A', 'B', 'C', 'Total')]
        assert all(row['scale'] == scale for row in group)
        ordinates = [row['line'][1] for row in group]
        offsets = [(value-edge)*scale for value in ordinates]
        collinear = max(offsets[:3]) - min(offsets[:3])
        gap = offsets[3] - offsets[0]
        centering = max(abs(box_center(row)[0] - sum(row['line'][::2])/2)*scale for row in group)
        assert collinear < .05 and centering < .05 and abs(gap-spacing) <= .1, (offsets, centering)
        assert all(abs(offset-10.) <= .1 for offset in offsets[:3]) and offsets[3] > max(offsets[:3])
        results[group[0]['view']] = dict(scale=scale, contour=edge, lineY=ordinates, offsetsMm=offsets,
                                         spacingMm=gap, maxCenterErrorMm=centering, chainErrorMm=collinear)
    return results


def report(path, before, after, expected=None, highlight=True):
    raw = path.read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf') and raw.decode('utf-8-sig').splitlines()[0] == HEADER
    with path.open(encoding='utf-8-sig', newline='') as stream:
        records = list(csv.DictReader(stream))
    assert {row['DimName'] for row in records} == after.keys()
    findings, levels = {}, {}
    for idx, row in enumerate(records, 1):
        assert len(row) == 18 and int(row['RecordID']) == idx and any('\u4e00' <= char <= '\u9fff' for char in row['Suggestion'])
        name = row['DimName']
        assert row['ViewName'] == after[name]['view'] and float(row['ViewScale']) == after[name]['scale']
        assert int(row['DimType']) == after[name]['kind']
        assert abs(float(row['NominalValue']) - float(after[name]['meta']['nominal'])) < .00001
        for key, data in [('Before', before), ('After', after)]:
            assert math.dist(box_center(data[name]), [float(row[key+axis]) for axis in 'XY']) < .0001
        shift = math.dist(box_center(before[name]), box_center(after[name])) * after[name]['scale']
        assert abs(float(row['ShiftMm'])-shift) < .0001
        code = row['IssueCode']
        if code:
            level = 'P1' if code.startswith('OVERLAP') or code in ('FAKE_DIM', 'DIM_STATUS_ABNORMAL') else ('P2' if code.startswith('TOL_') else 'P3')
            assert row['IssueSeverity'] == level and row['IssueDetail']
            levels[name] = min(levels.get(name, level), level)
            findings.setdefault(name, []).append(code)
    if expected is not None:
        assert {name: set(codes) for name, codes in findings.items()} == expected, findings
        assert sum(map(len, findings.values())) == sum(map(len, expected.values()))
    for name, data in after.items():
        target = before[name]['color'][:3]
        if name in levels and highlight and data['view'] != 'Locked':
            target = RGB[levels[name]]
        assert data['color'][:3] == target, (name, data['color'], target)
    return dict(rows=len(records), findings=findings, highest=levels, sha256=sha(path), bytes=len(raw))


def check_source(app):
    raw = SCRIPT.read_bytes()
    assert raw.isascii() and b'\x00' not in raw
    assert raw.startswith(b'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n')
    remainder = raw.replace(b'\r\n', b'')
    assert b'\n' not in remainder and b'\r' not in remainder
    version = app.SystemService.ExecuteScript(str(SCRIPT.parent), 1, SCRIPT.name, 'ProbeVersion', ())
    assert version == 'v0.1'
    record('M1', dict(path=str(SCRIPT), bytes=len(raw), ascii=raw.isascii(), crlf=raw.count(b'\r\n'),
                      loneCR=remainder.count(b'\r'), loneLF=remainder.count(b'\n'), bom=False,
                      version=version, exe=app.FullName, environment=app.SystemService.Environ('CATEnvName')))


def screenshots(app, tag):
    viewer = app.ActiveWindow.ActiveViewer
    viewer.Reframe()
    result = {'full': capture(app, SHOTS / (tag+'.jpg'))}
    viewpoint = viewer.Viewpoint2D
    origin = evaluate(app, 'Dim pos(1)\narg0.GetOrigin pos\nReadBack=Join(pos,",")', viewpoint)
    result['frameOrigin'] = origin
    result['zoom'] = viewpoint.Zoom
    viewpoint.PutOrigin((140., 175.))
    viewpoint.Zoom *= 1.95
    viewer.Viewpoint2D = viewpoint
    result['detail'] = capture(app, SHOTS / (tag+'_detail.jpg'))
    viewer.Reframe()
    return result


def benchmark(app, root):
    with drawing(app, root, MESSY) as (doc, folder, sources):
        before = snapshot(app, doc)
        shots = {'before': screenshots(app, 'before')}
        path = folder / 'F43_ALL.csv'
        preview = run(app, apply=0, path=path)
        preview_delta = unchanged(before, snapshot(app, doc))
        assert doc.Saved and not path.exists() and preview['moved'] == preview['painted'] == 0
        assert len(pairs(before)) == preview['before'] >= 1
        applied = run(app, path=path)
        after = snapshot(app, doc)
        shots['after'] = screenshots(app, 'after')
        for key in ('views', 'dims', 'planned', 'chains', 'before', 'after', 'textBefore', 'textAfter',
                    'lineBefore', 'lineAfter', 'P1', 'P2', 'P3', 'highlights'):
            assert preview[key] == applied[key], key
        assert applied['after'] == len(pairs(after)) == 0 and applied['moved'] == 15
        assert [applied[key] for key in ('P1', 'P2', 'P3', 'highlights', 'painted')] == [3, 12, 2, 13, 13]
        protected = unchanged(before, after, ['Angle', 'Radius', 'Chamfer'])
        assert [after[name]['kind'] for name in ('Angle', 'Radius', 'Chamfer')] == [4, 5, 14]
        checked = report(path, before, after, EXPECTED)
        record('M2', dict(links=sources, preview=preview, previewSaved=True, previewDelta=preview_delta,
                          applied=applied, before=before, after=after, pairsBefore=pairs(before),
                          pairsAfter=pairs(after), tiers=tiers(after), protected=protected, csv=checked))
        doc.SaveAs(str(folder / ALIGNED))
        assert doc.Saved
        for name in (ALIGNED, PART, path.name):
            shutil.copyfile(folder / name, OUT / name)
    return after, shots


def negative_control(app, root):
    with drawing(app, root, CLEAN) as (doc, folder, sources):
        before = snapshot(app, doc)
        path = folder/'F43_Clean.csv'
        first = run(app, scope='VIEW', path=path)
        middle = snapshot(app, doc)
        second = run(app, scope='VIEW')
        after = snapshot(app, doc)
        for summary in (first, second):
            assert summary['dims'] == 4
            assert not any(summary[key] for key in ('P1', 'P2', 'P3', 'moved', 'painted', 'highlights'))
        assert doc.Saved
        checked = report(path, before, after, {})
        record('M3', dict(links=sources, first=first, second=second, csv=checked, saved=doc.Saved,
                          firstDelta=unchanged(before, middle), secondDelta=unchanged(middle, after, threshold=.05),
                          before=before, after=after))
        shutil.copyfile(path, OUT/path.name)


def modes(app, root):
    cases = {}
    for mode in ('AUDIT', 'ALIGN'):
        with drawing(app, root, MESSY) as (doc, folder, sources):
            path = folder / ('F43_'+mode+'.csv')
            before = snapshot(app, doc)
            summary = run(app, mode=mode, path=path)
            after = snapshot(app, doc)
            delta = compare(before, after)
            if mode == 'AUDIT':
                assert delta['maxPaperMm'] < .00001 and summary['moved'] == 0
                assert len(delta['changedColors']) == summary['painted'] > 0
                expected = {name: codes.copy() for name, codes in EXPECTED.items()}
                expected['F_C'].remove('OVERLAP_DIM_LINE')
                for pair in pairs(before):
                    for name in pair:
                        expected.setdefault(name, set()).add('OVERLAP_DIM_DIM')
            else:
                assert not delta['changedColors'] and summary['moved'] == 15 and not pairs(after)
                assert summary['P1'] == summary['P2'] == summary['P3'] == 0
                expected = {}
            checked = report(path, before, after, expected)
            cases[mode] = dict(summary=summary, delta=delta, csv=checked, links=sources,
                               tiers=tiers(after) if mode == 'ALIGN' else {}, before=before, after=after)
            shutil.copyfile(path, OUT / path.name)
            if mode == 'AUDIT':
                doc.SaveAs(str(folder / 'F43_AuditOnly.CATDrawing'))
                shutil.copyfile(folder / 'F43_AuditOnly.CATDrawing', OUT / 'F43_AuditOnly.CATDrawing')
    record('M4', cases)


def scopes(app, root):
    cases = {}
    with drawing(app, root, EDGE) as (doc, folder, sources):
        before = snapshot(app, doc)
        path = folder/'F43_Edge.csv'
        summary = run(app, path=path)
        after = snapshot(app, doc)
        protected = unchanged(before, after, ['L_One', 'L_Two', 'Radius', 'Angle'])
        assert summary['views'] == 4 and summary['locked'] == 1 and summary['moved'] == 4
        checked = report(path, before, after)
        assert 'FAKE_DIM' in checked['findings']['L_One']
        normal = (-12 / math.hypot(30, 12), 30 / math.hypot(30, 12))
        slope = after['S_Slope']['line']
        offset = sum(value*axis for value, axis in zip(slope[:2], normal)) - 12*normal[1]
        assert abs(offset-10.) < .05, (offset, slope)
        cases['sheet'] = dict(summary=summary, protected=protected, csv=checked, obliqueOffset=offset,
                              before=before, after=after)
        shutil.copyfile(path, OUT / path.name)
        doc.Sheets.ActiveSheet.Views.Item('Empty').Activate()
        empty = run(app, scope='VIEW')
        assert empty['dims'] == empty['moved'] == 0
        cases['empty'] = empty
        doc.Sheets.ActiveSheet.Views.Item(1).Activate()
        cases['main'] = run(app, scope='VIEW', error='VIEW')
    with drawing(app, root, EDGE) as (doc, folder, sources):
        before = snapshot(app, doc)
        views = doc.Sheets.ActiveSheet.Views
        sel = doc.Selection
        for name in ('S_Small', 'S_Long'):
            sel.Add(views.Item('Selection').Dimensions.Item(name))
        summary = run(app, scope='SEL', mode='ALIGN')
        assert sel.Count2 == 2 and summary['dims'] == summary['moved'] == 2
        selected = [sel.Item2(index).Value.Name for index in (1, 2)]
        assert selected == ['S_Small', 'S_Long']
        after = snapshot(app, doc)
        for name, ordinate in zip(selected, [22., 30.]):
            assert abs(after[name]['line'][1]-ordinate) < .05
        untouched = unchanged(before, after, set(before)-set(selected))
        cases['selection'] = dict(summary=summary, selected=selected, untouched=untouched, before=before, after=after)
    for step in (7, 10):
        with drawing(app, root, MESSY) as (doc, folder, sources):
            summary = run(app, mode='ALIGN', step=step)
            cases[str(step)] = dict(summary=summary, tiers=tiers(snapshot(app, doc), step), links=sources)
    with drawing(app, root, MESSY) as (doc, folder, sources):
        doc.Sheets.ActiveSheet.Scale = .5
        summary = run(app, mode='ALIGN')
        state = snapshot(app, doc)
        actual = [(state[prefix+'A']['line'][1]-edge)*state[prefix+'A']['scale']
                  for prefix, edge in [('F_', 80.), ('T_', 36.)]]
        assert all(abs(value-10.) < .05 for value in actual), actual
        cases['sheetHalf'] = dict(summary=summary, offsets=actual,
                                  effectiveScales=[state[key]['scale'] for key in ['F_A', 'T_A']])
    record('M5', cases)


def faults(app, root):
    cases = {'noDocument': run(app, error='NO_DOC')}
    path = root/PART
    shutil.copyfile(BASE/PART, path)
    part = app.Documents.Open(str(path))
    try:
        cases['part'] = run(app, error='DOC_TYPE')
        assert part.Saved and sha(path) == sha(BASE/PART)
    finally:
        part.Close()
    with drawing(app, root, MESSY) as (doc, folder, sources):
        before = snapshot(app, doc)
        taken = folder / 'taken.csv'
        taken.write_bytes(b'sentinel')
        for code, options in [('SPACING', {'step': 1.9}), ('SPACING', {'step': 101}),
                              ('OFFSET', {'offset': 'bad'}), ('LINEAR', {'linear_dec': 2.5}),
                              ('ANGLE', {'angle_dec': 7}), ('TOL', {'check': 2}), ('MODE', {'mode': 'BAD'}),
                              ('SCOPE', {'scope': 'BAD'}), ('NO_SEL', {'scope': 'SEL'}),
                              ('PATH', {'path': taken}), ('PATH', {'path': folder/'bad.txt'}),
                              ('PATH', {'path': folder/'missing'/'none.csv'})]:
            cases.setdefault('invalid', []).append(dict(args=str(options), result=run(app, error=code, **options)))
            assert doc.Saved and taken.read_bytes() == b'sentinel'
        assert not (folder/'bad.txt').exists() and not (folder/'missing').exists()
        cases['invalidDelta'] = unchanged(before, snapshot(app, doc))
        for name, rgb in [('F_A', (36, 72, 108, 0)), ('F_B', (68, 32, 96, 0))]:
            dim = doc.Sheets.ActiveSheet.Views.Item(3).Dimensions.Item(name)
            assert color(app, dim, rgb)[:3] == list(rgb[:3])
        before = snapshot(app, doc)
        faulty = folder/'F43_Fault.CATScript'
        original = SCRIPT.read_bytes()
        anchor = b'item.complete = True : done = done + 1'
        assert original.count(anchor) == 1
        faulty.write_bytes(original.replace(anchor, anchor + b'\r\n            If done = 2 Then Err.Raise 517, "F43", "injected"'))
        output = folder/'fault.csv'
        result = run(app, path=output, script=faulty, error='COM')
        assert result['hr'] == 517 and result['stage'] == 'highlight' and not output.exists()
        assert result['moved'] == result['restored'] == 15
        assert result['painted'] == result['restoredColors'] == 2 and result['unprocessed'] == 16
        assert not result['review'] and result['failed'] == 'F_B'
        after = snapshot(app, doc)
        cases['fault'] = dict(result=result, scriptSha=sha(faulty), links=sources, before=before,
                              after=after, delta=unchanged(before, after, threshold=.05))
    record('M6', cases)


def persistence(app, original, shots, baselines):
    assert not app.Documents.Count
    assert sha(OUT/PART) == baselines[PART]
    part = app.Documents.Open(str(OUT/PART))
    cases = {}
    try:
        for name in (ALIGNED, 'F43_AuditOnly.CATDrawing'):
            doc = app.Documents.Open(str(OUT/name))
            try:
                sources = links(doc, OUT)
                assert len(sources) == 2
                state = snapshot(app, doc)
                expected = original if name == ALIGNED else json.loads((DATA/'M4.json').read_text(encoding='utf8'))['AUDIT']['after']
                cases[name] = dict(links=sources, delta=unchanged(expected, state, threshold=.05), readback=state)
                if name == ALIGNED:
                    cases[name]['tiers'] = tiers(state)
            finally:
                doc.Close()
    finally:
        part.Close()
    assert benchmarks() == baselines and not app.Documents.Count
    record('M7', dict(reopened=cases, screenshots=shots, beforeHashes=baselines, afterHashes=benchmarks(),
                      retained={path.name: sha(path) for path in OUT.iterdir() if path.is_file()},
                      openDocuments=app.Documents.Count))


def verify(app, folder):
    assert (DATA/'M0.json').is_file(), 'Run probe first'
    initial = benchmarks()
    fingerprint = sha(SCRIPT)
    check_source(app)
    after, shots = benchmark(app, folder)
    negative_control(app, folder)
    modes(app, folder)
    scopes(app, folder)
    faults(app, folder)
    persistence(app, after, shots, initial)
    assert fingerprint == sha(SCRIPT)


def worker(mode, folder):
    for path in (DATA, SHOTS, OUT, BASE, SCRIPT.parent):
        path.mkdir(exist_ok=True)
    app = start(folder)
    try:
        assert Path(app.FullName) == BIN / 'CNEXT.exe'
        assert (app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack) == (33, 4)
        assert app.Documents.Count == 0
        app.Visible = True
        app.DisplayFileAlerts = False
        globals()[mode](app, folder)
    finally:
        app.Quit()


if __name__ == '__main__':
    if sys.argv[1] == 'worker':
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        assert sys.argv[1] in ('probe', 'build', 'verify')
        with tempfile.TemporaryDirectory(prefix='F43_') as temporary:
            subprocess.run([sys.executable, '-u', __file__, 'worker', sys.argv[1], temporary],
                           check=True, timeout=420)
