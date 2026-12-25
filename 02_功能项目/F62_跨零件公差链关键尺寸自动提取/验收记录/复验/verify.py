"""Run one case in a dedicated visible B33 session. Invoke with: verify.py CASE CNEXT_PID"""
from pathlib import Path
import contextlib, datetime, hashlib, json, math, os, platform, re, shutil, struct, subprocess, sys, tempfile, zipfile
import win32com.client as win
import win32gui, win32process
import openpyxl as xl
from openpyxl.formula.tokenizer import Tokenizer

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/"源码"
REC=ROOT/"验收记录"
DATA=REC/"机验数据"
ART=REC/"机验产物"
SHOTS=REC/"机验截图"
BASE=ROOT/"测试样件"
ZIP=ROOT/"打包构建/F62_v0.1_免安装.zip"
EXE=Path("runtime/F62_Engine/F62_Engine.exe")
BR="F62_CatiaBridge.CATScript"
LA="F62_StartPython.CATScript"
TEMP=Path(tempfile.gettempdir())
DOCS=["","F62_1D_AxialStackup.CATProduct","F62_3D_AngledBracketAsm.CATProduct","F62_SinglePart_StepBlock.CATPart"]
NAMES=["","1D_AxialStackup","3D_AngledBracket","SinglePart"]
KEYS=["","1D","3D","Single"]
PID=int(sys.argv[2])
CASE=int(sys.argv[1])
sys.path.insert(0,str(SRC))
import F62_ToleranceStackup as f


def digest(p):
    with p.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest().upper()


def put(p,value):
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def check_process(name):
    titles=[]
    def cb(hwnd,unused):
        if win32process.GetWindowThreadProcessId(hwnd)[1]==PID:
            titles.append(win32gui.GetWindowText(hwnd))
    win32gui.EnumWindows(cb,None)
    assert any(name in t and "CATIA" in t for t in titles), (PID,name,titles[:8])


def close(doc):
    old=app.DisplayFileAlerts
    try:
        app.DisplayFileAlerts=False
        doc.Close()
    finally:
        app.DisplayFileAlerts=old


def call(method,*args,source=SRC,module=BR):
    with f.deadline(120):
        result=app.SystemService.ExecuteScript(str(source),1,module,method,tuple(map(str,args)) if method!="ResolveLaunchCommand" else args)
    assert isinstance(result,str) and not result.startswith("ERROR|"),(method,result)
    return result


@contextlib.contextmanager
def opened(index):
    td=Path(tempfile.mkdtemp(prefix=f"F62_C{CASE}_"))
    src=td/"copy"
    shutil.copytree(BASE,src)
    file=src/DOCS[index]
    print("Open",file,flush=True)
    before=app.Documents.Count
    doc=app.Documents.Open(str(file))
    links=[]
    try:
        assert Path(doc.FullName)==file
        check_process(doc.Name)
        if index in (1,2):
            parts=doc.Product.Products
            assert parts.Count=={1:5,2:3}[index]
            for i in range(1,parts.Count+1):
                link=Path(parts.Item(i).ReferenceProduct.Parent.FullName)
                assert link.parent==src and digest(link)==digest(BASE/link.name),link
                links.append(str(link))
        yield doc,src,td,links
    finally:
        if Path(doc.FullName)==file:
            close(doc)
        assert app.Documents.Count==before,("Document leak",app.Documents.Count,before)
        assert all(digest(p)==digest(BASE/p.name) for p in src.iterdir() if p.is_file())
        print("Closed",doc_name(index),flush=True)


def doc_name(i):
    return DOCS[i]


def run(cmd,td,env=None,stdin="",code=0,timeout=240):
    print("run",*cmd,flush=True)
    proc=subprocess.run(list(map(str,cmd)),cwd=td,input=stdin.encode(),capture_output=True,timeout=timeout,env=env)
    out=(proc.stdout+proc.stderr).decode("utf-8","replace")
    assert proc.returncode==code,(proc.returncode,out[-2200:])
    assert "Traceback" not in out,out[-700:]
    return out


