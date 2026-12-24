# F55 装配体双版本 BOM 与 3D 几何差异对比着色

## F55_AssemblyDiffColor.CATScript

设计变更评审时，先确定旧版基线和新版目标。宏会把两版多级装配拆成叶子实例，按同一根坐标系比较数量、版本、几何指标和位姿，在新场景标出差异，并导出可筛选的评审表。

| 项目 | 使用说明 |
| --- | --- |
| 版本与入口 | v0.1 · [单文件源码](源码/F55_AssemblyDiffColor.CATScript) · 宏菜单运行 `CATMain` |
| 适用对象 | 两个有完整链接、能加载设计模式的 CATProduct。零件为 CATPart。两版须使用一致的装配坐标基准 |
| 运行环境 | Windows，CATIA V5 有界面会话、3D 查看器、Product Structure 和 Analyze。已在 V5-6R2023 B33 SP4 上机验。脚本使用系统的 FileSystemObject、Scripting.Dictionary 与 ADODB.Stream |
| 报告 | 可用时新建独立 Excel COM 实例写入 xlsx。Excel 不可用时写入 HTML。两种方式都提供 UTF-8 BOM CSV |
| 部署 | 采用单文件 CATScript，便于宏菜单与工具栏直接绑定。工程师运行宏无需 Python、pycatia 或额外公共脚本 |
| 快速核查 | [着色场景](验收记录/机验产物/F55_Compare_F55_Asm_RevA_vs_F55_Asm_RevB.CATProduct) · [Excel 样本](验收记录/机验产物/M2.xlsx) · [自动验证](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md) |

### 首次添加宏库

1. 在 CATIA 打开 **工具 → 宏 → 宏**（Alt+F8），点击 **宏库**，将类型设为 **目录**。
2. 添加此项目的 [源码目录](源码/)，选中 `F55_AssemblyDiffColor.CATScript` 并运行。需要固定按钮时，在 **工具 → 自定义 → 命令 → 宏** 中选取同一文件。
3. 保持 3D 窗口可见，确认所有外部零件能解析。在验证样件上操作时，把 [测试样件](测试样件/) 内 **全部 13 个文件** 复制到一个独立的可写目录。请勿直接在只读基准目录写报告。

### 模式 A · 已打开装配

1. 打开副本中的 [F55_Asm_RevA.CATProduct](测试样件/F55_Asm_RevA.CATProduct) 和 [F55_Asm_RevB.CATProduct](测试样件/F55_Asm_RevB.CATProduct)。无需在结构树预选对象。
2. 运行宏。装配列表包含已加载的子装配，已生成的 `F55_Compare_` 场景会被排除。按列表核对两个**根装配**编号，在“输入旧版,新版编号”处输入例如 `1,2`。若先打开 B，请按名称选择，必要时输入 `2,1`。换序后增删方向和有符号差值也会反转。
3. 输入匹配策略 `SMART`，保留容差 `0.0001,0.01,0.1`、着色方案 `1`，指定一个已存在且可写的输出根目录，例如 `D:\Review`。输出默认在新版装配所在目录，新版未保存时默认系统临时目录并有提示。
4. 核对“只读预览”中的新旧来源、容差、着色和路径。点 **确定** 开始比对。任一输入框取消、留空或在预览点 **取消**，都不会创建目录、打开磁盘装配或生成场景。

### 模式 B · 磁盘双路径

列表输入 `PATH` 可切换到磁盘路径。可用装配不足两个时直接进入该模式。依次填入旧、新绝对路径，不带引号，例如：

```text
D:\Review\DirOld\F55_Asm.CATProduct
D:\Review\DirNew\F55_Asm.CATProduct
```

然后按模式 A 的步骤 3、4 操作。两个版本可以同名，但必须是不同文件。已有同名文件跨目录时，建议先保存工作并关闭这两套待比对装配及旧对比场景，让宏分阶段加载，避免 CATIA 复用会话中的同名引用。已打开的用户文档不会由宏关闭。若 CATIA 已把链接解析到错误文档，请先在 **文件 → 桌面** 中核对并纠正。

宏先记录旧版原始视图、叶子属性和位姿，对新版目录内的同名冲突件用 `NewFrom` 和 `SaveAs` 建立独立缓存，关闭本次临时打开的旧版，再加载新版。对于不同文件共用同一件号的旧版虚影，模式 A 和 B 都可能生成 `scene_cache\OLD_*.CATPart`。为使新旧几何能同时插入，只有缓存副本的内部件号增加 `OLD_序号_` 前缀，明细仍记录原件号。需要隔离的旧件必须先保存。

### 参数与判定

| 输入 | 规则 |
| --- | --- |
| `SMART` | 优先配对相对父路径、件号、实例名完全相同的对象。剩余同件号按全局质心距离从近到远贪心配对。缺失质心时使用平移原点，平局按实例名及遍历顺序 |
| `PATH` | 仅用上述三个字段精确配对。改名或换层级可能拆成一删一增。此处是匹配策略，和来源选择中的 `PATH` 含义不同 |
| `PARTNUMBER` | 跳过精确路径匹配，直接在同件号内按空间距离配对 |
| 三项容差 | 英文逗号分隔，依次为质量 kg、体积 cm³、质心与平移距离 mm，均须非负。表面积固定 0.1 cm²，旋转固定 0.05° |
| 变更原因 | 版本不同、质量/体积/表面积任一差值超过容差、质心偏移超限、平移或旋转超限、相对父路径不同，满足其一即变更。可同时显示多项原因 |
| 边界 | 忽略根装配名，名称与描述用于评审。没有实体的零件保留 BOM 行，物理量为 0、质心为 N/A。空子装配不计为零件 |

