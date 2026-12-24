# F79 轻量级模块化 CATVBA 宏启动菜单

**v0.1 · 选项 B 修订 · CATIA V5-6R2023 B33 SP4 · Windows 64 位**

把团队常用的 CATScript、CATVBS、CATVBA 放进一个中文分页面板。工程师只需绑定一次启动菜单，即可按标题、提示或编号查找宏。点击时读取当时的活动文档，按每个宏的适用范围放行或给出中文提示。

[打开宏工程](源码/F79_MacroMenu.catvba) · [演示配置](测试样件/demo_macros/F79_DemoMenu.ini) · [自动验证](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md)

## 安装与第一次使用

1. 将 `F79_MacroMenu.catvba` 放在固定目录，例如 `D:\TeamMacros\F79\`。单文件即可运行。只从可信团队目录加载宏，宏会以当前 Windows 用户的权限执行。
2. 在 CATIA 选择「工具 → 宏 → 宏」（Alt+F8），打开「宏库」，将类型切到「VBA 工程」，用「添加现有库」选择该文件。返回宏列表，运行 **`F79_MenuModel.CATMain`**。另一个 `CATMain` 属于内置诊断模块。
3. 首次无配置启动时，面板扫描工程所在目录的上一级及其直接子目录。示例路径下会扫描 `D:\TeamMacros\` 及下属一层。切换页签，悬停查看提示，输入关键词筛选，点「清空」恢复全部按钮。状态栏显示版本、总数、可见数和配置来源，有警告时悬停查看详情。
4. 打开「工具 → 自定义 → 工具栏」，新建工具栏并勾选全局可用选项。转到「命令 → 宏」，将 `F79_MenuModel.CATMain` 拖到工具栏，可在属性中设置图标和短名称。关闭「自定义」，在零件及装配工作台分别核对一次。不同语言包的菜单文字可能略有差异。
5. 升级时关闭面板并卸载正在使用的项目，沿用同一目录、文件名与入口。若 CATIA 仍占用宏库，先保存个人工作，在正常退出 CATIA 后再替换。

运行依赖为 CATIA 自带的 VBA 7.1、Microsoft Forms 2.0 与 Windows 的 Scripting、VBScript.RegExp、ADODB.Stream 和 MSAPC。菜单采用动态 UserForm 同屏展示和筛选，**零 .NET 依赖**。使用者无需安装 Python。仅构建和机验脚本需要 Python 与 pywin32，截图校验另需 Pillow。

## 宏入口与操作

### F79_MenuModel.CATMain · v0.1

支持无文档、零件、装配、工程图等状态。打开菜单前无需预选对象。重复点击工具栏会关闭旧菜单并打开一个新面板，搜索词和临时勾选状态按新面板初始化。执行中的非模态面板会拦截重复启动和重复执行，状态栏显示「正在执行...」，结束或出错后恢复。需要选择几何对象时，按目标宏自身的提示操作。默认「执行后自动关闭」已勾选。取消勾选可连续运行多个工具，模态模式下始终先关闭面板再调度。按 Esc 或右上角 × 关闭面板，不调用目标宏。

**自动选页与筛选**　搜索为空时，启动或刷新根据活动文档选页。零件选 1，装配选 11，工程图选 21，无文档选 51。目标组没有可见按钮时选第一个非空页。非模态面板打开期间切换文档后，点击「刷新」同步页签和置灰状态。点击可用按钮时仍按当前活动文档重新检查。

输入 `标记` 后，演示菜单显示「零件与几何 (2)」「装配体 (0)」等页签。当前页无命中时，自动切换到首个命中页。搜索只隐藏或重排现有按钮，清空后恢复原页签名与全部按钮。搜索支持标题、提示和编号，忽略大小写及关键词两端空格。

「刷新」重新读取配置和扫描目录，并保留搜索词。`ShowMode` 在下一次打开面板时生效。「生成配置模板」在**宏工程同目录**写出 `F79_MacroMenu.ini`，已有文件时先询问，默认选择「否」。「打开配置目录」定位到**当前生效配置**所在目录。使用环境变量指定共享配置时，这两个目录可能不同。

菜单不替用户保存或关闭模型。运行前先核对活动文档与目标宏，尤其是会直接改模的按钮。完成后检查结果，再选择保存、另存或放弃修改。放弃关闭也会丢弃该文档内其他未保存的编辑。

### F79_Tool_DocInfo.CATMain · v0.1

「通用工具 → 文档与环境诊断」只读显示 CATIA 版本、活动文档名、类型、路径及结构统计。零件读取主实体特征数和几何集数，装配读取直接子项数，工程图读取页数。无文档时显示相应说明。无需选择对象或保存。`GetDocInfoSilent()` 返回同一份文本。

## 配置文件

查找顺序为调用方显式传入的 `configPath`、CATIA 进程环境变量 `F79_MENU_CONFIG`、工程同目录的 `F79_MacroMenu.ini`。面板默认使用后两项。环境变量应填完整文件路径，更改后重启 CATIA 使新环境生效。选中的路径没有文件时采用自动发现。配置可以使用 UTF-8（带或不带 BOM）或 GBK，推荐 UTF-8。程序先识别 BOM，再验证 UTF-8 字节序列，非法序列按 GBK 解码，必要时回退系统 ANSI。两种编码都合法的字节会按 UTF-8 解释。

把下列示例保存为工程旁的 `F79_MacroMenu.ini`。示例假定 `Demo_AddMarkerPad.CATScript` 也在同目录。完整演示另见[测试配置](测试样件/demo_macros/F79_DemoMenu.ini)。

```ini
[Settings]
Title=工程师宏启动菜单
ShowMode=Modeless
CloseOnRun=True
Columns=1
ButtonWidth=190
ButtonHeight=24
MaxVisibleRows=10
IncludeInternalVBA=True
AutoSelectGroupByDoc=True
DisableIncompatible=False
ScanDepth=1
AutoScanDir=.

