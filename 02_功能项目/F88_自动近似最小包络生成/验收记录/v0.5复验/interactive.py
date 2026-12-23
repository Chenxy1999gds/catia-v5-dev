"""Test the real CLI on preselected disposable CATParts, never the menu dialogs."""
from checks import *
def choose(d,items):
    sel=d.Selection
    sel.Clear()
    for o in items:sel.Add(o)
    assert a.ActiveDocument.FullName==d.FullName and sel.Count2==len(items)
    assert [o.Name for o in b._preselection(d)]==[o.Name for o in items]
def test():
    assert not os.environ.get("F88_TEST_MONIKER"),"Use the default CATIA ROT session for the CLI."
    assert a.Windows.Count<=1, "Wait until the default session is free."
    data={}
    script=src/'F88_AutoBoundingBox.py'
    launcher=src/'F88_StartPython.CATScript'
    data['resolved']=call(launcher,'ResolveF88',str(root))
    for i,tests in [(0,[('default','',[],0),('cancel','n',[],0),('accept','y',[],1)]),
            (2,[('multiCancel','',[],0),('each','e',[],2),('both','y',['--mode','combined','--precision','high'],1)])]:
        with case(i) as d:
            p=d.Part
            items=[p.MainBody]
            if i==2:items.append(p.Bodies.Item(2))
            for k,ans,args,n in tests:
                choose(d,items)
                before=status(d)
                t=time.perf_counter()
                cmd=[sys.executable,'-B','-X','utf8',str(script),'--from-catia',*args]
                cp=subprocess.run(cmd,input=ans+'\n\n',capture_output=True,text=True,encoding='utf8',
                     timeout=65,creationflags=subprocess.CREATE_NO_WINDOW)
                data[k]=dict(seconds=time.perf_counter()-t,code=cp.returncode,out=cp.stdout,err=cp.stderr)
                print(k,data[k],flush=True)
                assert cp.returncode==0 and status(d)[5]==before[5]+n
            if i==2:
                choose(d,items)
                before=status(d)
                with tempfile.TemporaryDirectory(prefix='F88Launch_') as tmp:
                    path=Path(tmp)
                    shutil.copyfile(src/main,path/main)
                    # A temporary console driver supplies keystrokes to the unchanged CLI.
                    (path/script.name).write_text(
                        "import subprocess,sys,json,pathlib,time\ntime.sleep(.25)\n"
                        f"c=subprocess.run([sys.executable,'-B','-X','utf8',{str(script)!r},*sys.argv[1:]],"
                        "input='c\\n\\n',capture_output=True,text=True,encoding='utf8',timeout=60)\n"
                        "pathlib.Path(__file__).with_suffix('.json').write_text(json.dumps([c.returncode,c.stdout,c.stderr,sys.argv[1:]]))\n",
                        encoding='utf8')
                    t=time.perf_counter()
                    assert not call(launcher,'LaunchF88',tmp)
                    returned=time.perf_counter()-t
                    done=path/script.with_suffix('.json').name
                    while not done.exists() and time.perf_counter()-t<65:time.sleep(.1)
                    code,stdout,stderr,argv=json.loads(done.read_text())
                    data['async']=dict(return_s=returned,seconds=time.perf_counter()-t,code=code,out=stdout,err=stderr,argv=argv)
                    print(data['async'])
                    assert code==0 and '_Plus1_' in stdout and status(d)[5]==before[5]+1
                    time.sleep(.4)
    (rec/'命令行实测.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':test()