def resolve_tests(td):
    # A helper changes only this private CNEXT process environment, restored in finally.
    helper=td/"Env.CATScript"
    helper.write_text('''Language="VBSCRIPT"
Function Env(k,v)
    Dim e
    Set e=CreateObject("WScript.Shell").Environment("PROCESS")
    Env="ok:" & e.Item(k)
    If v="" Then
        e.Remove k
    Else
        e.Item(k)=v
    End If
End Function
''',encoding="ascii")
    def change(k,v):
        return call("Env",k,v,source=td,module=helper.name)[3:]
    def resolve(d):
        return call("ResolveLaunchCommand",str(d),False,module=LA)
    g=td/"G"
    p=g/"P"
    d=p/"D"
    d.mkdir(parents=True)
    for file in (BR,"F62_ToleranceStackup.py"):
        shutil.copy2(SRC/file,d/file)
    def touch(file):
        file.parent.mkdir(exist_ok=True,parents=True)
        file.touch()
        return file
    fake=touch(td/"WindowsApps/python.exe")
    real=touch(td/"bin/python.exe")
    explicit=touch(td/"chosen/F62_Engine.exe")
    old=touch(td/"old/F62_Engine.exe")
    memory=touch(td/"CATIA_F62/runtime_path.txt")
    memory.write_text(str(old),encoding="utf-16")
    env={"LOCALAPPDATA":td,"PATH":f"{fake.parent};{real.parent}","F62_ENGINE_EXE":explicit,"F62_HOME":"","F62_PROJECT_DIR":""}
    saved={}
    log={}
    try:
        for k,v in env.items():
            saved[k]=change(k,str(v))
        paths=[explicit]+[touch(base/name) for base in (d,p) for name in (EXE,"F62_Engine/F62_Engine.exe","F62_Engine.exe")]+[old]
        paths.extend(touch(base/name) for base in (d,p) for name in ("python/python.exe","runtime/python/python.exe"))
        paths.extend(touch(base/name) for name in ("_runtime/F62_Engine/F62_Engine.exe","_runtime/python/python.exe") for base in (d,p,g))
        paths.extend(touch(base/".venv/Scripts/python.exe") for base in (d,p))
        paths.append(real)
        for i,path in enumerate(paths):
            cmd=resolve(d)
            assert f'"{path}"' in cmd and f'--bridge-dir "{d}"' in cmd,(i,path,cmd)
            log[str(path.relative_to(td))]=cmd
            path.unlink()
        change("F62_ENGINE_EXE","")
        missing=app.SystemService.ExecuteScript(str(SRC),1,LA,"ResolveLaunchCommand",(str(d),False))
        assert missing.startswith("ERROR|"),missing
        log["WindowsApps_only"]=missing
        exe=touch(d/EXE)
        for k in ("F62_HOME","F62_PROJECT_DIR","F62_ENGINE_EXE"):
            change(k,str(exe if k=="F62_ENGINE_EXE" else d))
            log[k]=resolve("")
            assert str(exe) in log[k],log[k]
            change(k,"")
        memory.write_text(str(exe),encoding="utf-16")
        log["memory_reverse"]=resolve("")
        assert str(exe) in log["memory_reverse"]
    finally:
        for k,v in saved.items():
            change(k,v)
    log["package"]=resolve(SRC)
    assert str(ROOT/EXE) in log["package"]
    assert call("LaunchF62",SRC,"--self-check",module=LA)==""
    return log


