"""Archive verified native output and draw the signed curvature measurements."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CASES = {"M1":"实车前端", "M2":"实车后端", "M3_5":"解析前端 · 固定 5 阶",
         "M3_6":"解析后端 · 固定 6 阶", "M3_auto":"解析前端 · 自动",
         "M5":"多段 Join 与曲线端顶点", "M4_Lip":"超差唇边 · 未写入"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def comb(r, case, file):
    img = Image.new("RGB", (1560, 860), "#f0f4f9")
    d = ImageDraw.Draw(img)
    ink, muted, red, blue = "#142c48","#435c77","#bc3f3f","#0064cb"
    def label(x,y,s,size=23,colour=ink,bold=False,anchor="lm"):
        font = ImageFont.truetype("C:/Windows/Fonts/msyh"+("bd" if bold else "")+".ttc",size)
        d.text((x,y),s,font=font,fill=colour,anchor=anchor)
    label(50,53,case+"   "+CASES[case],34,bold=True)
    label(50,105,"带符号曲率 κ  (1/mm)    /    横轴按端点至 A 的绝对 X 差归一化",22,muted)
    for i,(name,col) in enumerate([("原曲线",red),("单段候选线",blue)]):
        x=1100+i*185
        d.line((x,70,x+44,70),fill=col,width=5)
        label(x+55,69,name,21,col,True)
    for i,plane in enumerate(("XY","ZX")):
        y=145+i*335
        d.rounded_rectangle((40,y,1520,y+315),radius=20,fill="white")
        label(68,y+43,plane,29,ink,True)
        before,after=(r[key][plane] for key in ("before","after"))
        label(169,y+43,"反弯  %d → %d     极值  %d → %d     最小半径  %.2f → %.2f mm     峰值 |dκ/ds|  %.3g → %.3g 1/mm²"%(
            before["reversals"],after["reversals"],before["extrema"],after["extrema"],
            before["min_radius"],after["min_radius"],before["max_dkds"],after["max_dkds"]),22,muted)
        peak=max(abs(x) for x in before["comb"]+after["comb"])*1.05
        positive=max(before["comb"]+after["comb"])>peak*.005
        negative=min(before["comb"]+after["comb"])<-peak*.005
        low, high = (-peak if negative else 0),(peak if positive else 0)
        def coord(x,k):
            return 186+1280*x, y+257-172*(k-low)/(high-low)
        for j in range(5):
            k=low+(high-low)*j/4
            a,b=coord(0,k),coord(1,k)
            d.line([a,b],fill="#9aabba" if abs(k)<1e-14 else "#e3eaf1",width=2)
            label(165,a[1],"0" if not k else f"{k:.2e}",18,muted,anchor="rm")
            x=j/4
            label(coord(x,0)[0],y+284,["端点","25%","50%","75%","点 A"][j],18,muted,anchor="mm")
        for row,color,light in ((before,red,"#ecacac"),(after,blue,"#86bdf0")):
            points=list(zip(row["progress"],row["comb"]))
            for x,k in points[::max(1,len(points)//70)]:
                d.line([coord(x,0),coord(x,k)],fill=light,width=2)
            d.line([coord(x,k) for x,k in points],fill=color,width=3)
    label(50,827,f"F94   /   {r['version']}      {r['degree']} 阶 × 1 段      双向最大偏差 {r['deviation']['max_mm']:.5f} mm      RMS {r['deviation']['rms_mm']:.5f} mm",21,muted)
    img.save(file)


def archive(folder):
    r = json.loads((folder/"verified.json").read_text(encoding="utf-8"))
    for key in CASES:
        comb(r[key],key,folder/(key+"_comb.png"))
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
    for key in ("M1","M2","M5"):
        for phase in ("Before","After"):
            for view in ("overall","detail"):
                assert f"机验截图/{key}_{phase}_{view}.jpg" in r["outputs"]
    assert len(r["outputs"])==29
    (HERE/"机验数据.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    markdown(r)


def markdown(r):
    v = r["V0"]
    lines = [
        "# F94 行李架曲线拉弯曲率光顺优化 · v0.2 自动验证",
        "",
        f"**V0、I1–I3、M1–M5 及 Edge 全部通过。** {r['date'].replace('T',' ')}，Windows x64，CATIA {r['environment']}。本次仅提交本地机验材料，未登记机验结果、未发布。",
        "",
        "[使用说明](../README.md) · [免安装 ZIP](../打包构建/F94_v0.2_免安装.zip) · [机验原始数据](机验数据.json) · [隔离驱动](f94_machine.py) · [报告生成器](f94_report.py)",
        "",
        "## v0.2 缺陷与交互回归",
        "",
        "v0.1 基线为 Git 提交 `8247271`，归档标签为 `F94-v0.1`。旧宏在零预选时把不受支持的 Curve 传入 SelectElement2，触发 ScriptingERR_1002。旧机验直接调用引擎和会话交接，跳过了 CATMain 的拾取分支。本版将实际过滤器和完整入口一并纳入回归，固定文件名与 CATMain 保持不变。",
        "",
        "### I1　实际宏的选择过滤器",
        "",
        f"通过 ExecuteScript 调用解压版宏的 CurveFilters() 与 PointFilters()，分别读到 `{', '.join(r['I1']['curve'])}` 和 `{', '.join(r['I1']['point'])}`。逐项预选一个对象，按原顺序把返回值传给 B33 的 SelectElement2，允许使用当前选择。下表列出 CATIA 实际返回值与命中类型。",
        "",
        "|对象|实际对象类型|返回值|命中过滤器|",
        "|---|---|---|---|"]
    for key,row in r["I1"]["tests"].items():
        match=row["matched"] or "未命中，等待后按 Esc"
        lines.append(f"|{key}|`{row['object_type']}`|{row['result']}|{match}|")
    esc=r["I2"]
    lines += ["","整张 OPEN_SHELL #41 未被接受。监测到 CATIA 仍在等待选择，向隔离窗口定向发送 Esc 后返回 Cancel。其余 7 项均返回 Normal。多段线框返回整个 HybridShapeAssemble，未降为局部子边。所有测试均未检测到脚本错误框。",
        "", "### I2　空预选调用 CATMain", "",
        f"清空选择后从解压目录通过 ExecuteScript 运行 CATMain。隔离窗口句柄 {esc['frame']}，原生状态栏实测为“{esc['prompt']}”。仅向该进程的窗口投递 VK_ESCAPE 按下与释放。宏正常返回，选择数为 0，脚本错误框记录 {len(esc['errors'])} 条，零件未修改。",
        "", "### I3　预选三项启动 Tk 面板", "",
        "在隔离进程内设置 F94_HOME 指向解压目录，调用入口宏 CATMain，实际经 WScript.Shell 启动 EXE。以下两次分别使用 Front、Front_A、Front_E 和原生曲面边、Front_A、曲面顶点。核对引擎父进程为本轮 CNEXT，映像路径与解压 EXE 一致，进程 PATH 不含 Python、Anaconda 或 .venv。引擎自带的 pywin32 目录随运行时加载。",
        "",
        "|预选|引擎 PID|窗口句柄|标题|尺寸 px|可见 / 前台|短暂置顶 / 已释放|退出码|",
        "|---|---:|---:|---|---:|---|---|---:|"]
    for key,t in r["I3"]["panels"].items():
        lines.append(f"|{key}|{t['pid']}|{t['hwnd']}|{t['title']}|{t['width']} × {t['height']}|{t['visible']} / {t['foreground']}|{t['topmost']} / {t['released']}|{t['exit_code']}|")
    lines += ["","WM_CLOSE 均只投递给已核对 PID 的 TkTopLevel。窗口消失、引擎退出后核对 Saved、几何集数、参数数、输入特征数、曲线长度及样式、原始点坐标和副本文件哈希，均保持不变。",
        "", "### M5　含内部顶点的多段线与原生端顶点", "",
        f"在 J08 的 Front 起端接入一段直线，关闭 Join 简化，形成总长 {r['M5']['input_length']:.6f} mm 的两段线。读取到两个线端顶点与一个 NotWireBoundaryMonoDimFeatVertex 内部顶点。复用 I1 逐项拾取且已清空选择的 Join、Front_A、线端顶点对象，经过 ConnectSession 和桥接宏，完整求解并写入。保存、重开后核对原线长度和三个顶点，再独立量测、回导蓝线。结果见下表。",
        "",
        "## 实车与解析件量化结果",
        "",
        "距离与半径单位为 mm。M1–M3 与 M5 以保存后重开、独立回读的结果为准。M4 唇边行仅显示被拦截的数值候选，未生成任何几何。最大值取原线到蓝线及反向两者较大值。Y 与 Z 为垂足残差分量的绝对最大值。",
        "",
        "|用例|阶次 × 段|最大 / RMS|原→新 / 新→原|Y / Z|XY / ZX 最小半径|XY / ZX 反弯|XY / ZX 极值|求解秒|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for case in CASES:
        t = r[case]
        d = t.get("audit",t)["deviation"]
        a,b = [t["audit"]["projections"][key] if "audit" in t else t["after"][key] for key in ("XY","ZX")]
        lines.append(f"|{case}|{t['degree']} × 1|{d['max_mm']:.6f} / {d['rms_mm']:.6f}|{d['forward']:.6f} / {d['backward']:.6f}|{d['y_mm']:.6f} / {d['z_mm']:.6f}|{a['min_radius']:.2f} / {b['min_radius']:.2f}|{a['reversals']} / {b['reversals']}|{a['extrema']} / {b['extrema']}|{t['seconds']:.2f}|")
    lines += ["","### 阶次选择与预览值","",
              "下表为引擎搜索值。自动模式按 0.05 mm 与 10% 的偏好规则选择，所选值可略高于另一个可行阶次。固定阶次时仅搜索指定阶次。独立复测的采样密度更高，读数见上表。","",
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
        f"- V0 以 CATSTART 和 RunAsInvoker 创建独立可见会话，临时 Moniker 交接，新 PID 为 {r['pid']}。启动时为空会话，核对 B33 SP4 后才打开副本，结束时已退出。驱动总超时 650 秒，单次引擎等待 85 秒。",
        f"- 解压运行路径为 `{v['self_check']['engine']}`。PATH 仅含 `{v['path']}`，剥离 Python、Anaconda、虚拟环境与 Tcl/Tk 环境变量。自检、两个脚本的 Probe、ResolveLaunchCommand 和全部无头用例均从该 ZIP 解压目录运行。未用系统 Python 代替引擎。外部机验驱动使用 Python。两宏 CP936 无损往返、无 BOM、CRLF、首行与版本通过，脚本与 EXE 均核对了源码或构建目录和解压副本哈希。",
        "- 两份基准件均由 B33 SP4 制作、保存和打开，设为只读。每轮只打开临时副本。本轮对桌面原件仅做只读哈希核对，原作者保存版本未确认。初始几何均无 F94 结果集。",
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
        "从原端点至 A 获取 141 个等弧长测点，保留侧另取 A 和 64 个局部加密点，最多覆盖 110 mm。用锚定的加权六次多项式与多窗口交叉校验估计微分，拟合残差要求低于 0.001 mm。共享单调 X 的 5 或 6 阶控制多边形以链式法则锁定 A 处三阶导数。先按 X 分布解耦扫搜，再联合微调，最终双向点到折线复核。401 点之外还评估曲率和变化率驻点。求解秒数仅包含引擎数值计算，不含 CATIA 文档操作、采样与导入。",
        "",
        "独立审计从保存件回读蓝线 161 个测点、保留 Split 91 个测点和原线 601 个测点。以回导控制点的 4001 点投影复核硬约束，另对保留侧做七次拟合。远端裁剪顶点可能偏离支撑线一个建模公差，故拟合排除远离 A 的最后一个顶点，保留 A。三维偏差按 3201 点折线复算，和预览用的 1601 点 Hermite 重采样值有离散差异。G3 的数学锁定对象是保留侧拟合微分，实际数值见回读表。极短局部波动可能落在原线采样间隔内，离散多起点搜索不构成全局最优证明。",
        "",
        "B33 直接对蓝线做曲率延伸会在无界支撑上增加外部节点。交付版仅当开启检查线时，在隐藏集中从同一 STEP 独立导入延伸支撑，蓝线回导仍按完整支撑仅含两个节点验收。临时采样会使用系统剪贴板。原生宏加载、会话传递与无头几何路径已测。本轮 I2 已实测第一步 Esc，I3 已实测标题栏关闭。连续三次真实鼠标拾取、第 2、3 步 Esc、面板缩放、预览及写入按钮、人工保存决定仍需人工检查。",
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
        lines+=["",f"![{name}曲率对比](机验截图/{case}_comb.png)"]
    lines+=["","## SHA-256 校验","",
            "输入、打包交付件及机验文件均绑定本轮实测。解压副本经逐项比对。截图与各输出文件的完整校验值另见机验数据。",
            "","|文件|SHA-256|","|---|---|"]
    sources = {x.name:sha(x) for x in (ROOT/"源码/F94_FairingEngine.py", HERE/"f94_machine.py",HERE/"f94_report.py")}
    for key,h in {**r['inputs'],**v["hashes"],**sources,"F94_v0.2_免安装.zip":v["zip_sha256"]}.items():
        lines.append(f"|`{key}`|`{h}`|")
    (HERE/"自动验证.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    archive(Path(sys.argv[1]))

