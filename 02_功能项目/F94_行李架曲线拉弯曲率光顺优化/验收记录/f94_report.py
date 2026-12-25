"""Archive verified native output and draw the signed curvature measurements."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0,str(ROOT/"源码"))
CASES = {"M1":"实车前端", "M2":"实车后端", "M3_5":"解析前端 · 固定 5 阶",
         "M3_6":"解析后端 · 固定 6 阶", "M3_auto":"解析前端 · 自动",
         "M5":"多段 Join 与曲线端顶点",
         "M6_FB":"J08 前端 400 mm · 均衡光顺","M6_RB":"J08 后端 420 mm · 均衡光顺",
         "M6_FF":"J08 前端 400 mm · 容差内最顺","M6_RF":"J08 后端 420 mm · 容差内最顺",
         "M7_FB_Default":"前端 400 mm · 主版","M7_FB_MinDev":"前端 400 mm · 调整量优先",
         "M7_RB_Default":"后端 420 mm · 主版","M7_RB_MinDev":"后端 420 mm · 调整量优先",
         "M4_Lip":"超差唇边 · 未写入"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def comb(r, case, file, peer=None):
    import numpy as np
    import F94_FairingEngine as engine
    rear = case in ("M6_RB","M6_RF") or case.startswith("M7_RB_")
    img = Image.new("RGB", (1640, 1338 if rear else 1010), "#f0f4f9")
    d = ImageDraw.Draw(img)
    ink, muted, red, blue, green, orange = "#142c48","#435c77","#bc3f3f","#0064cb","#00845b","#b56900"
    def label(x,y,s,size=23,colour=ink,bold=False,anchor="lm"):
        font = ImageFont.truetype("C:/Windows/Fonts/msyh"+("bd" if bold else "")+".ttc",size)
        d.text((x,y),s,font=font,fill=colour,anchor=anchor)
    label(50,53,case+"   "+CASES[case],32,bold=True)
    label(50,105,"带符号曲率 κ  (1/mm)    /    横轴按绝对 X 行程展开    /    虚线为点 A",22,muted)
    current,reference = "v0.5","v0.3"
    if peer is not None:
        current,reference = ("调整量优先","主版") if r["profile"]=="min-deviation" else ("主版","调整量优先")
    legend=[("原曲线",red),(current,blue),("保留段",green)]
    old=None
    if case.startswith("M6_") or peer is not None:
        if peer is None:
            base=json.loads((HERE/"M6_v03.json").read_text(encoding="utf8"))
            poles=np.array(base[case]["poles"])
        else:
            poles=np.array(peer["poles"])
        x=engine.matrix(len(poles)-1,1201)@poles[:,0]
        old=((x-x[0])/(x[-1]-x[0]),engine.comb(poles,1201)[0])
        legend.append((reference,orange))
    for i,(name,col) in enumerate(legend):
        x=940+i*172
        d.line((x,70,x+44,70),fill=col,width=5)
        label(x+55,69,name,21,col,True)
    tail=r["retained_comb"]
    end=tail["progress"][-1]
    span=abs(r["poles"][-1][0]-r["poles"][0][0])
    window=min(.75,(end-1),(96 if rear else 65)/span)
    for i,plane in enumerate(("XY","ZX")):
        y=144+i*400
        d.rounded_rectangle((40,y,1600,y+378),radius=18,fill="white")
        label(68,y+40,plane,29,ink,True)
        before,after=(r[key][plane] for key in ("before","after"))
        label(155,y+40,"反弯  %d → %d     极值  %d → %d     曲率梳拐折  %d → %d     峰值 |d²κ/ds²|  %.3g → %.3g 1/mm³"%(
            before["reversals"],after["reversals"],before["extrema"],after["extrema"],
            before["comb_inf"],after["comb_inf"],before["max_d2kds2"],after["max_d2kds2"]),21,muted)
        label(1328,y+40,"点 A 局部放大",22,ink,True,"mm")
        for zoom in (False,True):
            left,right,start,stop=(1172,1556,1-window,1+window) if zoom else (173,1005,0,end)
            series=[]
            if not zoom:
                series.append((before["progress"],before["comb"],red,"#ecc0be"))
            elif old is not None:
                series.append((old[0],old[1][:,i],orange,None))
            series.extend([(after["progress"],after["comb"],blue,"#accff4"),
                           (tail["progress"],tail[plane],green,"#9fd8c5")])
            def clip(x,k):
                a,b=max(start,x[0]),min(stop,x[-1])
                u=np.r_[a,[t for t in x if a<t<b],b]
                return u,np.interp(u,x,k)
            series=[(*clip(x,k),color,light) for x,k,color,light in series]
            data=np.concatenate([k for x,k,color,light in series])
            lo,hi=float(data.min()),float(data.max())
            if not zoom:
                lo,hi=min(lo,0),max(0,hi)
            pad=max(1e-12,.055*(hi-lo))
            lo,hi=lo-pad,hi+pad
            def coord(x,k):
                return left+(right-left)*(x-start)/(stop-start), y+305-226*(k-lo)/(hi-lo)
            for j in range(5):
                k=lo+(hi-lo)*j/4
                a,b=coord(start,k),coord(stop,k)
                d.line([a,b],fill="#e3eaf1",width=2)
                label(left-12,a[1],f"{k:.3e}",17,muted,anchor="rm")
            if not zoom:
                d.line([coord(start,0),coord(stop,0)],fill="#9aabba",width=2)
            for x,k,color,light in series:
                pts=[coord(u,v) for u,v in zip(x,k)]
                if not zoom:
                    for u,v in list(zip(x,k))[::max(1,len(x)//55)]:
                        d.line([coord(u,0),coord(u,v)],fill=light,width=2)
                d.line(pts,fill=color,width=4 if zoom else 3)
            ax=coord(1,0)[0]
            for y0 in range(y+72,y+309,12):
                d.line((ax,y0,ax,y0+6),fill=ink,width=2)
            label(ax,y+340,"点 A",19,ink,True,"mm")
            label(left,y+340,f"−{span*window:.0f} mm" if zoom else "端点",18,muted,anchor="mm")
            label(right,y+340,f"+{span*window:.0f} mm" if zoom else "保留段",18,green,anchor="mm")
    if rear:
        # Independently parameterize each wire by 3D length back from A.
        d.rounded_rectangle((40,944,1600,1262),radius=18,fill="white")
        label(68,986,"XY    点 A 前 100 mm 的曲率变化率绝对值    |dκ/ds|  (1/mm²)",23,ink,True)
        series=[]
        for ctrl,col in ((poles,orange),(np.asarray(r["poles"]),blue)):
            xyz=(engine.matrix(len(ctrl)-1,4001)@ctrl)[::-1]
            dist=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(xyz,axis=0),axis=1))]
            slope=abs(engine.comb(ctrl,4001)[1][::-1,0])
            u=np.linspace(0.,100.,501)
            series.append((np.interp(u,dist,slope),col))
        peak=1.08*max(v.max() for v,col in series)
        for j in range(5):
            y=1200-42*j
            d.line((173,y,1110,y),fill="#dce6ef",width=2)
            label(158,y,f"{peak*j/4:.2e}",17,muted,anchor="rm")
            label(173+j*937/4,1231,"点 A" if j==4 else f"−{100-25*j} mm",18,muted,anchor="mm")
        for j,(v,col) in enumerate(series):
            pts=[(1110-9.37*x,1200-168*s/peak) for x,s in zip(u,v)]
            d.line(pts,fill=col,width=4)
            label(1178,1056+j*88,(reference if j==0 else current)+"   区间最小值",20,col,True)
            label(1178,1095+j*88,f"{v.min():.3e}  1/mm²",25,ink,True)
        d.line((1110,1022,1110,1200),fill=ink,width=2)
    label(50,1300 if rear else 972,f"F94   /   {r['version']}   /   {r['style']}      {r['degree']} 阶 × 1 段      双向最大偏差 {r['deviation']['max_mm']:.5f} mm      RMS {r['deviation']['rms_mm']:.5f} mm      保留侧采样 {tail['length_mm']:.1f} mm",21,muted)
    img.save(file)


def archive(folder):
    r = json.loads((folder/"verified.json").read_text(encoding="utf-8"))
    import subprocess
    py=ROOT/".venv/Scripts/python.exe"
    r["preview_test"]=json.loads(subprocess.check_output(
        [str(py) if py.is_file() else sys.executable,"-B",str(HERE/"f94_preview.py"),str(folder/"verified.json")],
        timeout=140))
    for key in CASES:
        peer=None
        if key.startswith("M7_"):
            other="Default" if key.endswith("_MinDev") else "MinDev"
            peer=r[key.rsplit("_",1)[0]+"_"+other]
        comb(r[key],key,folder/(key+"_comb.png"),peer)
    shots, parts = HERE/"机验截图", HERE/"机验产物"
    shots.mkdir(exist_ok=True)
    parts.mkdir(exist_ok=True)
    r["outputs"]={}
    for pattern, target in [("M*.jpg",shots), ("M*_comb.png",shots), ("M*_After.CATPart",parts), ("M*_blue.stp",parts)]:
        for src in sorted(folder.glob(pattern)):
            dst = target/src.name
            shutil.copyfile(src,dst)
            assert sha(src)==sha(dst)
            r["outputs"][dst.relative_to(HERE).as_posix()] = sha(dst)
    for key in ("M1","M2","M5","M6","M7_DualCompare"):
        for phase in ("Before","After"):
            for view in ("overall","detail"):
                assert f"机验截图/{key}_{phase}_{view}.jpg" in r["outputs"]
    assert len(r["outputs"])==55
    (HERE/"机验数据.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    markdown(r)


def transition_table(r):
    preview=r["M6_tight"]
    lines=[
        "## M6　跨点 A 曲率梳与变化率",
        "",
        f"在 [J08 完整长边](../测试样件/F94_J08_FullRail.CATPart) 的临时副本上，前段、中间边与后段合成一条 {r['M6_FB']['full_length']:.6f} mm 的显式线框。前后端按弧长 400、420 mm 取点 A。四组均从同一条原线出发，按表中编号写入 [M6_After.CATPart](机验产物/M6_After.CATPart)。复核单组时可隐藏其他三个结果集和本组接合整线。",
        "",
        "对照为 Git `a07cf61` 和标签 `F94-v0.3` 留档的 [v0.3 控制点与哈希](M6_v03.json)。逐组核对两版 141 个待调段和 65 个保留段测点的 float64 哈希，按同一条保留 Split 独立复算。另保留 [v0.2 对照](M6_v02.json) 以延续原有门槛。",
        "",
        "v0.5 主版沿用 v0.4 内核，以每个平面原曲率绝对峰值、A 点曲率绝对值和 10⁻⁶ mm⁻¹ 的最大值为尺度 K。对 Lκ′/K 和 L²κ″/K 计算弧长加权 RMS 与峰值，联合加速度离散程度、L²|Δκ″|/K 和多余拐折计分。两平面各占 50%。 G3 仍为等式约束，五阶搜索新增逐平面闭式 G4 候选。前端优先保留光滑单峰，后端 XY 要求无极值无拐折。",
        "",
        "|结果集|用例|策略|A 近场 / 交叉窗口 ΔX (mm)|最小份额|相邻最大比|最大偏差 (mm)|",
        "|---:|---|---|---:|---:|---:|---:|"]
    cases=[key for key in CASES if key.startswith("M6_")]
    for key in cases:
        v=r[key]
        a=v["audit"]
        d=a["transition"]["current"]
        lines.append(f"|{int(v['catia']['index'])}|{key}|{v['style']}|{v['fit']['window_dx']:.2f} / {v['fit']['cross_dx']:.2f}|{d['min_weight']:.7f}|{d['max_ratio']:.7f}|{a['deviation']['max_mm']:.6f}|")
    lines += ["","### 后端 XY 零平台复核","",
        "曲率极值数 ext 统计 κ′ 变号。梳形拐折数 comb_inf 统计 κ″ 变号，去噪阈值取 10⁻¹⁴ 和峰值的 10⁻⁵ 两者较大值。四组逐平面断言 comb_inf ≤ ext。另检查同号斜率之间是否出现十倍或更深的谷底，避免将正常过峰的异号斜率误判为平台。",
        "",
        "|用例|XY 极值 / 拐折|ZX 极值 / 拐折|XY / ZX 归一化尺度 (mm⁻¹)|XY / ZX 多余拐折|",
        "|---|---:|---:|---:|---:|"]
    for key in cases:
        a=r[key]
        current=a["audit"]["transition"]["current"]
        ex,inf=current["ext"],current["comb_inf"]
        assert a["zero_terrace"] and all(i<=e for i,e in zip(inf,ex))
        lines.append(f"|{key}|{ex[0]} / {inf[0]}|{ex[1]} / {inf[1]}|{a['k_scale'][0]:.4e} / {a['k_scale'][1]:.4e}|{current['terrace'][0]} / {current['terrace'][1]}|")
    lines += ["",
        "后端从点 A 向端点回看 100 mm。塌陷倍数取 A 处变化率绝对值除以区间最小值，回弹倍数取越过最低点后区间内的最大值除以最小值。另逐点复核全段从 A 向端点的变化率绝对值没有回升。计算采用 4001 点回导网格，图中曲线按弧长插值显示。",
        "",
        "|用例|版本|A 处 abs(κ′)|100 mm 内最小 abs(κ′)|塌陷倍数|回弹倍数|",
        "|---|---|---:|---:|---:|---:|"]
    for key in ("M6_RB","M6_RF"):
        a=r[key]
        t=a["audit"]["transition"]
        for part,version in (("v03","v0.3"),("current","v0.5 主版")):
            row=t[part]
            s=row["xy_slope"]
            if part=="current":
                assert row["ext"][0]==row["comb_inf"][0]==0 and s["drop_100"]<10 and s["recovery_100"]<10
            lines.append(f"|{key}|{version}|{abs(s['dk_A']):.4e}|{s['min_abs_100']:.4e}|{s['drop_100']:.2f}×|{s['recovery_100']:.2f}×|")
    lines+=["","|后端 XY|变化率峰值降低倍数|加速度峰值降低倍数|A 点跳变 · 引擎拟合|A 点跳变 · 回导独立拟合|",
            "|---|---:|---:|---:|---:|"]
    for key in ("M6_RB","M6_RF"):
        a=r[key]
        t=a["audit"]["transition"]
        old,new=t["v03"],t["current"]
        lines.append(f"|{key}|{old['max_dkds'][0]/new['max_dkds'][0]:.3f}×|{old['max_d2kds2'][0]/new['max_d2kds2'][0]:.3f}×|{a['after']['XY']['g4_jump']:.3e}|{new['g4_jump'][0]:.3e}|")
    lines+=["","引擎跳变相对保留侧近场窗口的估计计算。独立回导还包含 STEP 舍入、重开与保留 Split 的七次拟合差异。两列均为 mm⁻³。旧版在约 4.7×10⁻⁵ mm⁻¹ 处的水平段在下图用橙色标出。若需看每个工况的双平面对比，见后文各组曲率梳。",
            "","![后端均衡光顺与旧版 XY 斜率对照](机验截图/M6_RB_comb.png)",""]
    lines += ["","### v0.3 与 v0.5 主版逐平面对照","",
        "下表每项均按 v0.3 → v0.5 主版 表示。κ′ 单位为 mm⁻²，κ″ 及点 A 跳变为 mm⁻³。两版均参照同一条保留 Split 在 A 附近的独立七次拟合。新版控制点来自保存重开后单独导出的 STEP。另一路按 y(x)、z(x) 链式求导，在 4001 点独立复算 κ″，交叉核对引擎的参数曲线公式。",
        "",
        "|用例|平面|峰值 abs(κ′)|峰值 abs(κ″)|A 点 abs(Δκ″)|梳形拐折|",
        "|---|---|---:|---:|---:|---:|"]
    for key in cases:
        t=r[key]["audit"]["transition"]
        for j,plane in enumerate(("XY","ZX")):
            def pair(field,fmt=".3e"):
                return " → ".join(format(t[s][field][j],fmt) for s in ("v03","current"))
            lines.append(f"|{key}|{plane}|{pair('max_dkds')}|{pair('max_d2kds2')}|{pair('g4_jump')}|{pair('comb_inf','d')}|")
    lines += ["",
        "延续 v0.2 的专项门槛，取两投影中的较大峰值。相对 v0.2，变化率峰值至少下降 10%，曲率加速度峰值至少下降 35%，A 点跳变至少下降 40%，两平面拐折总数减少。每组另核对控制距份额 ≥ 0.10、相邻比 ≤ 1.55、G3 绝对差 < 3×10⁻⁸、无反弯、至多一个极值、R ≥ 250 mm 和双向偏差 ≤ 1 mm。",
        "",
        f"偏差优先补测用前端 400 mm，解压引擎接收 `--style tight --target 0.5`，预览值 {preview['deviation']['max_mm']:.6f} mm，未写入。容差内最顺允许接近目标上界。对极小余量应预留制造和采样公差。",
        "",
        "图中红色为原始待调段，绿色为实际保留侧。左图显示完整曲率梳，右图聚焦 A 附近，橙色为 v0.3 候选线。局部图独立缩放纵轴。横向距离按 X 投影展开。",
        "",
        "|原线|写入后|","|---|---|"]
    for size,side in [("overall","整体"),("detail","线框")]:
        lines.append(f"|![{side}前](机验截图/M6_Before_{size}.jpg)|![{side}后](机验截图/M6_After_{size}.jpg)|")
    return lines+[""]


def dual_table(r):
    v=r["V0"]
    rows=[
        "## M7　同一零件内的两套结果",
        "",
        f"主版保留 Git `ce87d03` 的 v0.4 零平台内核。曲线调整量优先版从 Git `a07cf61` 原样取出 10 个不同的求解函数，其余相同的计算函数共用。两个 CATMain 分别传入 `--profile default` 和 `--profile min-deviation`。独立解压自检返回版本 `{v['self_check']['version']}`、配置 `{v['self_check']['profiles']}`，包内只有一份 F94_Engine.exe。",
        "",
        "[打开 M7 双版对照零件](机验产物/M7_DualCompare_After.CATPart) · [v0.3 控制点及原始测量值](M6_v03.json)",
        "",
        "v0.5 构建时另从两次提交取出原始引擎和机验数据。逐个比对 v0.3 的 34 个计算函数，移除封装引入的缩进后，函数源码一致。对两套内核分别重放各自前后端均衡、前后端容差内最顺、前端偏差最小优先，共 10 组。每组的控制点与预览偏差各字段均与其历史记录完全一致。下表采用保存重开后的独立测量值。",
        "",
        "在同一份 J08 完整长边副本中，按前端主版、前端调整量优先、后端主版、后端调整量优先的顺序写入。每次取同一原线和对应端的两个基准点，使用均衡策略、1 mm 目标、R250、自动阶次。两套编号都从 1 开始。保存后关闭重开，对四组逐一执行原线签名、可见性、Join 更新及长度、G0–G3、STEP 单段与控制点回读检查。",
        "",
        "|工况|实测结果集|阶次 × 段|回读最大偏差 mm|对照值 mm|绝对差 mm|XY / ZX 最小半径 mm|",
        "|---|---|---:|---:|---:|---:|---:|"]
    for case in (c for c in CASES if c.startswith("M7_")):
        run=r[case]
        a=run["audit"]
        diag=a["projections"]
        assert run["identical_poles"] and run["reference_delta"]<.001
        rows.append(f"|[{case}](机验截图/{case}_comb.png)|`{a['tree']['group']}`|{run['degree']} × 1|{a['deviation']['max_mm']:.6f}|{run['reference_max']:.6f}|{run['reference_delta']:.3g}|{diag['XY']['min_radius']:.2f} / {diag['ZX']['min_radius']:.2f}|")
    ext=r["M7_MinDev"]["extension"]["extrapol"]
    rows += ["",
        "调整量优先版对照值取自 v0.3 保存件的独立复测，主版取本轮 M6。两端调整量优先版均与 v0.3 原始控制点逐项相同，独立回导为 6 阶单段、端节点重数 (7,7)。主版前端为 6 阶，后端为 5 阶。后端调整量优先版保留 v0.3 的局部平台特性。需要后端 XY 零平台时请用主版。",
        "",
        "### 结构树回读",
        "",
        "|蓝线|接合整线|隐藏子集|",
        "|---|---|---|"]
    for case in (c for c in CASES if c.startswith("M7_")):
        t=r[case]["audit"]["tree"]
        rows.append(f"|`{t['blue_name']}`|`{t['join_name']}`|`{t['inner_name']}`|")
    rows += ["",
        f"另在独立解析件副本上开启调整量优先版 100 mm 延伸，核对 `F94_MinDeviation_端部曲率延伸检查_1`、黄色 RGB(255,200,0)、ContinuityType={ext['continuity']} 以及隐藏支撑。此补测不保存到对照零件。",
        "",
        "### 原生 CATIA 视图",
        "",
        "同件结果中，两个版本的蓝线与整线会重叠。可隐藏其他结果集及本组整线，再选蓝线进行曲率梳检查。下方对比图中蓝色为当前入口，橙色为同一端的另一入口，绿色为原线保留段。",
        "","|写入前|保存前四组共存|","|---|---|"]
    for size,side in (("overall","整体"),("detail","线框")):
        rows.append(f"|![{side}前](机验截图/M7_DualCompare_Before_{size}.jpg)|![{side}后](机验截图/M7_DualCompare_After_{size}.jpg)|")
    rows+=["","![后端调整量优先与主版对照](机验截图/M7_RB_MinDev_comb.png)",""]
    return rows


def markdown(r):
    v = r["V0"]
    lines = [
        "# F94 行李架曲线拉弯曲率光顺优化 · v0.5 自动验证",
        "",
        f"**V0、双入口 I1–I3、M1–M7 及 Edge 全部通过。** {r['date'].replace('T',' ')}，Windows x64，CATIA {r['environment']}。本次仅提交本地机验材料，未登记机验结果、未发布。",
        "",
        "[使用说明](../README.md) · [免安装 ZIP](../打包构建/F94_v0.5_免安装.zip) · [机验原始数据](机验数据.json) · [隔离驱动](f94_machine.py) · [报告生成器](f94_report.py)",
        "",
        *dual_table(r),
        *transition_table(r),
        "## 交互链路回归",
        "",
        "v0.1 基线为 Git 提交 `8247271`，归档标签为 `F94-v0.1`。旧宏在零预选时把不受支持的 Curve 传入 SelectElement2，触发 ScriptingERR_1002。旧机验直接调用引擎和会话交接，跳过了 CATMain 的拾取分支。从 v0.2 起将实际过滤器和完整入口一并纳入回归，固定文件名与 CATMain 保持不变。",
        "",
        "### I1　实际宏的选择过滤器",
        "",
        f"通过 ExecuteScript 调用解压版宏的 CurveFilters() 与 PointFilters()，分别读到 `{', '.join(r['I1']['curve'])}` 和 `{', '.join(r['I1']['point'])}`。逐项预选一个对象，按原顺序把返回值传给 B33 的 SelectElement2，允许使用当前选择。下表列出 CATIA 实际返回值与命中类型。",
        "",
        "|入口|对象|实际对象类型|返回值|命中过滤器|",
        "|---|---|---|---|---|"]
    for label,suffix in (("主版",""),("调整量优先","_MinDev")):
        info=r["I1"+suffix]
        assert info["curve"]==r["I1"]["curve"] and info["point"]==r["I1"]["point"]
        for key,row in info["tests"].items():
            match=row["matched"] or "未命中，等待后按 Esc"
            lines.append(f"|{label}|{key}|`{row['object_type']}`|{row['result']}|{match}|")
    other_esc=r["I2_MinDev"]
    esc=r["I2"]
    lines += ["","整张 OPEN_SHELL #41 未被接受。监测到 CATIA 仍在等待选择，向隔离窗口定向发送 Esc 后返回 Cancel。其余 7 项均返回 Normal。多段线框返回整个 HybridShapeAssemble，未降为局部子边。所有测试均未检测到脚本错误框。",
        "", "### I2　空预选调用 CATMain", "",
        f"清空选择后从解压目录通过 ExecuteScript 运行 CATMain。隔离窗口句柄 {esc['frame']}，原生状态栏实测为“{esc['prompt']}”。仅向该进程的窗口投递 VK_ESCAPE 按下与释放。宏正常返回，选择数为 0，脚本错误框记录 {len(esc['errors'])} 条，零件未修改。",
        "",
        f"调整量优先版也从空选择调用 CATMain，实测提示“{other_esc['prompt']}”，定向 Esc 取消，错误框 {len(other_esc['errors'])} 条，零件未修改。两个入口的过滤器及实际命中结果见上表。",
        "", "### I3　预选三项启动 Tk 面板", "",
        "在隔离进程内设置 F94_HOME 指向解压目录，调用入口宏 CATMain，实际经 WScript.Shell 启动 EXE。两个入口各运行两次，分别使用 Front、Front_A、Front_E 和原生曲面边、Front_A、曲面顶点。核对引擎父进程为本轮 CNEXT，映像路径与解压 EXE 一致，进程 PATH 不含 Python、Anaconda 或 .venv。引擎自带的 pywin32 目录随运行时加载。",
        "",
        "|预选|引擎 PID|窗口句柄|标题|尺寸 px|可见 / 前台|短暂置顶 / 已释放|退出码|",
        "|---|---:|---:|---|---:|---|---|---:|"]
    for suffix in ("","_MinDev"):
        for key,t in r["I3"+suffix]["panels"].items():
            lines.append(f"|{key}|{t['pid']}|{t['hwnd']}|`{t['title']}`|{t['width']} × {t['height']}|{t['visible']} / {t['foreground']}|{t['topmost']} / {t['released']}|{t['exit_code']}|")
    lines += ["","WM_CLOSE 均只投递给已核对 PID 的 TkTopLevel。窗口消失、引擎退出后核对 Saved、几何集数、参数数、输入特征数、曲线长度及样式、原始点坐标和副本文件哈希，均保持不变。",
        "", "### Tk 控件与解析公式补测", "",
        f"另以 [预览回归](f94_preview.py) 在隐藏的源码面板中加载本次 M6 前段测点，调用计算预览按钮，依次触发三档策略和 0.5、0.05 mm 的目标变化。共完成 {len(r['preview_test']['previews'])} 次预览，核对两图的点 A 虚线、绿色保留段、重算期间禁写、0.5 mm 通过及 0.05 mm 超差禁写。切回均衡策略并将目标收紧到 0.5 mm 后，候选偏差 {r['preview_test']['previews'][-1]['max_mm']:.6f} mm，界面明确提示仍有多余拐折或斜率塌陷且保留写入选项。该测试不连接 CATIA。另用幅值 50∶1 的两平面同形信号复核归一化等权，检查真实二次变向、斜率近零回弹、正常过峰及浮点噪声，并核对预算内零平台优先与无零平台解时的回退顺序。另核对 {r['preview_test']['spacing_profiles']} 组六阶控制距，十组闭式 G4 种子的最大跳变为 {r['preview_test']['g4_seed_max']:.3g} mm⁻³，放大三倍后无量纲指标保持一致。",
        "",
        f"调整量优先版源码面板另完成 {len(r['preview_test']['min_deviation'])} 次预览，核对三档策略、跨点 A 绿色保留段、超差禁写和 v0.3 指标。前端均衡与容差内最顺的控制点均与留档值严格相同。",
        "", "### M5　含内部顶点的多段线与原生端顶点", "",
        f"在 J08 的 Front 起端接入一段直线，关闭 Join 简化，形成总长 {r['M5']['input_length']:.6f} mm 的两段线。读取到两个线端顶点与一个 NotWireBoundaryMonoDimFeatVertex 内部顶点。复用 I1 逐项拾取且已清空选择的 Join、Front_A、线端顶点对象，经过 ConnectSession 和桥接宏，完整求解并写入。保存、重开后核对原线长度和三个顶点，再独立量测、回导蓝线。结果见下表。",
        "",
        "## 实车与解析件量化结果",
        "",
        "距离与半径单位为 mm。M1–M3、M5–M7 以保存后重开、独立回读的结果为准。M4 唇边行仅显示被拦截的数值候选，未生成任何几何。最大值取原线到蓝线及反向两者较大值。Y 与 Z 为垂足残差分量的绝对最大值。",
        "",
        "|用例|阶次 × 段|最大 / RMS|原→新 / 新→原|Y / Z|XY / ZX 最小半径|XY / ZX 反弯|XY / ZX 极值|求解秒|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for case in CASES:
        t = r[case]
        d = t.get("audit",t)["deviation"]
        a,b = [t["audit"]["projections"][key] if "audit" in t else t["after"][key] for key in ("XY","ZX")]
        lines.append(f"|{case}|{t['degree']} × 1|{d['max_mm']:.6f} / {d['rms_mm']:.6f}|{d['forward']:.6f} / {d['backward']:.6f}|{d['y_mm']:.6f} / {d['z_mm']:.6f}|{a['min_radius']:.2f} / {b['min_radius']:.2f}|{a['reversals']} / {b['reversals']}|{a['extrema']} / {b['extrema']}|{t['seconds']:.2f}|")
    lines += ["","### 阶次选择与预览值","",
              "下表为引擎搜索值。主版自动模式优先满足偏差预算。均衡、容差内最顺在预算内优先零平台，再综合偏差与光顺度，在同一优先级下 6 阶评分加 2.5% 及 0.005 的复杂度代价。偏差优先仅加 0.005，所选值可略高于另一个可行阶次。调整量优先版沿用 v0.3 的原始选阶规则。固定阶次时仅搜索指定阶次。独立复测的采样密度更高，读数见上表。","",
              "|用例|5 阶最大偏差|6 阶最大偏差|所选阶次|拟合残差 (mm)|","|---|---:|---:|---:|---:|"]
    for case in CASES:
        t = r[case]
        costs = t["best_by_degree"]
        values = [f"{costs[k]:.6f}" if k in costs else "—" for k in ("5","6")]
        lines.append(f"|{case}|{values[0]}|{values[1]}|{t['degree']}|{t['fit']['residual_mm']:.3g}|")
    lines += ["","### 端点、保留段与接合整线","",
        "验收上限为端点及点 A 各 0.001 mm、切向 0.05°、G2 相对差 2%、Join 长度差 0.01 mm。本轮另以 1×10⁻⁷ mm⁻² 检查 G3 绝对差。表中 G2、G3 均取两平面的较大误差。",
        "", "|用例|端点误差|A 点 G0|G1 (°)|G2 相对差|G3 绝对差|蓝线 + 保留段|整线|长度差|回导节点重数|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for case in list(CASES)[:-1]:
        t = r[case]["audit"]
        c,b = t["continuity"],t["tree"]
        lines.append(f"|[{case}](机验产物/{case}_blue.stp)|{c['endpoint']:.3g}|{c['G0']:.3g}|{c['G1_deg']:.3g}|{max(c['G2_relative'])*100:.5g}%|{max(c['G3_abs']):.3g}|{b['blue']:.5f} + {b['kept']:.5f}|{b['join']:.5f}|{b['join_error']:.3g}|{t['export']['multiplicities']}|")
    lines += ["","### 原曲线与候选线的投影比较","",
              "原线变化率与极值来自测点局部拟合，容易受原始面裁剪误差、采样间距和噪声影响。两投影分别使用 (x,y) 与 (x,z)，从端点走向 A。峰值变化率单位为 mm⁻²。改善倍数按原线峰值除以新线峰值计算。",
              "", "|用例|平面|反弯|极值|最小半径|峰值变化率|改善倍数|","|---|---|---:|---:|---:|---:|---:|"]
    for case in CASES:
        for key in ("XY","ZX"):
            a,b = r[case]["before"][key],r[case]["after"][key]
            lines.append(f"|{case}|{key}|{a['reversals']} → {b['reversals']}|{a['extrema']} → {b['extrema']}|{a['min_radius']:.2f} → {b['min_radius']:.2f}|{a['max_dkds']:.4g} → {b['max_dkds']:.4g}|{b['rate_gain']:.3g}×|")
    lines += ["","## 用例、环境与执行范围","",
        f"- V0 以 CATSTART 和 RunAsInvoker 创建独立可见会话，临时 Moniker 交接，新 PID 为 {r['pid']}。启动时为空会话，核对 B33 SP4 后才打开副本，结束时已退出。隔离机验进程超时 1700 秒，单次引擎等待 85 秒。",
        f"- 解压运行路径为 `{v['self_check']['engine']}`。PATH 仅含 `{v['path']}`，剥离 Python、Anaconda、虚拟环境与 Tcl/Tk 环境变量。自检、三个脚本的 Probe、两入口的 ResolveLaunchCommand 和全部无头用例均从该 ZIP 解压目录运行。未用系统 Python 代替引擎。外部机验驱动使用 Python。三宏 CP936 无损往返、无 BOM、CRLF、首行与版本通过，脚本与 EXE 均核对了源码或构建目录和解压副本哈希。共比对 {v['file_count']} 项，完整 SHA-256 清单见机验数据 V0.manifest。",
        "- 三份基准件均由 B33 SP4 制作、保存和打开，设为只读。每轮只打开临时副本。本轮未读取或打开桌面原件。初始几何均无 F94 结果集。",
        "- M1、M2 使用 [J08 双端基准件](../测试样件/F94_J08_RoofRail_FrontRear.CATPart)。从隐藏的 OPEN_SHELL #41 对应长边提取显式曲线。Front、Rear 分别沿正、负 X，按弧长 320、300 mm 分界。默认 R250、变化率不限、允许一个峰谷、自动阶次、目标 1 mm。原曲线名称、长度、样式和两点坐标不变。",
        "- M3 使用 [解析基准件](../测试样件/F94_Synthetic_G3_Validation.CATPart)。主段 y=0.00025x²+1.1×10⁻⁷x³，z=−0.0002x²−8×10⁻⁸x³，前 18 mm 的 6 阶段第二控制点扰动产生反弯和急弯。后端反转 X 并平移 Y。同一文档按固定 5、固定 6、自动顺序生成三个编号，保存重开后逐个复验。固定两组均限零极值。第一组设 XY 300、ZX 400、变化率上限 2×10⁻⁵，并开启 100 mm 曲率延伸，回读 ContinuityType=1 及黄色 RGB(255,200,0)。其余组均无延伸。",
        "- 每组默认仅有蓝线和整线可见。回读蓝色 RGB(0,112,255)、宽度 2、隐藏子集与一个 Split、Join 的 Connex 和 TangencyContinuity 为真、合并距离 0.001 mm，检查更新状态与长度。独立导出蓝线至临时单曲线 CATPart 后转 STEP，核对唯一 B 样条、阶次、控制点数、端点重数和无内部节点。",
        f"- 附加用例以 J08 曲面原生边 TriDimFeatEdge 和端顶点输入，成功写入，端点误差 {r['Edge']['catia']['endpoint']:.3g} mm。",
        "", "### M4 拦截与阈值反证","",
        "Lip 样件使用大反向唇边，exceeds_target_dev = true。"+r['M4_Lip']['bottleneck'].replace("当前最优","自动选阶结果")+" 原 CATPart 的 Saved 状态、几何集数、参数数、输入特征数与对照曲线签名保持一致。下列测试均无写入，产品文档另核对保存状态和子产品数。",
        "", "|输入或约束|返回信息|","|---|---|"]
    for key, val in r["M4_errors"].items():
        lines.append("|"+key+" "+" ".join(val.get("flags",[]))+"|"+val["error"]+"|")


    lines += ["","## 数值方法与限制","",
        "从原端点至 A 获取 141 个等弧长测点，保留侧另取 A 和 64 个局部加密点，按 1.6 次幂分布，最多覆盖 100 mm。用锚定的加权六次多项式与多窗口交叉校验估计微分，拟合残差要求低于 0.001 mm。共享单调 X 的 5 或 6 阶控制多边形以链式法则锁定 A 处三阶导数。先按 X 分布解耦扫搜，再联合微调，最终双向点到折线复核。401 点之外还评估曲率和变化率驻点。求解秒数仅包含引擎数值计算，不含 CATIA 文档操作、采样与导入。",
        "",
        "独立审计从保存件回读蓝线 161 个测点、保留 Split 91 个测点和原线 601 个测点（M6、M7 用 1801 点，保留段取 A 附近 36 mm）。以回导控制点的 4001 点投影复核硬约束，另对保留侧做七次拟合。远端裁剪顶点可能偏离支撑线一个建模公差，故拟合排除远离 A 的最后一个顶点，保留 A。三维偏差按 3201 点折线复算，和预览用的 1601 点 Hermite 重采样值有离散差异。G3 的数学锁定对象是保留侧拟合微分，实际数值见回读表。极短局部波动可能落在原线采样间隔内，离散多起点搜索不构成全局最优证明。",
        "",
        "B33 直接对蓝线做曲率延伸会在无界支撑上增加外部节点。交付版仅当开启检查线时，在隐藏集中从同一 STEP 独立导入延伸支撑，蓝线回导仍按完整支撑仅含两个节点验收。临时采样会使用系统剪贴板。原生宏加载、会话传递与无头几何路径已测。本轮 I2 已实测第一步 Esc，I3 已实测标题栏关闭。连续三次真实鼠标拾取、第 2、3 步 Esc、面板缩放、在 CATIA 中点击写入按钮、人工保存决定仍需人工检查。",
        "",
        "本地参考为 F89 v0.3 的启动与 STEP 回退流程、F93 的独立 CATSTART 会话。导航记录无指定外部代码库。已在线查阅 pycatia 汇编的 CAA 接口说明，涉及 [选择与过滤](https://pycatia.readthedocs.io/en/latest/api/pycatia/in_interfaces/selection.html)、[Join 检查](https://pycatia.readthedocs.io/en/latest/api/pycatia/hybrid_shape_interfaces/hybrid_shape_assemble.html)、[Split 方向](https://pycatia.readthedocs.io/en/latest/api/pycatia/hybrid_shape_interfaces/hybrid_shape_split.html)、[曲率延伸](https://pycatia.readthedocs.io/en/latest/api/pycatia/hybrid_shape_interfaces/hybrid_shape_extrapol.html)。运行时使用 pywin32，几何结果以本机 B33 读数为准。",
        "", "## 原生视图与曲率梳","",
        "整体图显示参考 A 面，局部图隐藏参考面与另一条长边并重新居中。图像由 ActiveViewer.CaptureToFile 直接生成。实车曲线偏差远小于整体视图的单个像素，颜色和曲率梳可辅助判断，具体数值见上表。"]
    for case,name in CASES.items():
        lines+=["",f"### {case}　{name}",""]
        if case in ("M1","M2","M5"):
            lines += [f"[打开结果件](机验产物/{case}_After.CATPart)","","|写入前|写入后|","|---|---|"]
            for size,side in [("overall","整体"),("detail","局部")]:
                lines.append(f"|![{side}前](机验截图/{case}_Before_{size}.jpg)|![{side}后](机验截图/{case}_After_{size}.jpg)|")
        if case=="M3_5":
            lines+=["[打开含三个独立结果集的解析件](机验产物/M3_After.CATPart)"]
        if case=="M7_RB_MinDev":
            lines+=["[打开后端双版曲率梳对照](机验截图/M7_RB_MinDev_comb.png)"]
        elif case=="M6_RB":
            lines+=["[打开后端均衡光顺与旧版斜率对照图](机验截图/M6_RB_comb.png)"]
        else:
            lines+=["",f"![{name}曲率对比](机验截图/{case}_comb.png)"]
    lines+=["","## SHA-256 校验","",
            "输入、打包交付件及机验文件均绑定本轮实测。解压副本经逐项比对。截图与各输出文件的完整校验值另见机验数据。",
            "","|文件|SHA-256|","|---|---|"]
    sources = {x.name:sha(x) for x in (ROOT/"源码/F94_FairingEngine.py", HERE/"f94_machine.py",HERE/"f94_report.py",HERE/"f94_long.py",HERE/"f94_preview.py",HERE/"M6_v02.json",HERE/"M6_v03.json")}
    for key,h in {**r['inputs'],**v["hashes"],**sources,"F94_v0.5_免安装.zip":v["zip_sha256"]}.items():
        lines.append(f"|`{key}`|`{h}`|")
    (HERE/"自动验证.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    archive(Path(sys.argv[1]))

