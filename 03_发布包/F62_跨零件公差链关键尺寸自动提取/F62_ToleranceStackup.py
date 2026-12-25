"""CATIA B33 tolerance stack-up. All CATIA array calls live in the native bridge."""
VERSION = "v0.1"

import argparse
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import threading
import unicodedata

import numpy as np
from scipy.stats import norm
import openpyxl as xl
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
import pythoncom
import win32com.client as win

BRIDGE = "F62_CatiaBridge.CATScript"
FROZEN = bool(getattr(sys, "frozen", False))
SOURCE = Path(__file__).resolve().parent
BANNED = "pycatia tkinter _tkinter matplotlib vtk vtkmodules PyQt5 PyQt6 PySide2 PySide6 IPython pytest notebook pythonwin win32ui".split()
SHEETS = ["公差链总览_Summary", "组成环明细_Stackup", "装配配合与提取日志_Trace", "3D矢量与蒙特卡洛_3D_MC"]
TOL = {"f": (.05,.05,.1,.15,.2,.3,.5,None), "m": (.1,.1,.2,.3,.5,.8,1.2,2), "c": (.2,.3,.5,.8,1.2,2,3,4)}
BOUNDS = (3,6,30,120,400,1000,2000,4000)


class Fault(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def require(ok, msg, code=3):
    if not ok:
        raise Fault(code, msg)


def finite(x):
    x = float(x)
    require(math.isfinite(x), "数值必须有限")
    return x


def unit(v):
    if isinstance(v, str):
        v = dict(X=[1,0,0], Y=[0,1,0], Z=[0,0,1]).get(v.upper(), v.split(","))
    arr = np.array(v, float)
    require(arr.shape == (3,) and np.all(np.isfinite(arr)) and np.linalg.norm(arr)>1e-12, "方向须为非零三维向量")
    return arr / np.linalg.norm(arr)


def locate(folder):
    roots = [Path(folder)] if folder else ([Path(sys.executable).resolve().parents[2]] if FROZEN else [SOURCE])
    return next((p.resolve() for r in roots for p in (r,r/"源码") if (p/BRIDGE).is_file()), roots[0].resolve())


def check(folder):
    path = folder / BRIDGE
    return dict(frozen=FROZEN, version=VERSION, bridge_exists=path.is_file(), bridge_path=str(path),
                bridge_sha256=hashlib.sha256(path.read_bytes()).hexdigest().upper() if path.exists() else "",
                libraries={k:version(k) for k in ("numpy","scipy","openpyxl","pywin32")},
                capabilities=dict(pythoncom=True,win32com=True,normal=bool(norm.cdf(0)==.5),
                                  charts=BarChart is not None, vector_mc=True),
                forbidden_loaded=sorted(set(x.split(".")[0] for x in sys.modules) & set(BANNED)))


@contextmanager
def deadline(seconds=90):
    # STA calls can hang outside Python. Never terminate or restart CNEXT.
    def expired():
        print("E8 CATIA 调用超时，请检查当前会话。", file=sys.stderr, flush=True)
        os._exit(8)
    timer = threading.Timer(seconds, expired)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


class Bridge:
    def __init__(self, folder, name):
        self.folder = folder
        require((folder/BRIDGE).is_file(), "缺少 CATIA 桥接宏", 4)
        with deadline():
            try:
                self.app = win.GetActiveObject("CATIA.Application")
            except pythoncom.com_error as exc:
                raise Fault(4,"未连接 CATIA，请启动可见 CATIA 并检查用户及权限。") from exc
            try:
                doc = self.app.Documents.Item(name) if name else self.app.ActiveDocument
                self.doc = doc.Name
            except pythoncom.com_error as exc:
                raise Fault(4,"未找到活动文档或指定文档，请打开 CATPart / CATProduct。") from exc
        require(self.doc.lower().endswith((".catproduct",".catpart")), "文档类型无效",4)
        self.probe = self.call("Probe","")
        require(self.probe.split("|")[0]==VERSION, "桥接版本与引擎不一致",4)

    def call(self, method, *args):
        with deadline(180 if method=="BuildVisualizationPart" else 90):
            try:
                value = self.app.SystemService.ExecuteScript(str(self.folder),1,BRIDGE,method,args)
            except pythoncom.com_error as exc:
                raise Fault(6,f"{method} 调用失败，请检查引用、工作台及几何名称。{exc}") from exc
        require(isinstance(value,str) and not value.startswith("ERROR|"), f"{method} 失败 {value}",6)
        return value

    def rows(self, method, requests=None):
        with tempfile.TemporaryDirectory(prefix="F62_io_") as folder:
            output = Path(folder)/"snapshot.tsv"
            args = [self.doc]
            if requests is not None:
                spec = Path(folder)/"measure.tsv"
                write_spec(spec,requests)
                args.append(str(spec))
            self.call(method,*args,str(output))
            return [r.split("\t") for r in output.read_text(encoding="utf-8-sig").splitlines() if r]


def write_spec(path, rows):
    def clean(v):
        s = str(v)
        require(not any(k in s for k in "\t\r\n"), "字段中含制表符或换行")
        return s
    path.write_text("\n".join("\t".join(map(clean,row)) for row in rows), encoding="utf-8-sig")


def one(items, label):
    require(len(items)==1,f"{label} 匹配到 {len(items)} 项，请使用完整路径。")
    return items[0]


def find_node(nodes, key):
    if key in nodes:
        return key
    return one([p for p,v in nodes.items() if key in (v["name"],v["number"],p.lstrip("/"))], f"组件 {key}")


def ref_path(nodes, scope, txt):
    fields = [x for x in txt.split("!")[0].replace("\\","/").split("/") if x]
    if not fields:
        return None
    direct = "/" + "/".join(fields)
    if direct in nodes and direct.startswith(scope+"/"):
        return direct
    for tail in (fields,fields[1:]):
        candidate = scope + "/" + "/".join(tail)
        if candidate in nodes:
            return candidate
    # A leaf alone must be unique inside its subassembly.
    matches = [p for p in nodes if p.startswith(scope+"/") and p.endswith("/"+fields[-1])]
    return matches[0] if len(fields)<=2 and len(matches)==1 else None


def snapshot(rows):
    nodes, edges, candidates, log = {}, [], defaultdict(list), []
    for r in rows:
        if r[0]=="NODE":
            require(r[1] not in nodes, f"实例路径冲突 {r[1]}")
            nodes[r[1]]=dict(number=r[2],name=r[3],file=r[4],world=list(map(float,r[5].split())),visible=r[6])
        elif r[0]=="LOG":
            log.append(" | ".join(r[1:]))
        elif r[0] in ("PAR","FTA"):
            if r[0]=="PAR":
                _,file,name,short,kind,v,display,lo,hi,owner = r
                source="CATIA_Param"
                scale={"Length":1000,"Angle":180/math.pi,"RealParam":1}.get(kind)
            else:
                _,file,name,v,_,_,_,_,hi,lo,_,dtype=r
                short,kind,source,scale=name,("Angle" if dtype=="4" else "Length"),"FTA_3D",1
            if scale is None or not all([v,hi,lo]):
                log.append(f"未标定或缺少偏差，跳过 {name}")
                continue
            candidates[file].append(dict(name=name,short=short,kind=kind,source=source,L=finite(v),
                                         ES=finite(hi)*scale,EI=finite(lo)*scale,scale=scale))
    for r in rows:
        if r[0]!="CST":
            continue
        _,scope,name,kind,status,active,left,right,dim,v,lo,hi=r
        a,b = (ref_path(nodes,scope,s) for s in (left,right))
        edge=dict(scope=scope,name=name,type=int(kind),status=status,active=active=="True",a=a,b=b,refs=[left,right])
        if not edge["active"]:
            log.append(f"忽略未启用约束 {scope}/{name} ({active})")
        elif kind!="0" and (not a or not b):
            log.append(f"约束端点不唯一或缺失 {scope}/{name}")
        if status!="0":
            log.append(f"{name} 状态 {status}")
        if v and lo and hi and kind in ("1","6","7"):
            scale = 180/math.pi if dim=="Angle" else 1000
            edge["dimension"]=dict(name=name,short=name,kind=dim,source="Asm_Constraint",L=finite(v),
                                   ES=finite(hi)*scale,EI=finite(lo)*scale,scale=scale)
        edges.append(edge)
    require(nodes,"未取得文档结构",4)
    return nodes, edges, candidates, log


def route(edges,start,end):
    graph=defaultdict(list)
    for e in edges:
        if e["active"] and e["a"] and e["b"]:
            graph[e["a"]].append((e["b"],e))
            graph[e["b"]].append((e["a"],e))
    queue=deque([(start,[start],[])])
    seen={start}
    while queue:
        key,path,via=queue.popleft()
        if key==end:
            return path,via
        for target,e in graph[key]:
            if target not in seen:
                seen.add(target)
                queue.append((target,path+[target],via+[e]))
    raise Fault(5,f"活跃配合图中没有可达路径 {start} → {end}")


def general(length, policy):
    if policy=="none" or not .5<=length<=4000:
        return None
    return TOL[policy[-1]][next(i for i,k in enumerate(BOUNDS) if length<=k)]


def capability(mu,sigma,lsl,usl):
    out=dict(cp=None,cpk=None,z_low=None,z_up=None,yield_pct=None,ppm=None)
    if lsl is None and usl is None:
        return out
    if sigma==0:
        p=float((lsl is not None and mu<lsl) or (usl is not None and mu>usl))
    else:
        if lsl is not None:
            out["z_low"]=(mu-lsl)/sigma
        if usl is not None:
            out["z_up"]=(usl-mu)/sigma
        z=[v for v in (out["z_low"],out["z_up"]) if v is not None]
        out["cpk"]=min(z)/3
        if len(z)==2:
            out["cp"]=(usl-lsl)/(6*sigma)
        p=sum(float(norm.sf(v)) for v in z)
    out.update(yield_pct=(1-p)*100,ppm=p*1e6)
    return out


def analyze(links,n,spa,opt):
    L,ES,EI,C,U=[np.array([r[k] for r in links],float) for k in ("L","ES","EI","cpk","u")]
    M=L+(ES+EI)/2
    T=(ES-EI)/2
    alpha=U@n
    if opt.mode=="1d":
        require(np.allclose(abs(alpha),1,atol=1e-8,rtol=0),"1D 方向不共线，请改用 3D 模式。")
        alpha=np.sign(alpha)
    def stats(a):
        nominal,mu,wc,rss=map(float,(a@L,a@M,abs(a)@T,np.linalg.norm(a*T/C)))
        return dict(nominal=nominal,mean=mu,wc=wc,wc_min=mu-wc,wc_max=mu+wc,wc_es=mu+wc-nominal,
                    wc_ei=mu-wc-nominal,rss=rss,rss_min=mu-rss,rss_max=mu+rss,sigma=rss/3,
                    mrss=1.5*rss,mrss_min=mu-1.5*rss,mrss_max=mu+1.5*rss)
    out=stats(alpha)
    out.update(capability(out["mean"],out["sigma"],opt.lsl,opt.usl))
    error=abs(out["nominal"]-spa)
    out.update(spa=spa,closure_error_mm=error,closure="PASS" if error<=.01 else "WARN",lsl=opt.lsl,usl=opt.usl)
    for method in ("wc","rss","mrss"):
        ok=(opt.lsl is None or out[method+"_min"]>=opt.lsl) and (opt.usl is None or out[method+"_max"]<=opt.usl)
        out[method+"_status"]="N/A" if opt.lsl is None and opt.usl is None else ("PASS" if ok else "FAIL")
    for i,r in enumerate(links):
        r.update(alpha=float(alpha[i]),M=float(M[i]),T=float(T[i]),
                 wc_share=float(abs(alpha[i])*T[i]/out["wc"]) if out["wc"] else 0,
                 rss_share=float((alpha[i]*T[i]/C[i]/out["rss"])**2) if out["rss"] else 0)
    if opt.mode=="3d":
        out["axes"]={name:stats(a) for name,a in zip("XYZ",U.T)}
        rng=np.random.default_rng(opt.mc_seed)
        # Bound the temporary matrix for long chains.
        vectors=np.empty((opt.mc_samples,3))
        batch=max(1,2000000//len(L))
        for i in range(0,len(vectors),batch):
            buf=vectors[i:i+batch]
            buf[:]=rng.normal(M,T/(3*C),(len(buf),len(L)))@U
        projected=vectors@n
        mc={"seed":opt.mc_seed,"samples":len(projected)}
        for name,data in (("projected",projected),("euclidean",np.linalg.norm(vectors,axis=1)),
                          ("radial",np.linalg.norm(vectors-np.outer(projected,n),axis=1))):
            freq,bins=np.histogram(data,bins=20)
            bad=np.zeros(len(data),bool)
            if opt.lsl is not None:
                bad|=data<opt.lsl
            if opt.usl is not None:
                bad|=data>opt.usl
            mc[name]=dict(mean=float(data.mean()),std=float(data.std(ddof=1)),min=float(data.min()),max=float(data.max()),
                          quantiles=np.quantile(data,[.00135,.99865]).tolist(),bins=bins.tolist(),counts=freq.tolist(),
                          ppm=None if opt.lsl is None and opt.usl is None else float(bad.mean()*1e6))
        out["mc"]=mc
    return out

def endpoints(pair,nodes):
    require(isinstance(pair,list) and len(pair)==2,"请提供两个测量端点，每端包含实例和特征名。")
    return [v for x in pair for v in (find_node(nodes,x[0]),x[1])]


def orient(r,path,nodes,n):
    axis=unit(r["axis"]) if "axis" in r else n
    if "axis" in r and not r.get("world"):
        axis=unit(np.reshape(nodes[path]["world"][:9],(3,3)).T@axis)
    sign=finite(r.get("sign",1))
    require(abs(sign)==1,"sign 只能为 1 或 -1")
    return sign*axis


def selected_links(sel,nodes,candidates):
    links=[]
    for _,path,kind,name,ref in sel:
        path=find_node(nodes,path)
        pool=candidates[nodes[path]["file"]]
        if kind=="Product":
            matches=[x for x in pool if x["kind"]=="Length" and (x["ES"] or x["EI"])]
        else:
            matches=[x for x in pool if name in (x["name"],x["short"]) or name in x["name"].split("\\")[:-1]]
        if not matches and ref:
            matches=[x for x in pool if x["name"]==ref]
        hit=one(matches,"预选 "+name)
        links.append({"part":path,"name":hit["name"]})
    return links


def auto_geometry(path,via,gap):
    # Walk from the first gap support to the last. The mating faces bound
    # each piece. A gauge between distinct mates is itself a signed link.
    links=[]
    here=gap[1]
    for i,p in enumerate(path):
        if i==len(via):
            there=gap[3]
        else:
            e=via[i]
            a,b=e["refs"] if e["a"]==p else e["refs"][::-1]
            there,other=[s.split("!")[-1].strip("/").split("/")[-1] for s in (a,b)]
        if here!=there:
            links.append({"part":p,"measure":[[p,here],[p,there]],"match_length":True})
        if i<len(via):
            if e["type"] in (6,7):
                raise Fault(3,"角度配合需要配置 radius_mm 和切向轴。")
            if "dimension" in e and e["dimension"]["L"]!=0:
                links.append({"part":p,"constraint":e["name"],"measure":[[p,there],[path[i+1],other]]})
            here=other
    return links


def extract(bridge,opt,cfg,rows,sel,model):
    nodes,edges,cand,log=model
    root=next(iter(nodes))
    single=rows[0][2]=="PartDocument"
    path,via=[],[]
    spec=cfg.get("links",[])
    start=opt.start_part or cfg.get("start")
    end=opt.end_part or cfg.get("end")
    if opt.auto_chain:
        require(not single,"单零件请使用组成环序列。")
        start=find_node(nodes,start or (sel[0][1] if sel else ""))
        end=find_node(nodes,end or (sel[-1][1] if sel else ""))
        require(start!=end,"起止实例不能相同")
        path,via=route(edges,start,end)
        log.append("自动路径 "+" → ".join(path))
        log.append("配合 "+" → ".join(e["name"] for e in via))
        for e in via:
            if "dimension" in e:
                h=e["dimension"]
                log.append(f"{h['name']} 公差换算 ×{h['scale']}，EI {h['EI']}，ES {h['ES']}")
        log.extend("路径外 "+p for p in nodes if p not in path and p!=root)
    if not spec and not path:
        require(sel,"选择集为空，请预选尺寸或提供 --chain-config / --auto-chain。",5)
        spec=selected_links(sel,nodes,cand)
    if not start:
        start=spec[0]["part"] if spec else root
    if not end:
        end=spec[-1]["part"] if spec else root
    gap=endpoints(cfg.get("gap",[[start,"Start" if single else "Gap"],[end,"Finish" if single else "Gap"]]),nodes)
    if path:
        require({gap[0],gap[2]}=={path[0],path[-1]},"封闭环端点与路径不符")
        if gap[0]!=path[0]:
            gap=gap[2:]+gap[:2]
        if not spec:
            spec=auto_geometry(path,via,gap)
    require(spec,"未发现可用组成环",5)
    requests=[["gap",*gap]]
    for i,r in enumerate(spec):
        r["part"]=find_node(nodes,r["part"])
        require(not path or r["part"] in path, "组成环偏离自动配合路径 "+r["part"])
        if "measure" in r:
            pair=endpoints(r["measure"],nodes)
            require(not path or (pair[0] in path and pair[2] in path),"测量端点偏离配合链")
            requests.append([str(i),*pair])
    for j,(p,feature) in enumerate(cfg.get("inspect",[])):
        requests.append(["info"+str(j),find_node(nodes,p),feature])
    measures=bridge.rows("MeasureGeometry",requests)
    dist={r[1]:(finite(r[2]),np.fromstring(r[3],sep=" "),np.fromstring(r[4],sep=" ")) for r in measures if r[0]=="DIST"}
    spa,pt1,pt2=dist["gap"]
    if opt.direction=="auto" and spa<=1e-10:
        raise Fault(3,"零间隙无法推断方向，请用 --direction 指定分析轴。")
    n=unit(pt2-pt1 if opt.direction=="auto" else opt.direction)
    links=[]
    for i,r in enumerate(spec):
        p=r["part"]
        node=nodes[p]
        name=r.get("name","")
        m=dist.get(str(i))
        candidates=cand[node["file"]]
        hit=None
        for source in ("CATIA_Param","FTA_3D"):
            pool=[x for x in candidates if x["source"]==source]
            if name:
                pool=[x for x in pool if name in (x["name"],x["short"])]
            elif r.get("match_length") and m:
                pool=[x for x in pool if x["kind"]=="Length" and abs(x["L"]-m[0])<1e-5]
                marked=[x for x in pool if x["ES"] or x["EI"]]
                pool=marked or pool
            else:
                continue
            if pool:
                hit=one(pool,"尺寸 "+(name or p))
                break
        constraint=r.get("constraint",name)
        if not hit and constraint:
            matches=[e["dimension"] for e in (via if path else edges) if e["active"] and "dimension" in e
                     and p in (e["a"],e["b"]) and constraint in (e["name"],e["scope"]+"/"+e["name"])]
            if matches:
                hit=one(matches,"约束 "+constraint)
        if not hit and m:
            hit=dict(name=" → ".join(q[1] for q in r["measure"]),source="SPA_Measure",kind="Length",L=m[0],ES=0,EI=0)
        require(hit,f"没有可用尺寸 {p} {name} {constraint}，请核对参数或提供 measure。")
        h=hit.copy()
        if h["kind"]!="Length":
            # Convert a small angular change to arc travel only with explicit radius.
            if h["kind"]=="Angle":
                radius=finite(r.get("radius_mm",0))
                require(radius>0,"角度组成环须指定正的 radius_mm 才能换算弧长")
                scale=math.radians(1)*radius
            else:
                scale=finite(r.get("mm_per_unit",0))
                require(scale>0,"无量纲实数须明确指定 mm_per_unit")
            for key in ("L","ES","EI"):
                h[key]*=scale
            log.append(f"{h['name']} 换算系数 {scale} mm/{h['kind']}")
        require(h["ES"]>=h["EI"],"上下偏差顺序无效 "+h["name"])
        note=""
        if h["ES"]==h["EI"]==0:
            tol=general(abs(h["L"]),opt.general_tol) if h["kind"]=="Length" else None
            if tol is not None:
                h.update(ES=tol,EI=-tol)
                note="ISO2768-"+opt.general_tol[-1]+" (回退默认)"
            else:
                note="Untoleranced (告警)"
            log.append(p+" "+h["name"]+" "+note)
        if m and "axis" not in r and m[0]>1e-9:
            u=unit(m[2]-m[1])*finite(r.get("sign",1))
            require(abs(np.linalg.norm(u)-1)<1e-9,"sign 只能为 1 或 -1")
        else:
            u=orient(r,p,nodes,n)
        ci=finite(r.get("cpk",opt.cpk))
        require(ci>0,"过程能力必须大于零")
        h.update(id=str(r.get("id",f"L{i+1}")),part=p,number=node["number"],u=u.tolist(),cpk=ci,note=note,
                 mates=" / ".join(e["name"] for e in via if p in (e["a"],e["b"])))
        links.append(h)
    require(len(set(h["id"] for h in links))==len(links),"组成环 ID 重复")
    if opt.direction=="auto" and sum(h["L"]*np.dot(n,h["u"]) for h in links)<0:
        n=-n
    summary=analyze(links,n,spa,opt)
    return dict(version=VERSION,doc=bridge.doc,probe=bridge.probe,mode=opt.mode,direction=n.tolist(),
                path=path,links=links,summary=summary,nodes=nodes,edges=edges,log=log,
                trace=rows+measures,closest=[pt1.tolist(),pt2.tolist()])


def visualize(bridge,result,target):
    s=result["summary"]
    rows=[]
    def segment(name,a,b,color,width=6):
        if np.linalg.norm(b-a)>1e-8:
            rows.append(["LINE",name,*a,*b,*color,width])
    n=unit(result["direction"])
    start,end=np.array(result["closest"])
    if np.dot(end-start,n)<0:
        start,end=end,start
    pos=start.copy()
    if result["mode"]=="3d":
        # Start at the first component's world datum. Show the transverse
        # residual separately from the measured, projected closure.
        pos=np.array(result["nodes"][result["links"][0]["part"]]["world"][9:],float)
        pos+=n*np.dot(start-pos,n)
    span=sum(abs(h["L"]) for h in result["links"])
    transverse=unit(np.cross(n,[0,1,0] if abs(n[1])<.9 else [1,0,0]))
    inc,dec=(0,112,192),(237,125,49)
    guide=(155,176,191)
    for i,h in enumerate(result["links"]):
        step=np.array(h["u"])*h["L"]
        offset=transverse*span*.045*(i+1) if result["mode"]=="1d" else np.zeros(3)
        color=inc if h["alpha"]>=0 else dec
        name=("Plus_" if h["alpha"]>=0 else "Minus_")+h["id"]
        segment(name,pos+offset,pos+step+offset,color,7)
        if offset.any():
            segment("Witness_A_"+h["id"],pos,pos+offset,guide,1)
            segment("Witness_B_"+h["id"],pos+step,pos+step+offset,guide,1)
        pos+=step
    if result["mode"]=="3d":
        base=pos-sum(np.array(h["u"])*h["L"] for h in result["links"])
        segment("Transverse_start",start,base,guide,2)
        segment("Transverse_end",pos,end,guide,2)
    good=s["closure"]=="PASS" and s["wc_status"]!="FAIL"
    segment("SPA_Gap",start,end,(0,176,80) if good else (192,0,0),8)
    for label,k in zip(["Nominal_Gap_mm","Mean_Gap_mm","SPA_Measured_Gap_mm","Closure_Error_mm","WC_Min_mm",
                        "WC_Max_mm","RSS_Min_mm","RSS_Max_mm","Cpk"],
                       ["nominal","mean","spa","closure_error_mm","wc_min","wc_max","rss_min","rss_max","cpk"]):
        rows.append(["REAL",label,s[k]] if s[k] is not None else ["TEXT",label,"N/A"])
    rows.extend([["TEXT","Analysis_Mode",result["mode"]],["TEXT","Script_Version",VERSION]])
    with tempfile.TemporaryDirectory(prefix="F62_draw_") as tmp:
        spec=Path(tmp)/"path.tsv"
        write_spec(spec,rows)
        return bridge.call("BuildVisualizationPart",str(spec),str(target))

NAVY="153B56"
JADE="007E83"
AMBER="FFE9B6"
MINT="D7F2E6"
NUMBER="0.000"
PERCENT="0.00%"


def fill(rgb):
    return PatternFill("solid",fgColor=rgb)


def style(ws,widths=(),heads=(1,),freeze="A2"):
    ws.sheet_view.showGridLines=False
    ws.freeze_panes=freeze
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation="landscape"
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=0
    ws.sheet_view.zoomScale=90
    for j,col in enumerate(ws.columns,1):
        width=max([12]+[sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(x.value))+3
                        for x in col if x.value is not None and x.data_type=="s"])
        ws.column_dimensions[get_column_letter(j)].width=widths[j-1] if j<=len(widths) else min(width,58)
    for i,row in enumerate(ws.rows,1):
        head=i in heads
        height=30 if head else 20
        for c in row:
            if c.value is None and not head:
                continue
            c.font=Font(name="Microsoft YaHei",size=10,bold=head,color="FFFFFF" if head else "20394B")
            c.alignment=Alignment(horizontal="center" if head else ("right" if c.data_type in ("n","f") else "left"),
                                  vertical="center",wrap_text=True)
            c.border=Border(bottom=Side(style="thin",color="DBE7EE"))
            if head or i%2==0:
                c.fill=fill(NAVY if head else "F1F7FA")
            if c.data_type=="s":
                size=sum(2 if unicodedata.east_asian_width(x) in "WF" else 1 for x in c.value)
                height=max(height,min(240,17*math.ceil(size/max(1,ws.column_dimensions[c.column_letter].width-3))))
            if c.data_type in ("n","f") and c.number_format=="General":
                c.number_format=NUMBER
        ws.row_dimensions[i].height=height


def report(result,template,path):
    wb=xl.load_workbook(template) if template else xl.Workbook()
    if not template:
        wb.remove(wb.active)
    for name in SHEETS:
        if name in wb.sheetnames:
            wb.remove(wb[name])
    summary,detail,trace=[wb.create_sheet(x) for x in SHEETS[:3]]
    wb.calculation.fullCalcOnLoad=True
    wb.calculation.calcMode="auto"
    links=result["links"]
    s=result["summary"]
    last=len(links)+1
    total=last+1
    detail.append(["序号","组成环 ID","零件实例路径","零件号","特征或参数名","数据来源","环性质","世界方向向量",
                   "灵敏度 α","名义 L (mm)","ES (mm)","EI (mm)","中值 M","半公差 T","过程 Cpk_i",
                   "α·L","α·M","|α|·T","(α·T/Cpk)²","WC 占比","RSS 占比","备注与配合关系"])
    for i,h in enumerate(links,2):
        detail.append([i-1,h["id"],h["part"],h["number"],h["name"],h["source"]+(" / "+h["note"] if h["note"] else ""),
                       f'=IF(I{i}>0,"增环",IF(I{i}<0,"减环","正交"))',", ".join(f"{x:.6g}" for x in h["u"]),
                       h["alpha"],h["L"],h["ES"],h["EI"],f"=J{i}+(K{i}+L{i})/2",f"=(K{i}-L{i})/2",h["cpk"],
                       f"=I{i}*J{i}",f"=I{i}*M{i}",f"=ABS(I{i})*N{i}",f"=(I{i}*N{i}/O{i})^2",
                       f"=IF(R${total}=0,0,R{i}/R${total})",f"=IF(S${total}=0,0,S{i}/S${total})",h["mates"]])
        for j in (2,3,4,5,6,8,22):
            detail.cell(i,j).data_type="s"
    detail.cell(total,2,"合计")
    for col in "PQRSTU":
        detail[f"{col}{total}"]=f"=SUM({col}2:{col}{last})"
    style(detail,[8,15,42,23,34,32,11,30,15,16,14,14,14,14,15,14,14,14,18,15,15,35],freeze="C2")
    detail.auto_filter.ref=f"A1:V{last}"
    for i in range(2,total+1):
        for col in "TU":
            detail[f"{col}{i}"].number_format=PERCENT
        detail[f"S{i}"].number_format="0.00000000"
        detail[f"I{i}"].number_format="0.000000"
        detail[f"A{i}"].number_format="0"
        if i==total or links[i-2]["note"]:
            for c in detail[i]:
                c.fill=fill("CDE9EB" if i==total else AMBER)
    valid=DataValidation(type="decimal",operator="greaterThan",formula1="0",allow_blank=False,showErrorMessage=True)
    detail.add_data_validation(valid)
    valid.add(f"O2:O{last}")
    ref="'"+detail.title+"'!"
    def verdict(lo,hi):
        return f'=IF(COUNT(B5:B6)=0,"N/A",IF(AND(OR(B5="",B{lo}>=B5),OR(B6="",B{hi}<=B6)),"PASS","FAIL"))'
    values=[
        ("F62  公差链分析",result["version"],"说明"),
        ("CATIA 文档",result["doc"],"只读提取"),
        ("模式",result["mode"].upper(),"方向为世界坐标"),
        ("分析方向",", ".join(f"{x:.6f}" for x in result["direction"]),"单位向量"),
        ("规格下限 LSL",s["lsl"],"mm，可留空"),("规格上限 USL",s["usl"],"mm，可留空"),
        ("SPA 实测间隙",s["spa"],"mm，最近点距离"),
        ("名义间隙 L₀",f"=SUMPRODUCT({ref}I2:I{last},{ref}J2:J{last})","mm"),
        ("中值 μ",f"={ref}Q{total}","mm"),
        ("闭环误差","=ABS(B8-B7)","mm"),
        ("闭环校验",'=IF(B10<=0.01,"PASS","WARN")',"阈值 0.010 mm"),
        ("WC 半宽",f"={ref}R{total}","mm"),("WC 下界","=B9-B12","mm"),("WC 上界","=B9+B12","mm"),
        ("WC 判定",verdict(13,14),"规格内合格"),("WC 上偏差","=B14-B8","mm"),("WC 下偏差","=B13-B8","mm"),
        ("RSS 半宽",f"=SQRT({ref}S{total})","mm"),("RSS 下界","=B9-B18","mm"),("RSS 上界","=B9+B18","mm"),
        ("RSS 判定",verdict(19,20),"独立正态假设"),("总标准差 σ","=B18/3","mm"),
        ("Modified RSS 半宽","=1.5*B18","修正系数 1.5"),("修正下界","=B9-B23","mm"),("修正上界","=B9+B23","mm"),
        ("修正 RSS 判定",verdict(24,25),"规格内合格"),
        ("Cp",'=IF(OR(B22=0,COUNT(B5:B6)<2),"N/A",(B6-B5)/(6*B22))',"需双边限"),
        ("Z 下限",'=IF(OR(B22=0,B5=""),"N/A",(B9-B5)/B22)',"σ"),
        ("Z 上限",'=IF(OR(B22=0,B6=""),"N/A",(B6-B9)/B22)',"σ"),
        ("Cpk",'=IF(COUNT(B28:B29)=0,"N/A",MIN(B28:B29)/3)',"可单边"),
        ("下侧不良率",'=IF(B5="",0,IF(B22=0,--(B9<B5),_xlfn.NORM.DIST(-B28,0,1,TRUE)))',"正态下尾"),
        ("上侧不良率",'=IF(B6="",0,IF(B22=0,--(B9>B6),_xlfn.NORM.DIST(-B29,0,1,TRUE)))',"正态上尾"),
        ("理论良率",'=IF(COUNT(B5:B6)=0,"N/A",1-SUM(B31:B32))',"双尾合计扣除"),
        ("预计不良 PPM",'=IF(COUNT(B5:B6)=0,"N/A",SUM(B31:B32)*1000000)',"每百万件"),
    ]
    for row in values:
        summary.append(row)
    for col,title in zip("EFG",("组成环","RSS 方差占比","排序键")):
        summary[col+"19"]=title
    for j in range(len(links)):
        i=j+2
        k=j+20
        # RANK + expanding COUNTIF resolves ties without altering the variance.
        summary[f"G{k}"]=f"=RANK({ref}U{i},{ref}U2:U{last},0)+COUNTIF({ref}U2:U{i},{ref}U{i})-1"
        summary[f"E{k}"]=f"=INDEX({ref}B2:B{last},MATCH({j+1},G20:G{last+18},0))"
        summary[f"F{k}"]=f"=LARGE({ref}U2:U{last},{j+1})"
        summary[f"F{k}"].number_format=PERCENT
        summary[f"G{k}"].number_format="0"
    style(summary,[24,40,21,3,22,22,15],freeze="A2")
    for x in ["B5","B6"]:
        summary[x].fill=fill("DCEBFF")
    for cell in summary["E19:G19"][0]:
        cell.fill=fill(JADE)
        cell.font=Font(name="Microsoft YaHei",size=10,color="FFFFFF",bold=True)
    for row in [11,15,21,26]:
        for key,color in [("PASS",MINT),("WARN",AMBER),("FAIL","FBD0CB")]:
            summary.conditional_formatting.add(f"B{row}",CellIsRule(operator="equal",formula=[f'"{key}"'],fill=fill(color)))
    for row in [27,28,29,30,34]:
        summary[f"B{row}"].number_format="0.000000"
    for row in [31,32,33]:
        summary[f"B{row}"].number_format="0.00000000%"
    chart=BarChart()
    chart.type="col"
    chart.title="组成环方差贡献度（降序）"
    chart.title.overlay=False
    chart.x_axis.delete=False
    chart.y_axis.delete=False
    chart.x_axis.tickLblPos="low"
    chart.y_axis.tickLblPos="low"
    chart.y_axis.numFmt="0%"
    chart.y_axis.majorGridlines=None
    chart.y_axis.scaling.min=0
    chart.legend=None
    chart.height,chart.width=10.4,14.8
    chart.add_data(Reference(summary,min_col=6,min_row=19,max_row=18+last),titles_from_data=True)
    chart.set_categories(Reference(summary,min_col=5,min_row=20,max_row=18+last))
    chart.series[0].graphicalProperties.solidFill=JADE
    summary.add_chart(chart,"E2")
    heads=[]
    titles={"DOC":"文档|文件名|类型|路径|版本与平台","NODE":"实例|完整路径|零件号|实例名|引用文件|世界矩阵（列向量 X Y Z 平移）|可见",
            "CST":"约束|装配|名称|类型|状态|启用|第一引用|第二引用|量纲|原值|EI 原值|ES 原值",
            "LOG":"接口记录|文件|对象|说明|原因","PAR":"尺寸|文件|完整名称|简名|量纲|原值|显示值|EI 原值|ES 原值|特征路径|转换系数|EI 换算|ES 换算",
            "FTA":"FTA|文件|名称|名义|类型|公差名|ES 文本|EI 文本|ES 数值|EI 数值|显示|尺寸类型",
            "GEO":"SPA|请求|实例路径|特征|坐标系|几何类型|原点|方向或法向","DIST":"距离|请求|间隙 mm|最近点 A|最近点 B"}
    def audit(items):
        trace.append(items)
        for c in trace[trace.max_row]:
            if isinstance(c.value,str):
                c.data_type="s"
    for code,title in titles.items():
        group=[r for r in result["trace"] if r[0]==code]
        if not group:
            continue
        heads.append(trace.max_row+1 if heads else 1)
        audit(title.split("|"))
        for r in group:
            if code=="PAR" and r[7] and r[8]:
                scale={"Length":1000,"Angle":180/math.pi,"RealParam":1}.get(r[4])
                if scale:
                    r=r+[scale,float(r[7])*scale,float(r[8])*scale]
            audit(r)
    heads.append(trace.max_row+1)
    audit(["路径与告警","记录"])
    for msg in result["log"]:
        audit(["日志",msg])
    style(trace,[17,58,42,36,44,48,42,42,20,36,18,18,18],heads,"B2")
    if "mc" in s:
        mc=s["mc"]
        ws=wb.create_sheet(SHEETS[3])
        ws.append(["世界分量 (mm)","名义","中值","WC 下界","WC 上界","RSS 下界","RSS 上界","标准差"])
        for key,r in s["axes"].items():
            ws.append([key]+[r[k] for k in ("nominal","mean","wc_min","wc_max","rss_min","rss_max","sigma")])
        ws.append(["样本数",mc["samples"],"随机种子",mc["seed"],"各分量沿用相同规格限，仅投影用于主判定"])
        ws.append(["抽样统计 (mm)","均值","标准差","P0.135%","P99.865%","最小","最大","不良 PPM"])
        labels={"projected":"分析方向投影","euclidean":"欧氏长度","radial":"垂直方向径向长度"}
        for key,label in labels.items():
            r=mc[key]
            ws.append([label,r["mean"],r["std"],*r["quantiles"],r["min"],r["max"],r["ppm"]])
        ws.append(["区间"]+[label+suffix for label in labels.values() for suffix in ("下界","上界","频数")])
        for i in range(20):
            ws.append([i+1]+[x for k in labels for x in (*mc[k]["bins"][i:i+2],mc[k]["counts"][i])])
        style(ws,[22,18,18,18,20,20,18,21,21,21],(1,6,10),"B2")
        for c in ("B5","D5"):
            ws[c].number_format="#,##0"
        for i in range(11,31):
            for col in "ADGJ":
                ws[f"{col}{i}"].number_format="#,##0"
        for row in ws:
            for cell in row:
                if cell.number_format==NUMBER:
                    cell.number_format="0.000000"
    for sheet in (summary,detail):
        sheet.sheet_properties.tabColor=JADE if sheet==summary else NAVY
    wb.save(path)
    wb.close()

class Cancel(Exception):
    pass


def ask(prompt,choices=None):
    try:
        answer=input(prompt+" ").strip()
    except (EOFError,KeyboardInterrupt):
        raise Cancel()
    if not answer or (choices and answer.lower() not in choices):
        raise Cancel()
    return answer.lower() if choices else answer


def interactive(opt,model,sel):
    nodes,edges,cand,log=model
    print("回车、EOF 或未知选项取消。使用 - 保留建议值。")
    for p,node in nodes.items():
        print(p,node["number"])
        for h in cand[node["file"]]:
            if h["ES"] or h["EI"] or h["name"].count("\\")==1:
                print(" ",h["name"],h["kind"],h["L"],h["ES"],h["EI"])
    for e in edges:
        print("启用" if e["active"] else "忽略",e["name"],e["a"],e["b"])
    print("预选",[(r[1],r[3]) for r in sel])
    choice=ask("组成环来源 a 自动配合链 / c 配置 / s 预选？",("a","c","s"))
    if choice=="a":
        opt.auto_chain=True
        opt.start_part=ask("起点实例路径")
        opt.end_part=ask("终点实例路径")
        path=ask("配置路径（默认 - 按配合面自动提取，端面名 Gap）")
        opt.chain_config=None if path=="-" else Path(path.strip('"'))
    if choice=="s":
        require(sel,"选择集为空，请先在结构树选择尺寸。",5)
        opt.selected=selected_links(sel,nodes,cand)
        for link in opt.selected:
            sign=ask(link["name"]+" 增环 + / 减环 - ？",("+","-"))
            link["sign"]=1 if sign=="+" else -1
        opt.gap=[[opt.selected[0]["part"],ask("起点特征名称")],[opt.selected[-1]["part"],ask("终点特征名称")]]
    if choice=="c":
        opt.chain_config=Path(ask("组成环 JSON 路径").strip('"'))
    opt.mode=ask("模式 1d / 3d？",("1d","3d"))
    d=ask("方向 auto / X / Y / Z / dx,dy,dz？")
    opt.direction=d.lower() if d.lower()=="auto" else d
    for field in ("lsl","usl"):
        v=ask(field.upper()+" (mm)，- 无限制")
        setattr(opt,field,None if v=="-" else finite(v))
    policy=ask("一般公差 - 默认 iso2768-m / f / m / c / none？",("-","f","m","c","none"))
    opt.general_tol={"-":"iso2768-m","none":"none"}.get(policy,"iso2768-"+policy)
    viz=ask("生成独立可视化件？[y/n]",("y","n"))=="y"
    return viz


def options():
    p=argparse.ArgumentParser(description="F62 跨零件公差链关键尺寸自动提取 "+VERSION)
    for flag in ("self-check","from-catia","auto-chain","yes"):
        p.add_argument("--"+flag,action="store_true")
    for flag in ("doc","start-part","end-part"):
        p.add_argument("--"+flag)
    for flag in ("chain-config","template","output","json-out","viz-part-out","bridge-dir"):
        p.add_argument("--"+flag,type=Path)
    p.add_argument("--mode",choices=["1d","3d"],default="1d")
    p.add_argument("--direction",default="auto")
    p.add_argument("--general-tol",choices=["iso2768-f","iso2768-m","iso2768-c","none"],default="iso2768-m")
    p.add_argument("--lsl",type=float)
    p.add_argument("--usl",type=float)
    p.add_argument("--cpk",type=float,default=1.)
    p.add_argument("--mc-samples",type=int,default=50000)
    p.add_argument("--mc-seed",type=int,default=2026062)
    return p.parse_args()


def config(opt):
    require(2<=opt.mc_samples<=10000000 and opt.mc_seed>=0, "抽样数应在 2 至 10000000 之间，种子不得为负。")
    require(finite(opt.cpk)>0,"Cpk_i 必须大于零")
    for v in [opt.lsl,opt.usl]:
        if v is not None:
            finite(v)
    require(opt.lsl is None or opt.usl is None or opt.lsl<opt.usl,"LSL 必须小于 USL")
    if opt.template:
        require(opt.template.is_file() and opt.template.suffix.lower()==".xlsx","模板路径无效")
    if opt.chain_config:
        require(opt.chain_config.is_file(),"配置文件不存在 "+str(opt.chain_config))
        cfg=json.loads(opt.chain_config.read_text(encoding="utf-8-sig"))
        require(isinstance(cfg,dict) and isinstance(cfg.get("links",[]),list), "配置须为 JSON 对象，links 为数组。")
        return cfg
    return {}


def main():
    for stream in (sys.stdout,sys.stderr):
        if stream and not stream.isatty() and hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="replace")
    opt=options()
    folder=locate(opt.bridge_dir)
    if opt.self_check:
        info=check(folder)
        print(json.dumps(info,allow_nan=False))
        return int(bool(info["forbidden_loaded"]) or not info["bridge_exists"])
    cfg=config(opt)
    b=Bridge(folder,opt.doc)
    sel=b.rows("ReadSelection")
    rows=b.rows("InspectDocument")
    model=snapshot(rows)
    if opt.from_catia:
        viz=interactive(opt,model,sel)
        cfg=config(opt)
        if hasattr(opt,"selected"):
            cfg={"links":opt.selected,"gap":opt.gap}
    result=extract(b,opt,cfg,rows,sel,model)
    if opt.from_catia:
        for h in result["links"]:
            print(h["id"],h["part"],h["name"],h["source"],h["note"],"α",h["alpha"],"L",h["L"],"ES/EI",h["ES"],h["EI"])
        for k,v in result["summary"].items():
            if not isinstance(v,dict):
                print(k,v)
        if ask("导出 Excel 分析报告？[y/N]",("y","n"))!="y":
            raise Cancel()
        opt.output=Path(ask("新建 .xlsx 文件的完整路径").strip('"'))
        opt.viz_part_out=opt.output.with_suffix(".CATPart") if viz else None
    elif not opt.yes:
        require(not (opt.output or opt.json_out or opt.viz_part_out),"写入前需要 --yes，未写入任何文件。")
    for path,suffix in [(opt.output,".xlsx"),(opt.viz_part_out,".catpart"),(opt.json_out,".json")]:
        if path:
            require(path.suffix.lower()==suffix and not path.exists() and path.parent.is_dir(),
                    f"请使用不存在的新文件和有效目录 {path} ({suffix})")
    if opt.output:
        with tempfile.TemporaryDirectory(dir=opt.output.parent,prefix="F62_stage_") as tmp:
            stage=Path(tmp)/"report.xlsx"
            report(result,opt.template,stage)
            stage.rename(opt.output)
        print("已生成",opt.output.resolve())
    if opt.viz_part_out:
        result["visualization"]=visualize(b,result,opt.viz_part_out.resolve())
        print("已生成",opt.viz_part_out.resolve())
    if opt.json_out:
        with opt.json_out.open("x",encoding="utf-8") as f:
            json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result["summary"].items() if k!="mc"},ensure_ascii=False,allow_nan=False))
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (Cancel,KeyboardInterrupt):
        print("已取消，未导出。")
        sys.exit(0)
    except Fault as exc:
        print(f"E{exc.code} {exc}",file=sys.stderr)
        sys.exit(exc.code)
    except Exception as exc:
        print(f"E7 分析或写入失败，请核对输入、文档和输出目录。{exc}",file=sys.stderr)
        sys.exit(7)
