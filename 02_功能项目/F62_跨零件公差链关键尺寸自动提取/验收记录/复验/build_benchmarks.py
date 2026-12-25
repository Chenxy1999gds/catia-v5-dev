"""Generate new B33 parts in an EMPTY directory. Never overwrite the masters."""
from pathlib import Path
import math, os, subprocess, sys, tempfile
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
import win32com.client as win

VB = r'''Language="VBSCRIPT"
Function BuildPart(key,program)
    Dim doc,p,g,h,pr,cmd,w,body,sk,f,pad,k,el,i,j,a,b,r,s,u,v,d,an
    Set doc=CATIA.ActiveDocument
    Set p=doc.Part
    doc.Product.PartNumber="F62_" & key
    Set g=p.HybridShapeFactory
    Set h=p.HybridBodies.Add
    h.Name="F62_Datums"
    Set pr=p.Parameters
    For Each cmd In Split(program,";")
        w=Split(cmd," ")
        Select Case w(0)
        Case "param"
            Set el=pr.CreateDimension(w(1),"LENGTH",Num(w(2)))
            el.MaximumTolerance=Num(w(3))/1000
            el.MinimumTolerance=Num(w(4))/1000
        Case "real"
            Set el=pr.CreateReal("UnitlessRatio",2)
            el.MaximumTolerance=0.03
            el.MinimumTolerance=-0.02
            Set el=pr.CreateDimension("ProbeAngle","ANGLE",30)
            el.MaximumTolerance=0.002
            el.MinimumTolerance=-0.001
        Case "point"
            Set el=g.AddNewPointCoord(Num(w(2)),Num(w(3)),Num(w(4)))
            h.AppendHybridShape el
            el.Name=w(1)
            If UBound(w)>4 Then Set r=p.Relations.CreateFormula("Drive_" & w(1),"",el.X,w(5))
            If w(1)="Tip" Then Set r=p.Relations.CreateFormula("DriveTipZ","",el.Z,"ArmHeight")
        Case "plane"
            Set a=p.OriginElements.PlaneYZ
            If w(2)="Z" Then Set a=p.OriginElements.PlaneXY
            Set el=g.AddNewPlaneOffset(p.CreateReferenceFromObject(a),Num(w(3)),False)
            h.AppendHybridShape el
            el.Name=w(1)
            If UBound(w)>3 Then Set r=p.Relations.CreateFormula("Drive_" & w(1),"",el.Offset,w(4))
        Case "line"
            Set el=g.AddNewLinePtPt(p.CreateReferenceFromObject(p.FindObjectByName(w(2))),p.CreateReferenceFromObject(p.FindObjectByName(w(3))))
            h.AppendHybridShape el
            el.Name=w(1)
        Case "pad"
            Set body=p.MainBody
            If body.Shapes.Count>0 Then Set body=p.Bodies.Add
            body.Name=w(1)
            p.InWorkObject=body
            Set el=g.AddNewPlaneOffset(p.CreateReferenceFromObject(p.OriginElements.PlaneZX),Num(w(2))-Num(w(3)),False)
            h.AppendHybridShape el
            p.Update
            Set sk=body.Sketches.Add(p.CreateReferenceFromObject(el))
            Set f=sk.OpenEdition
            For i=4 To UBound(w) Step 2
                j=i+2
                If j>UBound(w) Then j=4
                Set el=f.CreateLine(Num(w(i+1)),Num(w(i)),Num(w(j+1)),Num(w(j)))
            Next
            sk.CloseEdition
            p.Update
            Set pad=p.ShapeFactory.AddNewPad(sk,Num(w(3)))
        Case "axial"
            Set body=p.MainBody
            body.Name=w(1)
            p.InWorkObject=body
            Set sk=body.Sketches.Add(p.CreateReferenceFromObject(p.OriginElements.PlaneYZ))
            sk.SetAbsoluteAxisData Array(0,0,0,0,1,0,0,0,1)
            Set f=sk.OpenEdition
            If w(3)="ring" Then
                Set el=f.CreateClosedCircle(0,0,Num(w(4)))
                Set el=f.CreateClosedCircle(0,0,Num(w(5)))
            Else
                a=Num(w(4))
                b=Num(w(5))
                Set el=f.CreateLine(-a,0,a,0)
                Set el=f.CreateLine(a,0,a,b)
                Set el=f.CreateLine(a,b,-a,b)
                Set el=f.CreateLine(-a,b,-a,0)
            End If
            sk.CloseEdition
            p.Update
            Set pad=p.ShapeFactory.AddNewPad(sk,pr.Item(w(2)).Value)
            Set r=p.Relations.CreateFormula("DrivePad","",pad.FirstLimit.Dimension,w(2))
        Case "color"
            Paint doc,p.Bodies.Item(w(1)),CInt(w(2)),CInt(w(3)),CInt(w(4))
        Case "fta"
            Set s=p.AnnotationSets.Add("ISO")
            Set v=s.TPSViewFactory.CreateView(p.CreateReferenceFromObject(p.OriginElements.PlaneXY),1)
            s.ActiveView=v
            Set a=p.UserSurfaces.Generate(p.CreateReferenceFromObject(p.FindObjectByName(w(1))))
            Set b=p.UserSurfaces.Generate(p.CreateReferenceFromObject(p.FindObjectByName(w(2))))
            Set u=p.UserSurfaces.MakeUserSurfaceNode(a,b)
            Set an=s.AnnotationFactory.CreateNonSemanticDimension(u,1,0)
            an.Name="FTA_Span"
            Set d=an.Dimension3D.Get2dAnnot()
            d.SetTolerances 1,"TOL_NUM2","0.15","-0.05",0.15,-0.05,0
            Hide doc,an
        End Select
        p.Update
    Next
    Hide doc,h
    Hide doc,p.OriginElements.PlaneXY
    Hide doc,p.OriginElements.PlaneYZ
    Hide doc,p.OriginElements.PlaneZX
    p.InWorkObject=p.MainBody
    p.Update
    CATIA.ActiveWindow.ActiveViewer.Reframe
    BuildPart="OK"
End Function
Sub Paint(doc,el,r,g,b)
    Dim sel
    Set sel=doc.Selection
    sel.Clear
    sel.Add el
    sel.VisProperties.SetRealColor r,g,b,1
    sel.Clear
End Sub
Sub Hide(doc,el)
    Dim sel
    Set sel=doc.Selection
    sel.Clear
    sel.Add el
    sel.VisProperties.SetShow 1
    sel.Clear
End Sub
Function Num(s)
    Num=CDbl(Replace(s,".",Mid(CStr(1.5),2,1)))
End Function
Function Place(inst,values)
    Dim v,i,x(11)
    v=Split(values," ")
    For i=0 To 11
        x(i)=Num(v(i))
    Next
    CATIA.ActiveDocument.Product.Products.Item(inst).Position.SetComponents x
    Place="OK"
End Function
Function Mate(key,kind,one,two,gap)
    Dim doc,root,cs,r1,r2,c,pre
    Set doc=CATIA.ActiveDocument
    Set root=doc.Product
    Set cs=root.Connections("CATIAConstraints")
    pre=root.PartNumber & "/"
    Set r1=root.CreateReferenceFromName(pre & one)
    If kind=0 Then
        Set c=cs.AddMonoEltCst(0,r1)
    Else
        Set r2=root.CreateReferenceFromName(pre & two)
        Set c=cs.AddBiEltCst(CInt(kind),r1,r2)
    End If
    c.Name=key
    If kind=1 Then
        c.Dimension.Value=gap
        c.Dimension.MaximumTolerance=0.00005
        c.Dimension.MinimumTolerance=-0.00005
    End If
    If Left(key,4)="Off_" Then c.Deactivate
    Hide doc,c
    Mate=c.Name & " " & c.GetConstraintElement(1).DisplayName
    If kind<>0 Then Mate=Mate & " / " & c.GetConstraintElement(2).DisplayName
End Function
'''