def case0():
    data=dict(windows=platform.platform(),python=sys.version,catia=app.FullName,visible=app.Visible,
              bridge=call("Probe",""),launcher=call("Probe","",module=LA),bytes={},units={})
    assert data["bridge"]=="v0.1|33|4" and data["launcher"]=="v0.1"
    for file in (LA,BR):
        raw=(SRC/file).read_bytes()
        assert raw.isascii() and not re.search(rb"(?<!\r)\n|\r(?!\n)",raw)
        assert raw.splitlines()[:2]==[b'Language="VBSCRIPT"',b'Const SCRIPT_VERSION = "v0.1"']
        assert re.search(rb"(?im)^\s*Dim sel\s*$",raw) and not re.search(rb"(?i)\bAs Selection\b",raw)
        data["bytes"][file]=dict(sha256=digest(SRC/file),crlf=raw.count(b"\r\n"),ascii=True,bom=False)
    js="""import fs from 'node:fs';import {validateCATScript} from './04_流程管理/lib/releaser.mjs';
for(const p of process.argv.slice(1)) console.log(validateCATScript(fs.readFileSync(p),p))"""
    data["validator"]=run(["node","--input-type=module","-e",js,SRC/LA,SRC/BR],ROOT.parents[1])
    for i in (3,1):
        with opened(i) as (doc,src,td,links):
            call("ProbeUnits",td/"units.tsv")
            rows=[x.split("\t") for x in (td/"units.tsv").read_text(encoding="utf-8-sig").splitlines()]
            checks=[x for x in rows if (x[0]=="PAR" and x[3] in ("Cavity","StepA","UnitlessRatio","ProbeAngle"))
                    or x[0]=="FTA" or (x[0]=="CST" and x[2]=="Gasket_Offset")]
            data["units"][doc.Name]=dict(raw=checks,links=links)
            expected={"Cavity":(80,-.00005,.00015),"StepA":(25,-.00004,.0001),"UnitlessRatio":(2,-.02,.03),"ProbeAngle":(30,-.001,.002)}
            for row in checks:
                if row[0]=="PAR":
                    assert tuple(float(row[j]) for j in (5,7,8))==expected[row[3]]
            if i==3:
                assert len(checks)==4
                fta=next(x for x in checks if x[0]=="FTA")
                assert len(fta[4:11])==7 and [float(fta[k]) for k in (3,8,9)]==[25,.15,-.05]
                data["resolver"]=resolve_tests(td)
            else:
                assert len(checks)==2 and next(x for x in checks if x[0]=="CST")[9:]==["1.5","-0.00005","0.00005"]
    return data


def capture(doc,td,key):
    path=td/(key+".png")
    result=call("CaptureView",doc.Name,path,"iso")
    if key=="3D_after":
        # One less zoom step for a tall path on this ultrawide display.
        wider=td/"Wider.CATScript"
        export=(SRC/BR).read_text(encoding="ascii").split("Sub ExportPng(",1)[1]
        wider.write_text("""Language="VBSCRIPT"
Function WiderView(file)
    Dim viewer,old(2)
    Set viewer=CATIA.ActiveWindow.ActiveViewer
    viewer.GetBackgroundColor old
    viewer.PutBackgroundColor Array(0.98,0.99,1)
    viewer.ZoomOut
    viewer.Update
    ExportPng viewer,file & ".bmp",file
    viewer.PutBackgroundColor old
    WiderView=CStr(viewer.Width) & "x" & CStr(viewer.Height)
End Function
Sub ExportPng("""+export,encoding="ascii")
        path.rename(td/"tight.png")
        result=call("WiderView",path,source=td,module=wider.name)
    header=path.read_bytes()[:24]
    assert header.startswith(b"\x89PNG\r\n\x1a\n")
    w,h=struct.unpack(">II",header[16:])
    assert w>=1280 and h>=720 and result==f"{w}x{h}"
    shutil.copy2(path,SHOTS/path.name)
    return dict(file=path.name,dimensions=result,sha256=digest(path))


