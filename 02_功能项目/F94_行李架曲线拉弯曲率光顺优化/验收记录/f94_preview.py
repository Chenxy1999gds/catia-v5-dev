"""Source-only UI and calculus regression on captured M6 samples. No CATIA calls or writes."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"源码"))
import F94_FairingEngine as engine
import numpy as np


def verify(row):
    job=SimpleNamespace(q=np.array(row["samples"]),tail=np.array(row["retained"]))
    jet,fit=engine.fit_jet(job.tail)
    # Verify closed fourth-order seed and scale invariance separately from the optimizer.
    ret=np.array(fit["d2k_ret_A"])
    w=engine.distributions(6)
    assert engine.weights_ok(w).all() and np.allclose(w.sum(1),1)
    p=engine.control_net(w[:10],job.q,jet)
    p[:,2,1:]=engine.boundary_g4(p,jet,np.array(fit["fourth"]))
    p[:,1]=(p[:,0]+p[:,2])/2
    ref=engine.fairness(p,401,ret)
    assert ref["g4_jump"].max()<1e-13
    scaled=engine.fairness(3*p,401,ret/27)
    for key in ("e_dk","e_dk_peak","e_d2k","e_d2k_peak","e_g4","e_cinf"):
        np.testing.assert_allclose(ref[key],scaled[key],rtol=1e-7,atol=1e-8)

    def widgets(parent):
        for child in parent.winfo_children():
            yield child
            yield from widgets(child)

    results=[]
    solve=engine.solve
    def calculate(*args,**kwargs):
        r=solve(*args,**kwargs)
        results.append(dict(style=r["style"],target=r["target"],max_mm=r["deviation"]["max_mm"]))
        return r

    def test(root):
        root.update()
        children=list(widgets(root))
        buttons={w.cget("text"):w for w in children if isinstance(w,ttk.Button)}
        style=[w for w in children if isinstance(w,ttk.Combobox)][-1]
        target=next(w for w in children if isinstance(w,ttk.Entry) and w.get()=="1.0")
        graph=next(w for w in children if isinstance(w,tk.Canvas))
        def verify_graph():
            ids=graph.find_all()
            assert sum(graph.type(i)=="text" and graph.itemcget(i,"text")=="点 A" for i in ids)==2
            assert sum(graph.type(i)=="line" and bool(graph.itemcget(i,"dash")) for i in ids)==2
            assert sum(graph.itemcget(i,"fill")=="#128554" and len(graph.coords(i))>=100 for i in ids)==2
        def recalc():
            assert buttons["写入 CATIA"].instate(["disabled"])
            flag=tk.BooleanVar()
            root.after(520,lambda:flag.set(True))
            root.wait_variable(flag)
            verify_graph()
        try:
            buttons["计算预览"].invoke()
            verify_graph()
            for j in (1,2):
                style.current(j)
                style.event_generate("<<ComboboxSelected>>")
                recalc()
            target.delete(0,tk.END)
            target.insert(0,"0.5")
            recalc()
            assert buttons["写入 CATIA"].instate(["!disabled"])
            target.delete(0,tk.END)
            target.insert(0,"0.05")
            recalc()
            assert buttons["写入 CATIA"].instate(["disabled"])
            assert [r["style"] for r in results]==["balanced","fair","tight","tight","tight"]
            assert [r["target"] for r in results]==[1.,1.,1.,.5,.05]
        finally:
            root.destroy()
    with patch.object(tk.Tk,"mainloop",test), patch.object(tk.Tk,"deiconify",lambda _:None), \
            patch.object(tk.Tk,"focus_force",lambda _:None), patch.object(engine,"solve",calculate):
        engine.panel(job)
    return dict(previews=results,g4_seed_max=float(ref["g4_jump"].max()),scale=3,spacing_profiles=len(w))


if __name__=="__main__":
    source=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("机验数据.json")
    data=json.loads(source.read_text(encoding="utf8"))
    print(json.dumps(verify(data["M6_FB"])))

