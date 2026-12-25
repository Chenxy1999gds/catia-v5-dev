"""Run from the F72 project root against a blank isolated B33 session."""
from common import *
SCRIPT_VERSION = "v0.1"
root = w / "build_samples"
root.mkdir(exist_ok=True)
for folder in ("SubFolder", "SubFolder_Dup"):
    (root/folder).mkdir(exist_ok=True)


def pad(part, feature, height, rect=None, circles=()):
    body = part.MainBody
    sketch = body.Sketches.Add(part.OriginElements.PlaneXY)
    sketch.Name = feature + " profile"
    factory = sketch.OpenEdition()
    if rect:
        x,y = rect
        pts = [(-x,-y),(x,-y),(x,y),(-x,y),(-x,-y)]
        for a,b in zip(pts,pts[1:]):
            factory.CreateLine(*a,*b)
    for x,y,r in circles:
        factory.CreateClosedCircle(x,y,r)
    sketch.CloseEdition()
    part.Update()
    part.InWorkObject = sketch
    shape = part.ShapeFactory.AddNewPad(sketch,float(height))
    shape.Name = feature
    part.Update()
    assert part.IsUpToDate(shape)


def make_part(name, pn, rev, features):
    path = root / (name + ".CATPart")
    if path.exists(): return
    doc = app.Documents.Add("Part")
    try:
        doc.Product.PartNumber = pn
        doc.Product.Revision = rev
        for feature in features:
            pad(doc.Part,*feature)
        doc.SaveAs(str(path))
        print(name,doc.Product.PartNumber,doc.Product.Revision)
        assert doc.Product.PartNumber == pn and doc.Product.Revision == rev
    finally:
        doc.Close()


def make_assembly():
    path = root / "F72_MiniAssembly.CATProduct"
    if path.exists(): return
    doc = app.Documents.Add("Product")
    try:
        prod = doc.Product
        prod.PartNumber,prod.Revision = "F72-ASM-100","A"
        files = tuple(str(root/("F72_Asm"+name+".CATPart")) for name in ("Base","Pin"))
        prod.Products.AddComponentsFromFiles(files, "All")
        assert prod.Products.Count == 2
        for i in (1,2):
            component = prod.Products.Item(i)
            z = 12. if "PIN" in component.PartNumber else 0.
            transform = (0.,1.,0.,-1.,0.,0.,0.,0.,1.,25.,-15.,z)
            component.Position.SetComponents(transform)
            print(component.PartNumber,component.ReferenceProduct.Parent.FullName)
        prod.Update()
        doc.SaveAs(str(path))
    finally:
        doc.Close()


def label(view, text, x, y, size=3.5):
    note = view.Texts.Add(text,x,y)
    note.AnchorPosition = 2
    note.SetFontSize(0,0,size)


def box(view,x,y,x2,y2):
    for line in ((x,y,x2,y),(x2,y,x2,y2),(x2,y2,x,y2),(x,y2,x,y)):
        view.Factory2D.CreateLine(*line)


def frame(sheet,title,page,linked):
    sheet.PaperSize, sheet.Orientation = 5,1
    v = sheet.Views.Item(2)
    v.Activate()
    box(v,12,12,408,285)
    for line in ((12,44,408,44),(12,263,408,263),(239,12,239,44),(327,12,327,44),(327,28,408,28)):
        v.Factory2D.CreateLine(*line)
    label(v,"F72    /    " + title,21,274,5)
    label(v,"MECHANICAL DESIGN      /      B33",310,274,3.5)
    label(v,"MOUNTING BRACKET" if linked else "INSPECTION TEMPLATE",21,33,5)
    label(v,"ALL DIMENSIONS IN MILLIMETRES     /     A3     /     SCALE 1:1",21,21,3)
    label(v,"BATCH EXPORT",248,33,4)
    label(v,"CONTROL DRAWING",248,21,3)
    label(v,"F72-BRK-001" if linked else "2D ONLY",336,36,4)
    label(v,("REV B        " if linked else "                 ") + page,336,20)
    v.SaveEdition()