def compare(result,i):
    s=result["summary"]
    links=result["links"]
    assert s["closure_error_mm"]<.001 and s["closure"]=="PASS"
    errors={}
    def eq(k,v,ref,limit=1e-5):
        errors[k]=abs(v-ref)
        assert errors[k]<limit,(k,v,ref)
    if i==1:
        assert [p.split("/")[-1] for p in result["path"]]==["GearHub.1","Spacer.1","Housing.1","EndCap.1"]
        assert any("Off_shortcut" in x and "忽略" in x for x in result["log"])
        assert all("UnrelatedBracket" not in r["part"] for r in links)
        assert len(links)==5
        for r,ref in zip(links,[(42,0,-.1,-1),(15,.05,-.05,-1),(80,.15,-.05,1),(1.5,.05,-.05,1),(20,.08,-.04,-1)]):
            for k,x in zip(["L","ES","EI","alpha"],ref):
                eq(r["id"]+k,r[k],x)
        t=math.sqrt(.0211)
        ppm=5e5*(math.erfc(.28*3/t/math.sqrt(2))+math.erfc(.32*3/t/math.sqrt(2)))
        for k,v in dict(nominal=4.5,mean=4.58,wc=.31,wc_min=4.27,wc_max=4.89,rss=t,rss_min=4.58-t,
                        rss_max=4.58+t,mrss=1.5*t,sigma=t/3,cp=.3/t,cpk=.28/t,ppm=ppm,spa=4.5).items():
            eq(k,s[k],v)
        assert s["wc_status"]=="FAIL" and s["rss_status"]=="PASS"
    elif i==2:
        co=math.sqrt(3)/2
        world=result["nodes"][result["path"][0]]["world"]
        for j,x in enumerate([co,0,.5,0,1,0,-.5,0,co,0,0,0]):
            eq(f"matrix_{j}",world[j],x)
        for j,x in enumerate((.5,co,-1)):
            eq(f"alpha_{j}",links[j]["alpha"],x)
        eq("spa",s["spa"],5)
        for axis,nom,wc,rss in [("X",60*co-6,.12*co+.03,math.hypot(.12*co,.03)),("Y",0,0,0),
                                ("Z",5,.06+.06*co+.04,math.sqrt(.06**2+(.06*co)**2+.04**2))]:
            for k,v in (("nominal",nom),("wc",wc),("rss",rss)):
                eq(axis+k,s["axes"][axis][k],v)
        mc=s["mc"]
        assert mc["seed"]==2026062 and mc["samples"]==50000
        for k in ("projected","euclidean","radial"):
            assert len(mc[k]["counts"])==20 and sum(mc[k]["counts"])==50000
        eq("MC_relative",mc["projected"]["std"]*3/s["rss"],1,.02)
    else:
        eq("spa",s["spa"],45)
        assert len(links)==3 and links[-1]["ES"]==.2 and links[-1]["EI"]==-.2
        assert any(r[0]=="FTA" and r[2]=="FTA_Span" for r in result["trace"])
    for method in ("wc","rss"):
        eq(method+"_share",sum(x[method+"_share"] for x in links),1)
    return errors

