# F22 批量白底等轴测高清模型截图

## F22_BatchIsoWhitePng.CATScript

| 项目 | 说明 |
| --- | --- |
| 版本与入口 | v0.1，交互入口 `CATMain`，固定文件名 [F22_BatchIsoWhitePng.CATScript](源码/F22_BatchIsoWhitePng.CATScript) |
| 用途 | 给 BOM、询价图册和评审 PPT 制作单件与装配体的白底等轴测 PNG，并生成可在 Excel 中核对的清单 |
| 适用范围 | Windows 上可见的 CATIA V5 3D 会话，实测 V5-6R2023 B33 SP4 简体中文界面。扫描磁盘上的 CATPart 和 CATProduct，无需预选或先打开模型 |
| 运行依赖 | 一个独立 CATScript。使用 Windows 自带的 VBScript、Scripting、WIA 2.0 和 ADODB.Stream。日常运行无需安装 Python、pycatia、Pillow 或 Excel |
| 示例与记录 | [五件基准](测试样件/) · [装配体成图](验收记录/机验截图/after_miniasm_iso.png) · [本轮清单](验收记录/机验产物/F22_Screenshot_Manifest.csv) · [自动验证](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md) |

### 首次添加宏库

1. 在 CATIA 按 **Alt+F8**，或选 **工具 → 宏 → 宏**。
2. 点击 **宏库**，类型选 **目录（Directories）**，添加本项目的 [源码目录](源码/)。返回宏列表，选中 `F22_BatchIsoWhitePng.CATScript`，点击 **运行**。
3. 需要工具栏按钮时，在 **工具 → 自定义 → 命令 → 宏** 中绑定该文件。升级时保留目录和文件名即可沿用绑定。

### 运行一次

1. 在“源文件夹路径”中粘贴完整路径，例如 `D:\BOM\试制件`。已有活动文档且有磁盘路径时，默认填入该文档所在目录。
2. 在“输出文件夹路径”中直接回车，默认使用 `D:\BOM\试制件\F22_ISO_PNG`。也可以指定其他可写位置。请先关闭占用本轮清单的程序。
3. 在同一行输入四项选项，用英文或中文逗号隔开。直接回车接受 `Y,Y,Y,PN`。三个输入框均可取消或清空退出。
4. 核对源目录、输出目录、两类文件数量、前十项相对路径和选项。长文件名在预览中保留首尾。**点确定后才创建目录、打开模型并截图。** 预览点取消不会生成文件。
5. 全屏视图会短暂切换。运行时请勿操作视图、切换文档或锁屏。完成后核对总量、成功、跳过和失败数量，按清单中的 `Status` 和 `Note` 检查异常件。

| 位置 | 默认值 | 可选值与作用 |
| --- | --- | --- |
| 1 递归子目录 | Y | N 只处理顶层。递归时跳过目录联接和符号链接，防止重复遍历 |
| 2 隐藏辅助几何 | Y | 临时隐藏显示中的点、线和曲线、平面和默认三基准面、草图、轴系。按类型排除实体、零件和面状填充。N 保持模型内原有显隐 |
| 3 隐藏罗盘 | Y | 从输出中去除右上角罗盘和右下角视图坐标标记，保留原来的罗盘开关。N 直接保留 CATIA 当前视图标记 |
| 4 命名模式 | PN | PN 按件号及非空版次，FILE 按源文件名去扩展名。大小写均可 |

例如 `N,N,Y,FILE` 只截顶层模型，保留辅助几何，图片无罗盘，文件以 `F22_Housing.png` 等名称保存。

### 文件名与清单

PN 模式下，件号为空时取源文件名，版次非空时在末尾加下划线和版次。文件名中的 `\ / : * ? " < > |`、控制字符、前后空格和末尾点替换为下划线。处理 Windows 保留名及长度限制。已存在或本轮先生成的同名 PNG 均保留，新图依次加 `_2`、`_3` 等，清单记录冲突。以本机普通 Windows 文件夹的大小写规则为准。

每次成功执行批次会更新输出目录的 **F22_Screenshot_Manifest.csv**。它记录本轮处理范围，历史清单请提前另存。CSV 有 UTF-8 BOM，文本字段用双引号包裹，内部双引号成对转义。

