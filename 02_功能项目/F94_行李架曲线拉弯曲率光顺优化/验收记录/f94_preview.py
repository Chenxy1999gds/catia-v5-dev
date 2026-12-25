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


def terrace_regression():
    # Near-zero recovery, a true double reversal, and a legitimate smooth single peak.
    u=np.linspace(-1.,1.,401)[:,None]
    dk=np.hstack([u**2+1e-7,u**2-.04])*1e-7
    dd=np.repeat(2*u,2,axis=1)*1e-9
    shape=engine.comb_shape(dk,dd)
    assert list(shape["ext"])==[0,2] and list(shape["comb_inf"])==[1,1]
    opt=dict(radius=np.array([250.,250.]),rate=np.inf,extrema=1,sign=np.ones(2))
    assert not engine.valid(np.full_like(dk,.0005),dk,opt)[1]
    assert shape["slope_collapse"][0] and shape["e_terrace"][0]==1
    assert engine.comb_shape(dk,dd*1e-8)["slope_collapse"][0]
    assert not engine.comb_shape(u*1e-7,np.full_like(u,1e-9))["slope_collapse"].any()
    assert not engine.comb_shape(np.ones_like(u)*1e-7,u*1e-16)["comb_inf"].any()

    # With matched shape but amplitudes 50:1, both planes must contribute equally.
    speed=np.zeros((len(u),3))
    speed[:,0]=200
    scale=np.array([1e-5,5e-4])
    def compute(d,dd):
        return engine.measures(speed,d*scale/200,dd*scale/200**2,np.zeros(2),scale)
    bad=compute(u**2+.001,4*u)
    good=compute(-1.1+u*.1,np.full_like(u,.2))
    for key in ("rel_dk","rel_dk_peak","rel_d2k","rel_d2k_peak","rel_g4","e_terrace_mag"):
        np.testing.assert_allclose(bad[key][0],bad[key][1],rtol=1e-12)
    assert min(bad["e_terrace_mag"])>0
    for style in ("balanced","fair"):
        opt=dict(style=style,target=1.)
        score=lambda d,m: float(engine.objective(d,d/2,m,opt))
        assert score(.95,good)<score(.01,bad)<score(1.01,good)
    return dict(scale_ratio=50,near_zero=True,double_turn=True,smooth_peak=True,noise=True,
                priority=True,fallback=True)


def verify(row,profile="default"):
    job=SimpleNamespace(profile=profile,q=np.array(row["samples"]),tail=np.array(row["retained"]))
    jet,fit=engine.fit_jet(job.tail)
    # Verify closed fourth-order seed and scale invariance separately from the optimizer.
    ret=np.array(fit["d2k_ret_A"])
    w=engine.distributions(6)
    assert engine.weights_ok(w).all() and np.allclose(w.sum(1),1)
    p=engine.control_net(w[:10],job.q,jet)
    p[:,2,1:]=engine.boundary_g4(p,jet,np.array(fit["fourth"]))
    p[:,1]=(p[:,0]+p[:,2])/2
    scale=np.maximum(np.abs(engine.original_comb(job.q)[0]).max(0),1e-6)
    ref=engine.fairness(p,401,ret,scale)
    assert ref["g4_jump"].max()<1e-13
    scaled=engine.fairness(3*p,401,ret/27,scale/3)
    for key in ("e_dk","e_dk_peak","e_d2k","e_d2k_peak","e_g4","e_terrace","rel_g4","rel_dk","rel_d2k","rel_dd_spread"):
        np.testing.assert_allclose(ref[key],scaled[key],rtol=1e-7,atol=1e-8)

    def widgets(parent):
        for child in parent.winfo_children():
            yield child
            yield from widgets(child)

    results=[]
    solve=engine.solve
    def calculate(*args,**kwargs):
        r=solve(*args,**kwargs)
        assert r["profile"]==profile
        if profile=="min-deviation":
            assert "zero_terrace" not in r and r["kernel"]=="v0.3"
            if r["target"]==1 and r["style"] in ("balanced","fair"):
                baseline=json.loads(Path(__file__).with_name("M6_v03.json").read_text(encoding="utf8"))
                assert r["poles"]==baseline["M6_F"+r["style"][0].upper()]["poles"]
        results.append(dict(style=r["style"],target=r["target"],max_mm=r["deviation"]["max_mm"],
                            zero_terrace=r.get("zero_terrace"),exceeds=r["exceeds_target_dev"]))
        return r

    def test(root):
        root.update()
        assert root.title()==engine.TITLES[profile]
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
            if profile=="min-deviation":
                assert all("斜率塌陷" not in str(w.cget("text")) for w in children if isinstance(w,tk.Label))
                return
            # A tighter source budget may require some extra turning. Expose the warning and keep
            # the feasible preview, without weakening the hard limits.
            target.delete(0,tk.END)
            target.insert(0,"0.5")
            style.current(0)
            style.event_generate("<<ComboboxSelected>>")
            recalc()
            assert not results[-1]["exceeds"] and not results[-1]["zero_terrace"]
            assert buttons["写入 CATIA"].instate(["!disabled"])
            assert any("斜率塌陷" in str(w.cget("text")) for w in children if isinstance(w,tk.Label))
        finally:
            root.destroy()
    with patch.object(tk.Tk,"mainloop",test), patch.object(tk.Tk,"deiconify",lambda _:None), \
            patch.object(tk.Tk,"focus_force",lambda _:None), patch.object(engine,"solve",calculate):
        engine.panel(job)
    return dict(terrace_tests=terrace_regression(),previews=results,g4_seed_max=float(ref["g4_jump"].max()),scale=3,spacing_profiles=len(w))


if __name__=="__main__":
    source=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("机验数据.json")
    data=json.loads(source.read_text(encoding="utf8"))
    report=verify(data["M6_FB"])
    report["min_deviation"]=verify(data["M6_FB"],"min-deviation")["previews"]
    print(json.dumps(report))