def verify_viz(path,res,i):
    d=app.Documents.Open(str(path))
    try:
        assert Path(d.FullName)==path
        body=d.Part.HybridBodies.Item("F62_Stackup_Path_Viz")
        count=body.HybridShapes.Count
        assert count>=3*(1+len(res["links"])),count
        colors={}
        td=path.parent
        helper=td/"ReadColor.CATScript"
        helper.write_text("""Language="VBSCRIPT"
Function ColorCheck(unused)
    Dim doc,sel,h,i,r,g,b,ln,buf
    Set doc=CATIA.ActiveDocument
    Set sel=doc.Selection
    Set h=doc.Part.HybridBodies.Item("F62_Stackup_Path_Viz").HybridShapes
    For i=3 To h.Count Step 3
        Set ln=h.Item(i)
        sel.Clear
        sel.Add ln
        sel.VisProperties.GetRealColor r,g,b
        buf=buf & ln.Name & "|" & r & "," & g & "," & b & vbLf
    Next
    sel.Clear
    ColorCheck=buf
End Function
""",encoding="ascii")
        for line in call("ColorCheck","",source=td,module=helper.name).splitlines():
            name,rgb=line.split("|")
            colors[name]=rgb
        assert colors["SPA_Gap"]==("192,0,0" if i==1 else "0,176,80"),colors
        for link in res["links"]:
            positive=link["alpha"]>=0
            assert colors[("Plus_" if positive else "Minus_")+link["id"]]==("0,112,192" if positive else "237,125,49"),colors
        ps=d.Part.Parameters.RootParameterSet.ParameterSets.Item("F62_Stackup_Results").DirectParameters
        values={ps.Item(j).Name.split("\\")[-1]:ps.Item(j).Value for j in range(1,ps.Count+1)}
        assert len(values)==11 and values["Script_Version"]=="v0.1" and values["Analysis_Mode"]==res["mode"]
        for label,k in zip(["Nominal_Gap_mm","Mean_Gap_mm","SPA_Measured_Gap_mm","Closure_Error_mm","WC_Min_mm",
                            "WC_Max_mm","RSS_Min_mm","RSS_Max_mm","Cpk"],
                           ["nominal","mean","spa","closure_error_mm","wc_min","wc_max","rss_min","rss_max","cpk"]):
            v=res["summary"][k]
            if v is None:
                assert values[label]=="N/A"
            else:
                assert abs(values[label]-v)<1e-8
        return dict(colors=colors,hybrid_shapes=count,parameters=values,sha256=digest(path))
    finally:
        close(d)


def analyze_case(i,portable=None,env=None):
    with opened(i) as (doc,src,td,links):
        key=KEYS[i]
        out=td/"result.json"
        viz=td/("F62_v01_"+(key+"_Stackup" if i!=3 else "SinglePart")+"_Viz.CATPart")
        report=td/("F62_v01_"+NAMES[i]+"_Report.xlsx")
        cmd=[portable/EXE] if portable else [sys.executable,"-B",SRC/"F62_ToleranceStackup.py"]
        args=["--doc",doc.Name,"--chain-config",src/f"F62_{key}.json","--direction","Z" if i==2 else "X",
              "--mode","3d" if i==2 else "1d","--general-tol","iso2768-m","--yes"]
        if i!=3:
            args.extend(["--auto-chain","--lsl",str(4.3 if i==1 else 4.7),"--usl",str(4.9 if i==1 else 5.3)])
        else:
            args.extend(["--lsl","44.5"])
        if i==2:
            args.extend(["--template",src/"F62_CustomTemplate_Sample.xlsx"])
        data=dict(doc=doc.Name,copied_links=links,inputs=str(src))
        if not portable:
            data["before"]=capture(doc,td,key+"_before")
        try:
            run(cmd+args+["--output",report,"--json-out",out,"--viz-part-out",viz],td,env,timeout=360)
            res=read(out)
            data["errors"]=compare(res,i)
            print("SPA",res["summary"]["spa"],"max error",max(data["errors"].values()),flush=True)
            assert Path(app.ActiveDocument.FullName)==viz
            if not portable:
                data["after"]=capture(app.ActiveDocument,td,key+"_after")
        finally:
            if viz.is_file() and Path(app.ActiveDocument.FullName)==viz:
                close(app.ActiveDocument)
        data["reopen"]=verify_viz(viz,res,i)
        data["result"]=res
        data["xlsx_sha256"]=digest(report)
        if not portable:
            for file in (viz,report):
                shutil.copy2(file,ART/file.name)
        else:
            expected=read(DATA/f"Case{i}.json")["result"]
            assert res["summary"]==expected["summary"] and res["links"]==expected["links"]
            data["source_match"]=True
        if i==3:
            args[args.index("iso2768-m")]="none"
            none=td/"none.json"
            run(cmd+args+["--json-out",none],td,env)
            missed=read(none)
            assert missed["links"][-1]["ES"]==missed["links"][-1]["EI"]==0
            assert "Untoleranced" in missed["links"][-1]["note"]
            assert abs(res["summary"]["wc"]-missed["summary"]["wc"]-.2)<1e-9
            data["none"]={"links":missed["links"],"summary":missed["summary"]}
            assert xl.load_workbook(report).worksheets[1]["F4"].fill.fgColor.rgb.endswith("FFE9B6")
            extra=read(src/"F62_Single.json")
            extra["links"][0]["name"]="FTA_Span"
            extra["links"][1].pop("name")
            extra["links"][1]["measure"]=[[extra["links"][1]["part"],n] for n in ("Joint","Finish")]
            extra["links"].pop()
            put(td/"fallback.json",extra)
            run(cmd+["--doc",doc.Name,"--chain-config",td/"fallback.json","--yes","--json-out",td/"fallback_result.json"],td)
            data["fallback"]=read(td/"fallback_result.json")["links"]
            assert [x["source"] for x in data["fallback"]]==["FTA_3D","SPA_Measure"]
        return data


