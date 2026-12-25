# F33 基于标准的塑料件公差自动标注 · v0.1

在 CATIA V5 传统 Drafting 工程图中，按选定标准、材料建议等级和尺寸颜色预览对称偏差，确认后批量写入。工程师负责确认标准、等级、分模关系和图纸留白。**宏不会保存图纸。** 应用后请逐项核对，再保存或另存。放弃关闭会同时丢失本文档中其他未保存编辑。

## 安装与试用

1. 使用 CATIA V5-6R2023 B33 SP4 和随附的 VBA 7.1、MSForms 2.0。读取企标和输出文件用 Windows Scripting、ADODB.Stream。使用宏无需安装 Python 或 .NET。多项设置要在同一面板核对，故交付单文件 VBA 工程。
2. 在 CATIA 中按 Alt+F8 或打开「工具 → 宏 → 宏」，进入「宏库」，选择「VBA 项目」，用「添加现有库」加载 `F33_PlasticToleranceAnnotator.catvba`。开发目录中该文件位于 `源码`，发布目录中与本说明同级。保留文件名和入口可继续使用工具栏绑定。按单位安全规范启用可信宏。
3. 试用时将 [零件](../../02_功能项目/F33_基于标准的塑料件公差自动标注/测试样件/F33_PlasticBracket_Sample.CATPart) 与 [两页工程图](../../02_功能项目/F33_基于标准的塑料件公差自动标注/测试样件/F33_PlasticBracket_Sample.CATDrawing) 一起复制到独立目录，只解除副本的只读属性。先开零件，再开图，核对两个生成视图的链接均指向副本。不要与其他同名样件同时打开。
4. 在模块 `F33_TolCore` 中运行 `CATMain`。只处理传统 `DrawingDocument`。无文档、CATPart、CATProduct 及 2D Layout for 3D Design 均不适用。

## CATMain

选 ISO 20457:2018，选 PA66-GF 所在材料族，确认推荐等级为 TG6。选「全部图纸页」，保留「保护已有公差」和「写入/更新图纸公差总注」，其余复选框不勾。默认样式 TOL_NUM2，圆整选「精确标准值」。要随同导出明细，请在预览前勾选「导出 CSV 审核清单」。

点击「只读预览」。样件应显示 `targets=10 | W=7 | NW=3 | skipped=8`。核对命中数、跳过原因和样例。450 mm 在这张表之外。修改选项后需要重新预览。点击「确认应用公差」，如有需要选定 CSV 文件，再在确认框中选择「是」。选择「否」、取消文件选择或「关闭/取消」均不执行该次写入。关闭面板不会撤销之前已经确认的操作。

| 位置 | 输入及预期值，单位 mm |
|---|---|
| Sheet.1 正视图 | 0.8 ±0.05、2.5 ±0.07、15 ±0.22、45 ±0.31、120 ±0.57、Ø12 ±0.22、蓝色 60 ±0.57 |
| Sheet.1 俯视图 | 蓝色 25 ±0.31 |
| Sheet.2 | 200 ±0.93、蓝色 300 ±1.15，450 跳过 |
| 对照 | 绿色 35、方框 50、括号 18、40 ±0.05、45°、R3、倒角和背景 30 均保持原状 |

### 范围、颜色和保护

启动前先选尺寸，面板默认使用「预选尺寸」，否则默认「当前图纸页」。可改用当前视图或全部图纸页。预选按首次出现顺序去重，非尺寸不参与。每页第 2 个视图为背景，任何范围均排除它。空选区或仅选背景尺寸会提示 `EMPTY_SELECTION`。活动视图为背景且选择当前视图时提示 `BACKGROUND_VIEW_FORBIDDEN`。

线性和直径默认参与，半径和圆角需勾选。角度、倒角、斜率与未知类型排除。其余按以下顺序保护。

| 预览或 CSV 原因 | 处理 |
|---|---|
| SKIP_PRESERVED_GREEN | 纯绿 RGB(0,255,0) 保持原色和公差 |
| SKIP_BASIC_FRAME | ValueFrame 非零，包含基本尺寸框 |
| SKIP_REFERENCE | 尺寸前后缀出现半角或全角圆括号 |
| SKIP_EXISTING_TOL | 已有显式公差。取消保护后可覆盖，前三项仍生效 |
| SKIP_RADIUS_EXCLUDED、SKIP_NON_LINEAR | 未选半径，或类型不适用 |
| SKIP_OUT_OF_RANGE | 无适用分段或命中 NA，不写零 |

