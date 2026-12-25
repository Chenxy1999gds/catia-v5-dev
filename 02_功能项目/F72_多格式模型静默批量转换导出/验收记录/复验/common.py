import sys, os, time, json, shutil, subprocess, tempfile, hashlib, stat, math, re
from pathlib import Path
import win32com.client as win32
import pythoncom
SCRIPT_VERSION = "v0.1"
pr = Path.cwd()
src = pr/'源码'
rec = pr/'验收记录'
samples = pr/'测试样件'
w = Path(os.environ['TEST_F72_ROOT'])
key = w/'connect.key'
app = win32.Dispatch(pythoncom.GetRunningObjectTable().GetObject(pythoncom.CreateFileMoniker(str(key))).QueryInterface(pythoncom.IID_IDispatch)).Item("App")
assert app.SystemService.Environ('F72_TEST_KEY') == str(w/'connect.key')
def invoke(func,*args,folder=src,launcher=False):
    file = 'F72_StartBatchExport.CATScript' if launcher else 'F72_CatiaBridge.CATScript'
    return app.SystemService.ExecuteScript(str(folder),1,file,func,args or ("",))
def ev(body,*args):
    params=','.join('a'+str(i) for i in range(len(args)))
    return app.SystemService.Evaluate('Function ReadBack('+params+')\n'+body+'\nEnd Function',0,'ReadBack',args)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path, data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def clone(tag):
    dest=Path(tempfile.mkdtemp(prefix=tag,dir=w))/'in'
    shutil.copytree(samples,dest)
    for p in dest.rglob('*'):
        if p.is_file():p.chmod(stat.S_IWRITE|stat.S_IREAD)
    return dest

def check_links(folder):
    previous=app.DisplayFileAlerts
    app.DisplayFileAlerts=False
    result={}
    try:
        for name in ['F72_MiniAssembly.CATProduct','F72_Bracket_Drawing.CATDrawing']:
            p=folder/name
            if not p.is_file(): continue
            doc=app.Documents.Open(str(p))
            try:
                links=[]
                if name.endswith('CATProduct'):
                    for i in [1,2]:
                        child=doc.Product.Products.Item(i)
                        actual=Path(child.ReferenceProduct.Parent.FullName)
                        xyz=ev('Dim c(11)\na0.Position.GetComponents c\nReadBack=Join(c,",")',child)
                        links.append([str(actual),xyz])
                        assert actual==folder/('F72_AsmBase.CATPart' if i==1 else 'F72_AsmPin.CATPart'),actual
                        assert [float(t) for t in xyz.split(',')][-3:]==[25,-15,0 if i==1 else 12],xyz
                else:
                    assert doc.Sheets.Count==2
                    for i in [1,2]:
                        sheet=doc.Sheets.Item(i)
                        for j in range(1,sheet.Views.Count+1):
                            view=sheet.Views.Item(j)
                            if not view.IsGenerative():continue
                            item=view.GenerativeBehavior.Document
                            for k in range(6):
                                try:
                                    actual=Path(item.FullName)
                                    break
                                except Exception:item=item.Parent
                            else:raise RuntimeError("No linked document")
                            links.append([str(actual),sheet.Name,view.Name])
                            assert actual==folder/'F72_Bracket.CATPart',actual
                    assert len(links)==3,links
                result[name]=links
            finally:doc.Close()
    finally: app.DisplayFileAlerts=previous
    print("Links",result,flush=True)
    save(folder.parent/'links.json',result)
    return result