def case1():
    return analyze_case(1)


def case2():
    return analyze_case(2)


def case3():
    return analyze_case(3)

def case4():
    td=Path(tempfile.mkdtemp(prefix="F62_excel_"))
    template=td/"template.xlsx"
    shutil.copy2(BASE/"F62_CustomTemplate_Sample.xlsx",template)
    excel=win.DispatchEx("Excel.Application")
    excel.Visible=False
    excel.DisplayAlerts=False
    data=dict(version=excel.Version,build=excel.Build,reports={})
    try:
        for i in (1,2,3):
            path=td/f"case{i}.xlsx"
            shutil.copy2(ART/f"F62_v01_{NAMES[i]}_Report.xlsx",path)
            wb=xl.load_workbook(path)
            expected=read(DATA/f"Case{i}.json")["result"]
            s=expected["summary"]
            assert wb.sheetnames==(["项目封面_Cover"]+f.SHEETS if i==2 else f.SHEETS[:3]),wb.sheetnames
            su,det,trace=[wb[name] for name in f.SHEETS[:3]]
            assert det.max_column==22 and len(su._charts)==1 and su._charts[0].type=="col"
            assert all(sheet.freeze_panes for sheet in [su,det,trace])
            assert all(row[j-1].data_type=="f" for row in list(det.rows)[1:-1] for j in (13,14,16,17,18,19,20,21))
            formulas=[c.value for sh in (su,det) for row in sh for c in row if c.data_type=="f"]
            for text in formulas:
                assert Tokenizer(text).items and "#REF!" not in text
            for keyword in ("SUMPRODUCT(","SQRT(","ABS(","NORM.DIST(","IF(","SUM("):
                assert any(keyword in text for text in formulas)
            if i==2:
                original=xl.load_workbook(template)
                before,after=original.active,wb.worksheets[0]
                assert before.title==after.title and before.sheet_view.showGridLines==after.sheet_view.showGridLines
                assert before.column_dimensions["B"].width==after.column_dimensions["B"].width
                for row in before:
                    for c in row:
                        v=after[c.coordinate]
                        assert v.value==c.value and v._style==c._style and before.row_dimensions[c.row].height==after.row_dimensions[c.row].height
                data["cover"]="项目封面_Cover: values/fills/fonts/style IDs, dimensions and gridlines preserved"
                original.close()
            wb.close()
            book=excel.Workbooks.Open(str(path),0,True)
            try:
                excel.CalculateFullRebuild()
                summary=book.Worksheets(f.SHEETS[0])
                detail=book.Worksheets(f.SHEETS[1])
                assert summary.ChartObjects().Count==1
                keys={7:"spa",8:"nominal",9:"mean",10:"closure_error_mm",11:"closure",12:"wc",13:"wc_min",14:"wc_max",
                      15:"wc_status",16:"wc_es",17:"wc_ei",18:"rss",19:"rss_min",20:"rss_max",21:"rss_status",22:"sigma",
                      23:"mrss",24:"mrss_min",25:"mrss_max",26:"mrss_status",27:"cp",28:"z_low",29:"z_up",30:"cpk",33:"yield_pct",34:"ppm"}
                values,errors={},{}
                for row,k in keys.items():
                    actual=summary.Cells(row,2).Value
                    ref=s[k] if k!="yield_pct" else s[k]/100
                    values[k]=actual
                    if ref is None or isinstance(ref,str):
                        assert actual==(ref or "N/A"),(k,actual,ref)
                    else:
                        errors[k]=abs(actual-ref)
                        assert errors[k]<1e-6,(k,actual,ref)
                for sheet in (summary,detail):
                    for row in sheet.UsedRange.Value:
                        assert not any(isinstance(x,int) and x<-2000000000 for x in row),row
                first=detail.Range("K2").Value
                detail.Range("K2").Value=first+.9
                excel.CalculateFull()
                assert abs(summary.Range("B12").Value-s["wc"]-.45*abs(expected["links"][0]["alpha"]))<1e-6
                assert summary.Range("E20").Value==expected["links"][0]["id"]
                detail.Range("K2").Value=first
                excel.CalculateFull()
                assert abs(summary.Range("B12").Value-s["wc"])<1e-6
                summary.ChartObjects(1).Chart.Export(str(td/f"case{i}_chart.png"),"PNG")
                data["reports"][str(i)]=dict(values=values,errors=errors,max_error=max(errors.values()),
                         formulas=len(formulas),chart_count=1,change_test="K2 + 0.9 -> B12 and E20; restored",sheets=wb.sheetnames)
            finally:
                book.Close(False)
    finally:
        excel.Quit()
    data["review_dir"]=str(td)
    return data

