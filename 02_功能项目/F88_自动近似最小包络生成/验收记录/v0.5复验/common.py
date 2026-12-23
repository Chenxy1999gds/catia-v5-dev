"""Run from the F88 project root using .venv, in an interactive V5 session."""
from pathlib import Path
import os, sys, importlib.util, contextlib, threading, time, tempfile, shutil, json, subprocess
import win32com.client as w
import numpy as np
root = Path.cwd()
rec = root/'验收记录'
src = root/'源码'
arc = rec/'历史版本归档/v0.4'
qa = Path(__file__).resolve().parent
samples = [root/'测试样件'/f'F88_{s}.CATPart' for s in ('SkewBlock','DegenerateAndWire','OptBenchmark')]+[next(root.parent.glob('F01_*/测试样件/*Tube.CATPart'))]
main = 'F88_AutoBoundingBox.CATScript'
def loadmod(folder):
    spec=importlib.util.spec_from_file_location("box",folder/'F88_AutoBoundingBox.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
b=loadmod(src)
old=loadmod(arc)
if os.environ.get("F88_TEST_MONIKER"):
    a=w.GetObject(os.environ["F88_TEST_MONIKER"]).Connection()
else:
    a=w.GetActiveObject("CATIA.Application")
@contextlib.contextmanager
def limit(sec=45):
    def fail():
        print('timeout',flush=True)
        os._exit(124)
    t=threading.Timer(sec,fail)
    t.daemon=True
    t.start()
    try:yield
    finally:t.cancel()
def call(path,func,*args):
    with limit():return a.SystemService.ExecuteScript(str(path.parent),1,path.name,func,args)
@contextlib.contextmanager
def case(i):
    with tempfile.TemporaryDirectory(prefix="F88QA_") as td,limit(180):
        path=Path(td)/('qa_'+Path(td).name+'.CATPart')
        if i is None:
            d=a.Documents.Add('Part')
        else:
            shutil.copyfile(samples[i] if isinstance(i,int) else i,path)
            d=a.Documents.Open(str(path))
            assert Path(d.FullName).resolve()==path.resolve()
        try:yield d
        finally:
            alerts=a.DisplayFileAlerts
            a.DisplayFileAlerts=False
            try:d.Close()
            finally:a.DisplayFileAlerts=alerts
def run(d,t,py=False,high=False,each=False,baseline=False):
    folder,mod=(arc,old) if baseline else (src,b)
    with limit():
        start=time.perf_counter()
        if py:
            if baseline:r=mod.create_box(a,d,t)
            else:r=mod.create_box(a,d,t,combined=not each,high_precision=high)
        elif high or isinstance(t,(list,tuple)):
            r=call(folder/main,'BuildAutoBoxMulti',d,t,not each,high)
        else:r=call(folder/main,'BuildAutoBox',d,t)
        return time.perf_counter()-start,r
if __name__=='__main__':
    print(a.Windows.Count,a.Visible,a.RefreshDisplay,a.DisplayFileAlerts)
    for i in map(int,sys.argv[1:]):
        for py in (False,True):
            with case(i) as d:
                p=d.Part
                t=p.MainBody if i!=1 else p.HybridBodies.Item(1)
                print(i,t.Name,py,flush=True)
                dt,r=run(d,t,py)
                print(dt,r,flush=True)
                if p.Parameters.RootParameterSet.ParameterSets.Count:
                    name=p.HybridBodies.Item(p.HybridBodies.Count).Name
                    v=p.Parameters.RootParameterSet.ParameterSets.Item(name).DirectParameters.Item("Volume")
                    print(v.Value, v.ValueAsString(),p.AxisSystems.Count)