支持分模的标准把纯蓝 RGB(0,0,255) 识别为 NW，其余合格尺寸为 W。采用对象真实颜色。勾选重置黑色后，已处理蓝标会失去 NW 标识，下一次按 W 判断。宏不推断分型面，不识别工程师另用文字模拟的公差。公称值取自真实几何值，使用替代显示值的尺寸须人工复核。

### 标准、样式和总注

- ISO20457 采用本项目确认的 13 段表，0 < L ≤ 400，W 和 NW 分列。PEEK / PPSU / PEI 推荐 TG4，PC / PC+ABS / ABS / PMMA / PS 推荐 TG5，PA66-GF / PBT-GF / POM / PA6 推荐 TG6，PP / PP+TD / PE / TPE 推荐 TG7，大件、滚塑或非配合外观件推荐 TG8。推荐可手工改选。
- GBT1804 采用 GB/T 1804-2000 线性尺寸 8 段表，0.5 ≤ L ≤ 4000，支持 f、m、c、v，默认 m。蓝色也按 W 列计算。v 的首段和 f 的末段为 NA。样件选 m 时 0.8 得 ±0.1，450 得 ±0.8。此处按任务确认的统一尺寸规则计算。用于生产前应按图纸引用版本、企业批准的标准原文及尺寸类别复核适用性。
- 默认 TOL_NUM2，另可选 ANS_NUM2、DIN_NUM2、TOL_1.0。实际字形、字高和显示位数受图纸标准控制。默认保留表值。选 0.05 或 0.01 mm 时使用 VBA Round 的半数取偶规则，结果为 0 时保留原正值。为消除 CATIA 几何计算尾差，公称值在比较分段前保留 9 位小数。
- 总注仅写入当前图纸页主视图。首次放在左下方约 (19,20) mm 的预留区，更新同名 `F33_GeneralTolNote` 时保留位置。真实图框不同，应用前检查留白，如有冲突请取消勾选或调整已有总注位置。局部应用时注意总注是否适用于整张图。重置黑色时也请复核总注中的蓝标说明。
- CSV 使用 UTF-8 BOM，包含页、视图、名称、类型、公称值、W/NW、新旧公差、颜色、动作及原因。背景不列入。角度行只作排除记录，CATIA 原始角度值为弧度。请选择已有目录中的 .csv 文件。无弹窗调用会覆盖同名输出文件。

### MarkSelectedAsNW

预选尺寸后从宏菜单运行，或在面板点「选区标蓝(NW)」。核对数量后确认将合格选区标为纯蓝。只变更颜色，不写公差。支持线性、直径和半径。标记是显式改色操作，会替换选中尺寸的原色。取消则不改色。

### MarkSelectedAsPreserved

预选关键尺寸后运行，或点「选区标绿(保护)」。确认后设为纯绿，后续应用和清除都会跳过。需解除保护时可手动改回黑色，或通过 `MarkDimensionsSilent("DEFAULT")` 显式恢复黑色。

### 清除与异常处理

「清除一般公差」先显示范围和数量。**确认后会清除范围内合格尺寸的全部显式公差，包括手工输入的配合公差。** CATIA 不提供公差来源标志。建议先预选目标，检查半径及重置黑色选项。绿色、基本、参考、角度和背景保持原样。总注需另行复核。

写入异常时宏中止并逆序恢复，`modified` 记录已尝试的尺寸数，`restored` 为回读确认恢复数，`failed` 为出错点，`pending` 为未处理清单，`originals` 为原始快照。若 `check` 非空或恢复数不足，请保持文档打开，逐项核查，勿直接覆盖原图。即使回读恢复一致，CATIA 也可能将文档标为已编辑。

## 自定义企标

用「导出企标模板」生成 UTF-8 无 BOM 的 INI，或参考 [企标示例](../../02_功能项目/F33_基于标准的塑料件公差自动标注/测试样件/F33_EnterpriseCustom_Demo.ini)。示例数据仅供测试。将核准文件命名为 `F33_CustomStandards.ini` 放在宏库旁，点「重新加载企标」。也可在启动 CATIA 前将环境变量 `F33_STD_CONFIG` 设置为完整路径。无弹窗入口的显式路径优先，其次为环境变量，最后才查宏工程目录。无法确定工程路径时跳过同目录查找。

```ini
[Standard.Q_DEMO]
Name=演示用单等级
Description=仅作格式说明
MoldSplit=False
DefaultGrade=G1
MinNominal=0
Grades=G1
NotePrefix=示例企标
[Materials.Q_DEMO]
壳体=G1
[Table.Q_DEMO.W.G1]
3=0.05
6=0.08
400=1.25
1000=NA
```