| 列 | 含义 |
| --- | --- |
| Index、RelativePath、DocType | 本轮序号、相对源目录的路径、CATPart 或 CATProduct |
| PartNumber、Revision | 从产品属性读取的原件号、原版次。打不开时可为空 |
| OutputPNG、Width、Height、SizeKB | 同目录下的 PNG 文件名、像素宽高、文件字节数除以 1024 并保留最多两位小数 |
| Status、Note | OK 表示成功，ERR 表示本件失败。备注给出冲突改名或失败步骤与原因。坏件不阻止后续文件 |

### 样件复核

整套复制 [测试样件](测试样件/) 到新的工作目录，保留目录层次。原基准为 Windows 只读。若 CATIA 中已有其他位置的同名零件，应先核对装配链接。默认参数在空输出目录应生成以下五张图和一份清单。

| 基准 | 预期 PNG |
| --- | --- |
| [蓝灰壳体](测试样件/F22_Housing.CATPart) | F22-HSG-001_A.png |
| [金色阶梯销](测试样件/F22_Pin.CATPart) | F22_PIN_002__B.png |
| [壳体与销轴装配](测试样件/F22_MiniAsm.CATProduct) | F22-ASM-001_A.png |
| [子目录绿色支架](测试样件/SubFolder/F22_SubBracket.CATPart) | F22-BRK-003.png |
| [同件号紫红楔块](测试样件/SubFolder_Dup/F22_DupPN.CATPart) | F22-HSG-001_A_2.png |

B33 拒绝件号中的半角冒号。销轴样件实际存为 `F22/PIN|002*`，版次 B。指定的 `F22/PIN:002*` 另由原生清洗函数验证，两种输入对应同一输出文件名。

### 保存方式与限制

- 图片取自实际全屏视口，透视改为平行投影，采用带边线着色并重新适配。B33 本机成图为 1920 × 1128，其他显示器随实际分辨率变化。WIA 对 BMP 作无损 PNG 转换，不放大原图。两次取景的右侧角区如有模型像素差异，该件报错，避免遮住实体。非默认停靠位置的罗盘、超高 DPI 及其他界面叠加层需另行核图。
- 宏不调用模型保存、另存或设置仓库保存。新开的模型用完关闭。对已打开且需临时隐藏的已保存模型，B33 的显隐写入会留下修改标志，因此使用 `NewFrom` 内存副本。处理装配时仅在临时装配内隔离已打开的已保存引用。保留辅助几何或已有未保存编辑时，使用原文档的临时窗口，记录和恢复所改可见性与预选。关闭临时窗口后保留原视图。用户自行决定是否保存自己的编辑。放弃关闭会同时丢失该文档内其他未保存修改。
- 建议使用链接完整、已加载设计几何的本地装配。缺失引用、仅有 CGR 的缓存、加密或需外部交互的文档，以及多层装配中交叉共享的未保存编辑不在本轮样件覆盖内。打开失败请查清单并单独核对源模型。若报告恢复失败，请先复查现场再保存。
- 宏只处理磁盘扫描到的模型。需要自动化时，可用 `SystemService.ExecuteScript` 调用 `ProbeVersion()` 或 `RunBatchIsoPngSilent(sourceDir, outputDir, recursiveFlag, hideAuxFlag, hideCompassFlag, namingMode)`。后者直接执行，不做交互确认。开关可传布尔值、1/0、Y/N、TRUE/FALSE。返回 `OK|total=…|ok=…|skip=…|err=…|out=…|manifest=…` 或 `ERR|code=…|msg=…`。即使批次完成也要查看 err 数。错误码包括 SOURCE_DIR、OUTPUT_DIR、NO_FILES、OPTION、CONVERTER 和 SESSION。

### 上游参考

已在线查阅 [evereux/pycatia 的批量截图脚本](https://github.com/evereux/pycatia/blob/master/user_scripts/create_screenshots_of_parts_and_products.py) 和 [SpecsAndGeomWindow 示例](https://github.com/evereux/pycatia/blob/master/examples/example__specs_and_geom_window__001.py)，参考目录遍历、布局、相机和截图顺序。上游采用 [MIT License，Copyright © 2018 Paul Bourne](https://github.com/evereux/pycatia/blob/master/LICENSE.txt)。本宏独立实现，使用 [Windows WIA 滤镜](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/wiaaut/-wiaaut-howto-use-filters) 处理固定视图标记与 PNG 编码。