整机质心按有效质心和质量加权。质量取自 CATIA 当前材料或默认密度。比较依赖质量、体积、表面积、质心与变换矩阵，相同指标下的局部形状差异可能漏检。两版根坐标系不同会造成整体位姿偏移。多个相近同件号的自动配对请结合路径复核。

### 读图与样件预期

| 组名 | 模式 1 的显示 | 样件预期 |
| --- | --- | --- |
| `01_Added_Green` | 绿，新版 | NewModule、Bolt_M6.3 |
| `02_Deleted_Red` | 红，旧版 | OldClip |
| `03_Changed_Yellow` | 黄，新版 | Housing 加高 20 mm、SensorBracket 沿 +Y 移动 45 mm、TopCover 升版 |
| `04_Unchanged_Gray` | 灰，透明度属性值 90/255 | BaseFrame、Bolt_M6.1、Bolt_M6.2 |
| `05_Changed_OldGhost` | 淡蓝紫，属性值 65/255，默认隐藏 | 3 个变更件的旧版位置，不重复计入 BOM |

模式 `2` 直接显示旧版虚影，适于核查位移。完全重合的旧表面可能被新件遮住，可暂时隐藏黄色组。模式 `3` 保留未变更件的原色，设为不透明，虚影默认隐藏。模式 1 和 3 对虚影组和组内实例都设了隐藏，手动查看时需同时显示组和对应实例。

默认示例为 **新增 2、删除 1、变更 3、未变更 3**。Housing 体积从 240 增至 336 cm³，质心上移 10 mm。螺栓件号汇总从 2 增至 3。把距离容差调至 `50` 后，SensorBracket 归入未变更。

![等轴测效果](验收记录/机验截图/compare_colored_iso.jpg)

### 查看、保存与转交

- 当前活动文档是未保存的 `F55_Compare_<旧版>_vs_<新版>.CATProduct`。宏不会保存、改色或改写源装配及原零件。请按需 **文件 → 另存为**，并保留原关联件及本次输出下的 `scene_cache`。跨机移交可用 CATIA 的发送到目录功能打包依赖。直接查看机验样本时，请保留 [机验产物](验收记录/机验产物/) 内全部 CATPart 与 CATProduct 在同一目录。
- 每次输出位于 `F55_AssemblyDiff_<旧版>_vs_<新版>_<YYYYMMDD_HHMMSS>\`。工作簿 `Assembly_Diff_Report_<时间戳>.xlsx` 的“评审汇总”含总量、质心、分类图例和 4 张内嵌原图。“BOM差异明细”按删除、新增、变更、未变更排序，可筛选并填评审备注。“件号BOM汇总”合并同件号数量、版本、单件平均质量和总质量。
- [实例 CSV](验收记录/机验产物/bom_diff_raw.csv) 和 [件号 CSV](验收记录/机验产物/bom_rollup_raw.csv) 与报告同目录。有符号差值按新版减旧版计算，百分比数值 `40` 表示 40%，旧值为 0 时记 `N/A`。位移与旋转列为非负幅值。全局矩阵按三个轴向量和 XYZ 平移共 12 项排列。
- HTML 降级报告须和 `images\` 一起保留。机验工作簿和 CSV 中的源路径是当轮隔离副本路径，临时目录在测试后清除。复核几何请使用上方留存的场景链接。

### 无弹窗批处理

用 `CATIA.SystemService.ExecuteScript` 直接调用 `ProbeVersion()` 返回 `v0.1`。`RunAssemblyDiff(oldSource, newSource, matchMode, massTolKg, volTolCm3, distTolMm, colorMode, outputRoot)` 与交互流程共用同一比较逻辑，无输入或确认框，调用方应事先确认来源与输出目录。以下示例在已打开 A/B 副本的 Windows 会话中使用 Python 和 pywin32：

```python
from pathlib import Path
import win32com.client

catia = win32com.client.GetActiveObject("CATIA.Application")
macro = Path(r"E:\CATIA Developent\02_功能项目\F55_装配体双版本BOM与3D几何差异对比着色\源码\F55_AssemblyDiffColor.CATScript")
run = catia.SystemService.ExecuteScript
print(run(str(macro.parent), 1, macro.name, "ProbeVersion", ()))
args = ("DOC:F55_Asm_RevA.CATProduct", "DOC:F55_Asm_RevB.CATProduct",
        "SMART", 0.0001, 0.01, 0.1, 1, r"D:\Review")
print(run(str(macro.parent), 1, macro.name, "RunAssemblyDiff", args))
```

磁盘模式把前两项替换为两个绝对路径。成功返回 `OK|added=…|deleted=…|changed=…|unchanged=…|oldMass=…|newMass=…|dMass=…|dCog=…|scene=…|report=…|csv=…`。失败返回 `ERR|code=…|msg=…`，先检查来源、同源、模式、容差、可写目录，再检查装配链接、空装配、视图和报告写入。失败时请保留原文档供检查。不要为清理对比结果而放弃其他未保存的编辑。