[Groups]
1=零件与几何
11=装配体
21=工程图
51=通用工具

[Macro.Marker]
Group=1
Caption=添加红色标记凸台
Tip=只在未改动的演示零件副本上执行
Type=CATScript
Path=.\Demo_AddMarkerPad.CATScript
Entry=RunSilent
DocTypes=PartDocument
BackColor=#FFD9D3
Order=10
```

| 字段 | 默认与用法 |
| --- | --- |
| `Title`、`ShowMode` | 默认「宏启动菜单」、`Modeless`。需要模态面板时填 `Modal` |
| `CloseOnRun`、`IncludeInternalVBA` | 均默认 `True`。后者控制内部标准模块的自动发现，不移除清单中明确填写的条目 |
| `Columns`、`ButtonWidth`、`ButtonHeight`、`MaxVisibleRows` | 默认 1 列、190 × 24 磅、10 行。依次接受整数 1–2、60–420、16–72 和 1–30。可视高度超出窗口上限时提前启用纵向滚动 |
| `AutoSelectGroupByDoc` | 默认 `True`，按文档选页。设为 `False` 时打开菜单默认选第一个非空页 |
| `DisableIncompatible` | 默认 `False`，按钮可点，文档类型不匹配时弹出中文提示。设为 `True` 时，在构建或刷新时禁用不适用的按钮，提示文本附加「当前文档不适用」 |
| `ScanDepth` | 默认 `1`，接受 0–3 的整数。0 仅扫描每个起始目录，1 再扫描其直接子目录，以此类推 |
| `AutoScanDir` | 无 INI 时默认 `..\`。有 INI 时省略或留空可停用目录扫描。例 `.;..\通用工具;D:\TeamMacros\制图` |
| `[Groups]` | 每行 `数字=名称`，按编号升序显示。可覆盖默认组或新增，如 `71=异常演示` |
| `[Macro.ItemId]` | ItemId 须唯一，不区分大小写。每个条目单独一节。注释独占一行，以分号或井号开头 |
| `Group`、`Caption`、`Tip`、`Order` | 默认组 51，缺少标题或提示时使用编号。默认权重 100，小值在前，同权重按编号排序 |
| `Type`、`Path` | 类型为 `CATScript`、`CATVBS` 或 `CATVBA`。相对路径以配置文件所在目录为基准，支持盘符绝对路径和 `\\server\share\Tools\A.catvba` |
| `Module`、`Entry` | 外部 VBA 填真实标准模块名，内嵌模块填模块名并将 Path 留空。脚本无需 Module。入口默认 `CATMain`，应可无参数调用 |
| `DocTypes` | 默认 `All`，空值同样允许无文档。可用 `PartDocument,ProductDocument,DrawingDocument` 及 `CATPart,CATProduct,CATDrawing` 简写 |
| `BackColor` | `#RRGGBB` 或 VBA 颜色长整数，例如 `#FFD9D3` 对应 `13883903` |