def case5():
    tests={}
    with opened(1) as (doc,src,td,links):
        exe=ROOT/EXE
        doc.Selection.Clear()
        nofile=td/"should_not_exist.xlsx"
        def trial(key,args,code,needle,stdin=""):
            count=app.Documents.Count
            out=run([exe,*args,"--output",nofile,"--yes"],td,stdin=stdin,code=code)
            assert needle in out and not nofile.exists() and app.Documents.Count==count,(key,out[-500:])
            tests[key]=dict(code=code,tail=out[-170:],unchanged=count)
        trial("empty",[],5,"选择集为空")
        trial("missing_document",["--doc","F62_NoSuchDocument.CATPart"],4,"未找到")
        trial("missing_config",["--chain-config",td/"does-not-exist.json"],3,"配置文件不存在")
        trial("enter",["--from-catia"],0,"已取消","\n")
        trial("eof",["--from-catia"],0,"已取消")
        trial("unknown",["--from-catia"],0,"已取消","?\n")
        for key,ending in [("decline","n\n"),("blank_confirmation","\n"),("eof_confirmation","")]:
            trial(key,["--from-catia"],0,"已取消","a\nGearHub.1\nEndCap.1\n-\n1d\nX\n4.3\n4.9\n-\ny\n"+ending)
            assert "导出 Excel" in tests[key]["tail"]
        c=doc.Product.Connections("CATIAConstraints").Item("Gasket_Offset")
        try:
            c.Deactivate()
            trial("disconnected",["--auto-chain","--start-part","GearHub.1","--end-part","EndCap.1"],5,"没有可达路径")
        finally:
            c.Activate()
    with opened(3) as (doc,src,td,links):
        # A real tree selection processed by the unmodified bridge, not a synthetic list.
        sel=doc.Selection
        for name in ["StepA","StepB","StepC"]:
            sel.Add(doc.Part.Parameters.Item(name))
        try:
            run([ROOT/EXE,"--doc",doc.Name,"--yes","--json-out",td/"selected.json"],td)
            result=read(td/"selected.json")
            assert [x["short"] for x in result["links"]]==["StepA","StepB","StepC"]
            assert sel.Count2==3
            tests["preselection"]=[x["short"] for x in result["links"]]
        finally:
            sel.Clear()
    assert f.general(.49,"iso2768-m") is None and f.general(2001,"iso2768-f") is None
    for grade,table in f.TOL.items():
        for size,t in zip(f.BOUNDS,table):
            assert f.general(size,"iso2768-"+grade)==t
    tests["iso_bounds"]="24 upper boundaries + below minimum + unsupported fine range"
    # A second-stage check is run after the private session has closed (offline.py).
    return dict(tests=tests,offline=None)