def gen(sheet, part, kind,x,y):
    v = sheet.Views.Add(kind)
    gb = v.GenerativeBehavior
    gb.Document = part
    if kind == "Isometric":
        gb.DefineIsometricView(1.,1.,0.,-1.,1.,2.)
    elif kind == "Front":
        gb.DefineFrontView(1.,0.,0.,0.,0.,1.)
    else:
        gb.DefineFrontView(1.,0.,0.,0.,1.,0.)
    gb.Update()
    v.Activate()
    v.xAxisData,v.yAxisData = x,y
    v.FrameVisualization = False
    v.SaveEdition()


def notes(sheet):
    v = sheet.Views.Add("Notes")
    v.Activate()
    v.xAxisData,v.yAxisData = 0.,0.
    v.FrameVisualization = False
    return v


def make_drawing(linked):
    path = root / ("F72_Bracket_Drawing.CATDrawing" if linked else "SubFolder/F72_Standalone_2D.CATDrawing")
    if path.exists(): return
    part = app.Documents.Open(str(root/"F72_Bracket.CATPart")) if linked else None
    doc = app.Documents.Add("Drawing")
    try:
        first = doc.Sheets.ActiveSheet
        first.Name = "Sheet.1"
        if linked:
            frame(first,"GENERAL ARRANGEMENT","01   /   02",True)
            gen(first,part,"Front",112.,135.)
            gen(first,part,"Isometric",302.,138.)
            v = notes(first)
            label(v,"01     FRONT ELEVATION",58,90,4)
            label(v,"02     ISOMETRIC VIEW",251,90,4)
            v.SaveEdition()
            second = doc.Sheets.Add("Sheet.2")
            frame(second,"MOUNTING PATTERN","02   /   02",True)
            gen(second,part,"Plan",126.,157.)
            v = notes(second)
            box(v,218,112,383,201)
            for i,line in enumerate(("MOUNTING DETAILS","PLATE    110 x 68 x 10","4 x DIA 10 THRU   /   PITCH 84 x 44","CENTRAL WEB    68 x 10 x 38")):
                label(v,line,230,187-20*i,4)
            v.SaveEdition()
        else:
            frame(first,"STANDALONE GEOMETRY","01   /   01",False)
            v = notes(first)
            box(v,76,99,242,211)
            box(v,88,111,230,199)
            for x in (110,208):
                for y in (133,177):
                    v.Factory2D.CreateClosedCircle(x,y,8)
            label(v,"2D REFERENCE",266,178,5)
            label(v,"NO EXTERNAL MODEL",266,155)
            label(v,"FOUR INSPECTION POINTS",266,137)
            v.SaveEdition()
        first.Activate()
        doc.Update()
        app.ActiveWindow.ActiveViewer.Reframe()
        doc.SaveAs(str(path))
        print(path,doc.Sheets.Count)
    finally:
        doc.Close()
        if part is not None: part.Close()


assert app.Documents.Count == 0
old = app.DisplayFileAlerts
app.DisplayFileAlerts = False
try:
    make_part("F72_Bracket","F72-BRK-001","B",[
        ("Plate with four bores",10,(55,34),[(x,y,5) for x in (-42,42) for y in (-22,22)]),
        ("Central web",48,(34,5))])
    make_part("SubFolder/F72_Shaft_Special","F72/SFT|002*","",[
        ("Flange",9,None,[(0,0,21)]),("Shoulder",29,None,[(0,0,14)]),("Shaft",67,None,[(0,0,8)])])
    make_part("SubFolder_Dup/F72_Bracket_DupPN","F72-BRK-001","B",[
        ("Spacer",19,(35,23),[(0,0,12)])])
    make_part("F72_AsmBase","F72-BASE-101","A",[
        ("Base plate",12,(42,28),[(0,0,7),(-31,0,4),(31,0,4)])])
    make_part("F72_AsmPin","F72-PIN-102","A",[
        ("Pin flange",6,None,[(0,0,14)]),("Locating pin",38,None,[(0,0,7)])])
    make_assembly()
    make_drawing(True)
    make_drawing(False)
finally:
    app.DisplayFileAlerts = old
print(invoke("GetSessionInfo"))