四个开关接受 `True/False`、`Yes/No`、`On/Off` 或 `1/0`，不区分大小写。`ShowMode` 只接受 `Modeless` 和 `Modal`。上述模式、开关或数字填错时，会恢复该项默认值。悬停状态栏可看键名、原值和回退结果，例如 `CloseOnRun=flase` 会恢复为 `True`。

**来源优先级**为显式清单、目录扫描、内置标签。按规范化完整路径、模块名和入口名组合去重，忽略大小写。同一文件的不同入口可同时存在。脚本编号已占用时自动尝试 `_2`、`_3` 等可用后缀。显式配置仍需使用唯一编号。

- 扫描跳过隐藏和链接目录、`验收记录`、`测试样件`、`vba_src` 和菜单工程自身。无标签的文本脚本默认使用 51 组及 `CATMain`。只挂载有对应公有或默认可见 Sub/Function 的脚本。仅有 `Private` 过程或缺少指定入口会产生中文告警，可悬停状态栏查看。
- 脚本没有 `{Caption}` 时，优先使用直接父目录中形如 `F数字_名称` 的目录名，否则使用文件名去扩展名。例如 `F02_示例中文目录\Demo.CATScript` 的标题为「F02_示例中文目录」。脚本头若有 `Const SCRIPT_VERSION = "v2.7"`，默认提示显示 `Demo v2.7`。已写的标题和提示标签优先。
- 自动发现的外部 CATVBA 约定标准模块与文件同名、入口为 `CATMain`。模块名不同的库请显式配置并将该目录排除在自动扫描范围外，避免同时显示推定入口。

```ini
[Macro.TeamReport]
Group=51
Caption=团队报告
Type=CATVBA
Path=..\Reports\TeamTools.catvba
Module=ReportTools
Entry=CATMain
DocTypes=CATPart,CATProduct
```

### 在模块或脚本中写标签

标签只取文本脚本的前 40 行，最多读取 65,536 字节。达到字节上限时优先保留完整行，超长首行会避开未完成的 UTF-8 字符。入口声明可位于文件后部。内部扫描只查看标准模块的声明区。下面的可读写法对应[内置诊断模块](源码/vba_src/F79_Tool_DocInfo.bas)。为跨系统代码页导入，交付的 VBA 源码把中文标签写成 `\uXXXX`，例如 `\u6587\u6863` 代表「文档」，运行时用 `ChrW` 还原。固定界面文字用 `U("6587 6863")`。普通 UTF-8 或 GBK 脚本可直接写中文标签。

```vb
' {Gp:51} {Ep:CATMain} {Caption:文档与环境诊断}
' {ControlTipText:查看当前 CATIA 文档类型、路径与结构统计}
' {DocTypes:All} {BackColor:#D2F2E9} {Order:10}
```

内部模块用 `ProcBodyLine` 校验入口，未指定或找不到时寻找 `CATMain`。两者都不存在时跳过并告警。若 APC 无法定位当前工程，内部扫描停用。此时用 `F79_MENU_CONFIG` 或显式配置路径定位外部来源。只将已审核的宏放入配置和扫描目录，文档类型检查不能验证目标宏的业务逻辑。

## 用样件走一遍

1. 将[演示目录](测试样件/demo_macros/)里的三个文件和[菜单工程](源码/F79_MacroMenu.catvba)复制到同一个可写临时目录。把配置副本改名为 `F79_MacroMenu.ini`，解除副本只读。确认没有共享环境变量覆盖该目录。运行菜单后应有 5 个页签、9 个按钮。
2. 将[基准零件](测试样件/F79_DemoPart.CATPart)与[基准装配](测试样件/F79_DemoAssy.CATProduct)一起复制到另一工作目录，只解除副本只读。先打开零件，再打开装配，确认引用指向工作副本。每次改模从新的零件副本开始。
3. 激活零件副本后，点「零件与几何 → 确认后添加标记」，选择「是」。可对照[执行后留存件](验收记录/机验产物/F79_DemoPart_AfterMenuRun.CATPart)和[截图](验收记录/自动验证.md)。用装配验证门禁时请使用全新的一组副本。