def make_parts():
    return {
        "Housing": ["param Cavity 80 0.15 -0.05", "pad Channel 12 24 -4 -14 80 -14 80 -11 0 -11 0 11 -4 11",
                    "color Channel 87 126 164", "plane Seat X 0", "plane Flange X 80 Cavity", "point Side 20 12 -12"],
        "Spacer": ["param Thickness 15 0.05 -0.05", "axial Collar Thickness ring 8 4", "color Collar 241 174 66",
                   "plane Left X 0", "plane Right X 15 Thickness"],
        "GearHub": ["param Width 42 0 -0.1", "axial Hub Width ring 10 4", "color Hub 52 161 160",
                    "plane Left X 0", "plane Gap X 42 Width", "point AxisStart 0 0 0", "point AxisEnd 42 0 0 Width",
                    "line Axis AxisStart AxisEnd"],
        "EndCap": ["param Reach 20 0.08 -0.04", "axial Nose Reach ring 7 3", "color Nose 191 104 68",
                   "plane Gap X 0", "plane Shoulder X 20 Reach"],
        "UnrelatedBracket": ["pad Mount 17 5 0 0 8 0 8 3 3 3 3 12 0 12", "color Mount 151 158 172",
                             "point Foot 0 12 0"],
        "BaseBlock": ["pad Wedge 10 20 -9 -7 58 -7 58 0 14 0 14 8.082903768654761 0 0 -9 0", "color Wedge 79 111 146",
                      "point Hinge 0 0 0", "point Post 45.96152422706632 0 0", "point Spare 6 0 0"],
        "InclinedArm": ["param ArmLength 60 0.12 -0.12", "param ArmHeight 12 0.06 -0.06",
                        "pad Arm 6 12 0 0 12 0 12 12 60 12 60 24 0 24", "color Arm 36 158 163", "point Foot 0 0 0",
                        "point Corner 60 0 12 ArmLength", "point Tip 60 0 12 ArmLength"],
        "SensorStop": ["param StopHeight 35.392304845413264 0.04 -0.04",
                       "pad Post 5 10 0 0 10 0 10 35.392304845413264 0 35.392304845413264",
                       "color Post 229 145 57", "point Foot 0 0 0", "plane Gap Z 35.392304845413264 StopHeight"],
        "SinglePart_StepBlock": ["param StepA 25 0.1 -0.04", "param StepB 12 0.03 -0.03", "param StepC 8 0 0",
                                 "real", "pad Steps 8 16 0 0 45 0 45 6 37 6 37 12 25 12 25 18 0 18",
                                 "color Steps 62 137 167", "point Start 0 0 0", "point Finish 45 0 0 StepA+StepB+StepC",
                                 "point Joint 25 0 0 StepA", "line Axis Start Finish", "fta Start Joint"]
    }

