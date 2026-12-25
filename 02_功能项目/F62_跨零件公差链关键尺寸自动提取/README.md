# F62 跨零件公差链关键尺寸自动提取 v0.1

适用于 CATIA V5 的结构工程师。打开 CATProduct，指定间隙两端的零件，程序从启用的装配约束寻找最短配合路径，用 SPA 量出两端真实最小距离，再与组成环代数和核对。单 CATPart 可按参数序列分析。输出带公式和贡献度图表的 Excel、可选 JSON 及独立 CATPart。工具不保存或改写输入文档。

## 首次使用

1. Windows x64 上把免安装 ZIP **完整解压**到可写目录。两份宏、README.md 及 `runtime\F62_Engine\` 必须同级，保留 EXE 旁的 `_internal`。无须另装 Python、Anaconda、pycatia 或 Excel。需要运行可见 CATIA、已加载的设计模式零件和 SPA 测量权限。FTA 仅在可读时参与。以同一用户和权限级别操作，建议只开一个 CATIA 会话。
2. 打开装配或零件的工作副本。按 Alt+F8，选择“宏库”，类型选“目录”，添加解压根目录。开发环境添加项目的 `源码`。选择 `F62_StartPython.CATScript` 运行，勿直接运行桥接宏。
3. 若 CATIA 默认库列表没有该目录，首次手选解压包中的 `runtime\F62_Engine\F62_Engine.exe`。也可在启动 CATIA 前设置 `F62_HOME` 为解压根目录。若已设置 `F62_ENGINE_EXE`，换包时先核对该值。
4. 初次试用建议用下方轴向样件，在终端选 a，依次填 `GearHub.1`、`EndCap.1`、`-`、`1d`、`X`、`4.3`、`4.9`、`-`、`y`。检查 5 环、4.500 mm 间隙及 WC 不合格的结果。看到“导出 Excel 分析报告？[y/N]”再输入 y 和新建 xlsx 全路径。可视化件与报告同名。N、直接回车、未知菜单项或 EOF 均取消，分析临时文件自动清理。已生成文件不覆盖，写入前检查各目录和扩展名。若后续生成可视化件失败，先前写出的报告仍可用。
5. 结果件保留在 CATIA，核对后自行关闭或另存。源装配不需要保存。菜单挂库、首次手选及确认和取消可按以上步骤人工复核。

## F62_StartPython.CATScript

v0.1，交互入口 `CATMain`，只接受 PartDocument 或 ProductDocument。以非阻塞方式启动 `--from-catia --bridge-dir "宏目录"`。无弹窗接口有 `Probe(unused)`、`ResolveLaunchCommand(overrideDir,False)` 和 `LaunchF62(overrideDir,extraArgs)`。解析返回 `OK|exe|命令`、`OK|python|命令` 或 `ERROR|原因`。

宏目录 D 取显式覆盖、F62_HOME、F62_PROJECT_DIR、CATSysMacrosSettingCtrl 或备用 CATScriptMacrosSettingCtrl 默认库，最后由指定或记忆引擎反查桥接所在目录。支持项目根下的“源码”。P、G 分别为父、祖父目录。查找顺序如下。

1. F62_ENGINE_EXE。
2. 先 D 后 P，依次试 `runtime\F62_Engine\F62_Engine.exe`、`F62_Engine\F62_Engine.exe`、`F62_Engine.exe`。
3. `%LOCALAPPDATA%\CATIA_F62\runtime_path.txt`。只有上面均未命中时才使用旧记忆。
4. D、P 内的 `python\python.exe` 和 `runtime\python\python.exe`，再试 D、P、G 的 `_runtime\F62_Engine\F62_Engine.exe` 与 `_runtime\python\python.exe`。
5. D、P 的 `.venv\Scripts\python.exe` 及 PATH 中真实 python.exe，跳过 WindowsApps。所有解释器备选均要求宏目录含同版 Python 源文件。
6. 仅允许交互时弹一次文件选择框。选中有效引擎后记忆，取消返回 `ERROR|Cancelled`。

## F62_CatiaBridge.CATScript

v0.1，无交互的 CATIA 内部接口。由引擎通过 SystemService.ExecuteScript 调用。Probe 返回版本、Release、SP。ProbeUnits 对活动文档导出含原始单位的快照。InspectDocument 逐层写入根起算路径、矩阵、可见性、配合和每份引用零件的参数及 FTA。ReadSelection 读取已有选择。MeasureGeometry 处理点、直线、轴、平面、指定面和最近点。BuildVisualizationPart 创建独立结果。CaptureView 激活窗口后按等轴测或 front 取景，B33 使用原生无损 BMP 再以 Windows WIA 转 PNG。传输采用 UTF-8 TSV，浮点按小数点编码。

B33 的 Length.Value 及 SPA 长度为 mm，Length 和装配偏置的偏差以 m 返回，乘 1000。Angle.Value 为度，偏差按弧度换算。RealParam 原值无量纲。FTA 数值型线性标注的七元组第 5、6 项按 mm 读取。无许可、无标注或读取失败写入 Trace。存在预选时保留原选择，可见性无法独立查询时记 unknown。装配约束启用状态取 IsInactive 的反值。坐标按局部 X、Y、Z 三根基向量和原点排列，逐层合成。

## F62_ToleranceStackup.py 与 F62_Engine.exe

v0.1，Python 负责搜索、统计、输出和终端交互。源码使用 Python 3.12 x64、pywin32、numpy、scipy 和 openpyxl。免安装包只需运行 runtime 下的 EXE。所有 --doc 指定的文档均须已打开。

| 参数 | 用法 |
|---|---|
| --self-check | 输出严格 JSON，不连接 CATIA |
| --from-catia | 显示候选和配合，选择 a 自动、c 配置或 s 树预选。s 按顺序选参数，逐环指定正负和封闭端特征 |
| --doc | CATIA 文档名，省略取活动文档 |
| --chain-config | UTF-8 JSON，给定 links 或给自动链补充几何端点 |
| --auto-chain | 以 BFS 取启用配合最短路径。路径外零件不参与。端点可取首尾预选 |
| --start-part / --end-part | 完整路径或唯一的实例名、零件号。重复实例必须用路径 |
| --mode | 1d 默认要求同轴，3d 计算三分量和仿真 |
| --direction | auto 从最近点推断正间隙方向，或 X、Y、Z、dx,dy,dz。零间隙指定轴 |
| --general-tol | iso2768-f、iso2768-m（默认）、iso2768-c、none |
| --lsl / --usl | mm，任一可留空。不设规格时不判定能力 |
| --cpk | 各环默认过程能力 1，必须大于 0 |
| --mc-samples / --mc-seed | 默认 50000 次，种子 2026062 |
| --template | 外部 xlsx，例如样件封面。保留其他工作表，重建同名 F62 分析表。先备份含特殊绘图、切片器或扩展对象的模板，openpyxl 未必能无损往返 |
| --output / --json-out | 分别指定新的 .xlsx 和 .json 文件，不指定则仅输出摘要 |
| --viz-part-out | 新 .CATPart 路径。1D 采用平行错层尺寸线与灰色界线，3D 给出空间矢量和横向辅助线。蓝增橙减，闭环校验正常且 WC 未失败为绿，否则红 |
| --bridge-dir | 宏目录。默认从发布根或源码目录查找 |
| --yes | 无弹窗 CLI 写盘确认，未提供时只可预览 |

### 可复现实例

在项目根执行以下 PowerShell。先将整个测试样件目录复制到临时目录，打开对应副本并核对链接。将下例的配置和模板路径改为副本位置。免安装包不含基准样件，可使用相同参数指定自己的数据。

```powershell
$exe = ".\runtime\F62_Engine\F62_Engine.exe"
& $exe --self-check
& $exe --doc F62_1D_AxialStackup.CATProduct --auto-chain --start-part GearHub.1 --end-part EndCap.1 --direction X --lsl 4.3 --usl 4.9 --output axial.xlsx --viz-part-out axial.CATPart --yes
& $exe --doc F62_3D_AngledBracketAsm.CATProduct --auto-chain --chain-config .\测试样件\F62_3D.json --mode 3d --direction Z --lsl 4.7 --usl 5.3 --template .\测试样件\F62_CustomTemplate_Sample.xlsx --output arm.xlsx --json-out arm.json --yes
& $exe --doc F62_SinglePart_StepBlock.CATPart --chain-config .\测试样件\F62_Single.json --general-tol iso2768-m --output steps.xlsx --yes
```

自动链未指定 links 时，从两端的 Gap 特征沿各约束的具名接触面依次测量同件跨度，按数值匹配尺寸，优先唯一带偏差的参数。偏置作为独立一环。多个候选、分支有多条等长路径、非具名拓扑面或复杂多轴设计，请核对 Trace 并明确填写配置。BFS 取首条最短路径，不能据此推断设计意图。非零约束状态会记录告警，请先解决装配异常。

配置的 gap 为两个 `[实例,特征名]`，特征支持 `ref:` 加 Part 内部 Reference 名。links 每项给出 part、name（完整参数路径或唯一简名）、可选 id、axis（局部 X/Y/Z 或数组）、world（true 指世界轴）、sign（±1）、cpk。constraint 指定配合名，measure 采用与 gap 相同的结构，inspect 可附加单点、平面或轴探针。按参数、FTA、装配尺寸、SPA 匹配，方向缺省时有测量则采用最近点向量，否则用分析轴。角度需明确 radius_mm 并按弧长线性化，无量纲实数需 mm_per_unit。轴向和参与尺寸必须由工程师核对，3D 为固定方向的独立长度传播，不模拟接触重分配或姿态漂移。

### 报告解读

- **公差链总览_Summary** 的 B5、B6 为规格限，B7:B11 对比 SPA 实测与代数闭合，误差上限 0.010 mm。B12:B26 为 WC、RSS 和 1.5 倍修正 RSS 的上下限及判定。B27:B34 为 Cp、Z、Cpk、尾概率、良率和 PPM。柱状图按 RSS 方差占比动态降序。
- **组成环明细_Stackup** 共 22 列。A:H 追踪来源及方向，I:L 为灵敏度及尺寸偏差，M:O 为中值、半公差与过程能力，P:U 为名义、中值、极值、方差贡献及两种占比，V 为配合。α 是世界方向与分析轴点积。WC 半宽累加 |α|T，RSS 半宽取 (αT/Cpk_i)² 之和的平方根。中值偏移参与上下界和能力计算。蓝图上未标注的 0/0 按 ISO 2768-1:1989 表 1 处理，限普通线性尺寸，排除倒角、圆角及角度。小于 0.5 mm、超表或 none 保留零并告警。琥珀行需工程师确认。
- **装配配合与提取日志_Trace** 留存矩阵、引用、启用状态、参数原值、换算、FTA、SPA 最近点和告警。
- **3D矢量与蒙特卡洛_3D_MC** 仅 3D 模式生成。给出 X/Y/Z 分量、投影、欧氏长度、径向长度的统计及各 20 个区间频数。三者以同一对规格限作数值对照，工程判定使用投影。原始日志和仿真是生成时快照，改变输入后重新运行引擎。明细与总览公式可在 Excel 重算。

### 重建与项目资料

```powershell
py -3.12-64 -m venv .venv
powershell -NoProfile -ExecutionPolicy Bypass -File .\打包构建\build_runtime.ps1 -Clean
.\.venv\Scripts\python.exe -B .\打包构建\portable_zip.py
```

以下链接在开发项目内可用。免安装整包只提供运行文件及本说明。

- [轴向装配](测试样件/F62_1D_AxialStackup.CATProduct)、[配置](测试样件/F62_1D.json)、[壳体](测试样件/F62_Housing.CATPart)、[垫圈](测试样件/F62_Spacer.CATPart)、[轮毂](测试样件/F62_GearHub.CATPart)、[端盖](测试样件/F62_EndCap.CATPart)、[支架](测试样件/F62_UnrelatedBracket.CATPart)、[轴向报告](验收记录/机验产物/F62_v01_1D_AxialStackup_Report.xlsx)
- [倾斜装配](测试样件/F62_3D_AngledBracketAsm.CATProduct)、[配置](测试样件/F62_3D.json)、[基座](测试样件/F62_BaseBlock.CATPart)、[斜臂](测试样件/F62_InclinedArm.CATPart)、[限位](测试样件/F62_SensorStop.CATPart)、[空间报告](验收记录/机验产物/F62_v01_3D_AngledBracket_Report.xlsx)
- [阶梯件](测试样件/F62_SinglePart_StepBlock.CATPart)、[配置](测试样件/F62_Single.json)、[阶梯报告](验收记录/机验产物/F62_v01_SinglePart_Report.xlsx)、[企业模板](测试样件/F62_CustomTemplate_Sample.xlsx)
- [自动验证](验收记录/自动验证.md)、[哈希清单](验收记录/SHA256.txt)、[样件生成](验收记录/复验/build_benchmarks.py)、[复验程序](验收记录/复验/verify.py)