### Demo_AddMarkerPad.CATScript · v0.1

[演示脚本](测试样件/demo_macros/Demo_AddMarkerPad.CATScript)只用于含 `F79_Base` 和三个 `RefPoints` 参考点的未改动零件副本。无需选择。「确认后添加标记」调用 `CATMain`，选「否」不修改。「添加红色标记凸台」调用 `RunSilent`，**单击即改模**。它在 100 × 60 × 20 mm 基座顶面增加红色 Ø24 × 16 mm 凸台 `F79_MarkerPad`，写入 `F79_LastMacroRun=Demo_AddMarkerPad v0.1`。请检查后另存，不覆盖基准件。

### Demo_DocProbe.catvbs · v0.1

[只读探针](测试样件/demo_macros/Demo_DocProbe.catvbs)的 `CATMain` 弹出文档信息。`ProbeActiveDoc`、`PartProbe` 和 `ProductProbe` 返回文本，无需保存。演示配置中的「读取零件特征数」「读取装配子项数」和 `Document Probe` 使用返回值做机验，点击成功时无对话框。需要查看统计可点击「查看零件统计」或内置诊断。

## 无弹窗接口与复核

以下入口均在 `F79_MenuModel`。通过 `SystemService.ExecuteScript(工程完整路径, 2, "F79_MenuModel", 过程名, 参数数组)` 调用。设置 `configPath=""` 时遵循默认查找顺序。静默接口不显示面板或对话框，目标宏自身也必须是已确认无交互的入口。

| 入口 | 输入和输出 |
| --- | --- |
| `ProbeVersion()` | 返回 `v0.1` |
| `LoadMenuCatalogSilent(configPath, scanDir, includeInternalVba)` | `scanDir` 非空时覆盖扫描目录。返回编码、分组、各来源数量、重复数、条目、告警。传 False 可停用内部扫描 |
| `CheckMacroEligibilitySilent(docTypesSpec)` | 返回 `OK` 或 `DENY` 和原因 |
| `ExecuteMenuItemSilent(configPath, itemId)` | 例如 `Marker`、`Demo_DocProbe`、`F79_Tool_DocInfo`。返回 `OK` 与目标返回值或 `ERR` 与原因。内置诊断自动转到 `GetDocInfoSilent`，其他 `CATMain` 由静默接口拒绝 |
| `VerifyFormBuildSilent(configPath, filterKeyword)` | 不显示窗口。连续检查 6 个筛选状态，回读按钮身份、各页数量、坐标边界、居中、滚动、选页、置灰和清空后的标题，另测刷新和重入保护后卸载 |
| `ExportTemplateConfigSilent(outputPath)` | 直接写入 UTF-8 无 BOM 模板，可能覆盖同名文件。机验只传新的临时路径 |

在本功能目录运行 `python -B .\源码\vba_src\build_catvba.py` 可从[明文组件](源码/vba_src/)重新生成项目，会替换源码目录的工程。重建前请保留在 VBA 编辑器内所做的自定义修改。构建器从空工程按固定顺序导入、编译、保存、重开复核并关闭。APC 生成的二进制元数据可能不同，每次重建都应重新计算哈希和运行机验。

运行 `python -B .\验收记录\f79_machine.py` 可重跑 M1–M8。机验需要本机能够启动独立的有界面 B33 SP4 实例。CATIA 已运行时沿用该会话的安装和环境路径，未运行时读取 `CATEnvName`、`CATInstallPath` 或本机 D 盘 B33 默认路径。构建器仍需一个可连接的运行中会话。脚本隔离样件并在全部通过后更新留存件和截图。复核方法见[自动验证](验收记录/自动验证.md)。发布只需宏工程和中文说明，明文源、构建器与样件保存在功能项目中。

## 参考与许可

Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)

参考[原作者项目](https://github.com/kantoku-code/CATIA_V5_SimpleMacroMenu)的动态窗体、事件类和模块标签方案，复用空白 UserForm 的 `.frx` 资源。F79 从空工程构建，独立实现中文菜单、配置解析、扫描去重、文档检查和调度。

```text
MIT License

Copyright (c) 2020 kantoku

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
```