def generate(dest):
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("New empty output directory required")
    app = win.GetActiveObject("CATIA.Application")
    assert app.Visible and app.SystemConfiguration.Release == 33
    with tempfile.TemporaryDirectory(prefix="F62_builder_") as td:
        script = Path(td)/"Make.CATScript"
        script.write_text(VB, encoding="ascii")
        def call(fn, *args):
            print(fn,args[0],flush=True)
            print(app.SystemService.ExecuteScript(td,1,script.name,fn,args),flush=True)
        prior=app.DisplayFileAlerts
        app.DisplayFileAlerts=False
        try:
            for key,program in make_parts().items():
                doc=app.Documents.Add("Part")
                try:
                    call("BuildPart",key,";".join(program))
                    doc.SaveAs(str(dest/f"F62_{key}.CATPart"))
                finally:
                    doc.Close()
            def assembly(title, placements, mates):
                docs=[]
                asm=app.Documents.Add("Product")
                try:
                    root=asm.Product
                    root.PartNumber="F62_"+title
                    for key,x,y,z,angle in placements:
                        part=app.Documents.Open(str(dest/f"F62_{key}.CATPart"))
                        docs.append(part)
                        asm.Activate()
                        inst=root.Products.AddComponent(part.Product)
                        inst.Name=key+".1"
                        co,si=math.cos(math.radians(angle)),math.sin(math.radians(angle))
                        call("Place",inst.Name,f"{co} 0 {si} 0 1 0 {-si} 0 {co} {x} {y} {z}")
                    for name,kind,one,two in mates:
                        call("Mate",name,kind,one,two,1.5)
                    root.Update()
                    for i in range(1,root.Connections("CATIAConstraints").Count+1):
                        c=root.Connections("CATIAConstraints").Item(i)
                        print(c.Name,c.Status,flush=True)
                    app.ActiveWindow.ActiveViewer.Reframe()
                    asm.SaveAs(str(dest/f"F62_{title}.CATProduct"))
                finally:
                    asm.Close()
                    for part in reversed(docs):
                        part.Close()
            assembly("1D_AxialStackup",[("Housing",0,0,0,0),("Spacer",0,0,0,0),("GearHub",15,0,0,0),
                ("EndCap",61.5,0,0,0),("UnrelatedBracket",20,0,-12,0)],[
                ("Ground",0,"Housing.1/!",""),("Seat_contact",2,"Housing.1/!Seat","Spacer.1/!Left"),
                ("Hub_contact",2,"Spacer.1/!Right","GearHub.1/!Left"),
                ("Gasket_Offset",1,"Housing.1/!Flange","EndCap.1/!Shoulder"),
                ("Side_mount",2,"Housing.1/!Side","UnrelatedBracket.1/!Foot"),
                ("Off_shortcut",2,"GearHub.1/!Gap","EndCap.1/!Gap")])
            assembly("3D_AngledBracketAsm",[("BaseBlock",0,0,0,0),("InclinedArm",0,0,0,30),
                ("SensorStop",45.96152422706632,0,0,0)], [("Ground",0,"BaseBlock.1/!",""),
                ("Arm_mount",2,"BaseBlock.1/!Hinge","InclinedArm.1/!Foot"),
                ("Sensor_mount",2,"BaseBlock.1/!Post","SensorStop.1/!Foot")])
        finally:
            app.DisplayFileAlerts=prior
    book=Workbook()
    cover=book.active
    cover.title="项目封面_Cover"
    cover.sheet_view.showGridLines=False
    cover.column_dimensions["B"].width=64
    for row,text,size in [(4,"精密装配工程",26),(6,"关键尺寸与公差分析",16),(8,"样件评审版  v0.1",11)]:
        cell=cover.cell(row,2,text)
        cell.font=Font(name="Microsoft YaHei",size=size,bold=row==4,color="143D5C")
        cell.fill=PatternFill("solid",fgColor="E6F2F7")
        cover.row_dimensions[row].height=size*2
    book.save(dest/"F62_CustomTemplate_Sample.xlsx")

if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[2]=="--worker":
        generate(Path(sys.argv[1]).resolve())
    else:
        import shutil
        target=Path(sys.argv[1]).resolve()
        target.mkdir(parents=True,exist_ok=True)
        if any(target.iterdir()):
            raise ValueError("Choose an empty directory")
        # Retire the original absolute paths so CATIA resolves sibling copies.
        with tempfile.TemporaryDirectory(prefix="F62_original_") as stage:
            subprocess.run([sys.executable,"-u",__file__,stage,"--worker"],timeout=240,check=True)
            for file in Path(stage).iterdir():
                shutil.copy2(file,target/file.name)