def case6():
    base=TEMP/"F62_v01_portable_test"
    assert not base.is_relative_to(ROOT.parents[1])
    base.mkdir(exist_ok=True)
    with zipfile.ZipFile(ZIP) as z:
        names=z.namelist()
        assert len(names)==len(set(names))
        assert sorted(x for x in names if "/" not in x)==sorted([BR,LA,"README.md"])
        assert all(not Path(x).is_absolute() and ".." not in Path(x).parts and ".venv" not in x and
                   not x.lower().endswith((".py",".chm")) for x in names)
        assert all(x.startswith("runtime/F62_Engine/") for x in names if "/" in x)
        # Re-use only identical extractions. Never overwrite an unrelated file in TEMP.
        for file in base.rglob("*"):
            assert not file.is_symlink() and not file.is_junction()
            if file.is_file():
                name=file.relative_to(base).as_posix()
                assert name in names and digest(file)==hashlib.sha256(z.read(name)).hexdigest().upper(),file
        z.extractall(base)
        for name in names:
            reference=(SRC if name in (LA,BR) else ROOT)/name
            assert digest(reference)==digest(base/name)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("PYTHON","CONDA","F62_","VIRTUAL_ENV","_PYI","_CONDA"))}
    env["PATH"]=r"C:\Windows\System32;C:\Windows"
    check=json.loads(run([base/EXE,"--self-check"],base,env))
    assert check["frozen"] and check["version"]=="v0.1" and check["bridge_exists"] and not check["forbidden_loaded"]
    assert check["bridge_sha256"]==digest(base/BR) and Path(check["bridge_path"])==base/BR
    assert check["libraries"]==f.check(SRC)["libraries"] and all(check["capabilities"].values())
    data=dict(extracted=str(base),members=len(names),zip_sha256=digest(ZIP),path=env["PATH"],self_check=check,
              hashes={str(k):digest(base/k) for k in [LA,BR,EXE,"README.md"]},
              launcher=call("ResolveLaunchCommand",str(base),False,source=base,module=LA))
    assert str(base/EXE) in data["launcher"]
    for i in (1,2):
        data[f"case{i}"]=analyze_case(i,base,env)
    return data

def main():
    global app
    app=win.GetActiveObject("CATIA.Application")
    assert app.Visible and app.SystemConfiguration.Release==33
    check_process("CATIA")
    baseline={x.name:digest(x) for x in BASE.iterdir()}
    n=app.Documents.Count
    result=globals()[f"case{CASE}"]()
    assert app.Documents.Count==n
    assert {x.name:digest(x) for x in BASE.iterdir()}==baseline
    result.update(case=CASE,completed=datetime.datetime.now().astimezone().isoformat(),
                  pid=PID,initial_documents=n,final_documents=app.Documents.Count,base_hashes=baseline,
                  engine_sha256=digest(ROOT/EXE),bridge_sha256=digest(SRC/BR),launcher_sha256=digest(SRC/LA))
    put(DATA/f"Case{CASE}.json",result)
    print("Verified Case",CASE,flush=True)


if __name__=="__main__":
    if "--worker" in sys.argv:
        main()
    else:
        subprocess.run([sys.executable,"-B","-u",__file__,str(CASE),str(PID),"--worker"],timeout=900,check=True)