支持 UTF-8、UTF-8 BOM 和 GBK。每项使用半角等号和小数点。多个等级用逗号分隔。区间含上限，取不小于公称值的最小上限。启用 MoldSplit 时每个等级都需 W 和 NW 两节。正数下限含本数，0 不参与。NA 明确占位。重复上限、非法数字、非正公差等坏行会告警并跳过，分段覆盖可能随之变化，务必修正后再生产使用。缺少必需表的标准会被跳过，企标不能替换内置编号。

## 无弹窗入口与开发复验

所有入口均在 `F33_TolCore` 中。交互宏与无弹窗入口分离，无弹窗函数不请求用户确认。自动化写入前应先预览并核实参数。返回字符串以 `OK|` 或 `ERR|code=` 开头，版本探针直接返回 `v0.1`。

| 函数 | 用途和调用参数，按顺序 |
|---|---|
| ProbeVersion() | 回读宏版本 |
| LoadStandardsSilent(customConfigPath) | 返回标准、等级、配置编码和告警 |
| PreviewTolerancesSilent | stdId, gradeId, scopeMode, includeRadius, overwriteExisting, tolStyle, roundMode, resetColor, addNote, customConfigPath |
| ApplyTolerancesSilent | 同预览，在 customConfigPath 前插入 csvOutputPath。空串不输出 CSV |
| ClearTolerancesSilent(scopeMode, includeRadius, resetColor) | 清除适用尺寸的公差 |
| MarkDimensionsSilent(markType) | 预选标记，NW 蓝、PRESERVE 绿、DEFAULT 黑 |
| ExportStandardTemplateSilent(outputPath) | 写入带中文注释的 .ini，覆盖同名文件 |
| VerifyFormBuildSilent(customConfigPath) | 建立并卸载隐藏窗体，核对控件与联动。配合样件使用 |

范围输入 SELECTION、ACTIVE_VIEW、ACTIVE_SHEET、ALL_SHEETS，圆整输入 NONE、0.05、0.01 字符串。overwriteExisting 为 False 对应勾选保护。示例只读调用如下。

```vb
args = Array("ISO20457", "TG6", "ALL_SHEETS", False, False, "TOL_NUM2", "NONE", False, True, "")
result = CATIA.SystemService.ExecuteScript(libPath, 2, "F33_TolCore", "PreviewTolerancesSilent", args)
```

使用 Windows x64、Python 3.12、pywin32 和 Pillow 进行开发复验。从功能项目目录运行下列命令。第一条重新生成宏，会改变二进制指纹。仅复验当前交付文件时只运行第二条。请留出可见桌面和可用的 CATIA Drafting 许可。

```powershell
py -3.12 -B ".\源码\vba_src\build_catvba.py"
py -3.12 -B ".\验收记录\f33_machine.py"
```

构建脚本使用 CATSTART 启动独立 CATIA，通过 MSAPC.Apc.7.1 创建空白 MSForms 窗体并装入明文代码，编译、保存、重开、比对四个模块。没有外置 frx。驱动默认逐组启动独立会话，超时 150 秒。M1 只在临时目录重建比对，M2 会刷新机验产物和截图。基准件已存在时拒绝再次使用 `--fixtures` 覆盖。

[机验报告与截图](../../02_功能项目/F33_基于标准的塑料件公差自动标注/验收记录/自动验证.md) · [源码与构建脚本](../../02_功能项目/F33_基于标准的塑料件公差自动标注/源码/vba_src/) · [核查用工程图与审核表](../../02_功能项目/F33_基于标准的塑料件公差自动标注/验收记录/机验产物/)

## 上游参考与许可

已在线查阅 [Scibourne23/Vectia-CATIA-Macros 的 Vectia_ApplyTolerances_ISO20457_v1.1.catvbs](https://github.com/Scibourne23/Vectia-CATIA-Macros/blob/main/Vectia_ApplyTolerances_ISO20457_v1.1.catvbs) 及 [MIT 许可](https://github.com/Scibourne23/Vectia-CATIA-Macros/blob/main/LICENSE)。参考颜色分组、尺寸值查表与 SetTolerances 调用。F33 按确认的分段数据开发，增加范围、保护、企标、预览、回滚及审核输出。上游程序未在本次运行。

MIT License

Copyright (c) 2025 VikramKR232

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
