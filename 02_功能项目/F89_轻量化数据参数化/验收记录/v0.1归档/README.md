# F89 轻量化数据参数化 v0.1

F89 将轻量化网格重建为在 CATIA 中可继续切除、偏置或加厚的 B-Rep。运行后，新 CATPart 留在当前会话。工程师可检查几何、体积和转换参数，再用“另存为”保存到独立路径。输入文件和原装配按只读方式使用。

本版在 Windows 与 CATIA V5-6R2023 B33 SP4 上进行机验。适用文档为 `All`。独立文件模式可从任意文档或空会话启动，组件模式需要活动 CATProduct。宏菜单中的人工确认与取消路径见[人工验收清单](验收记录/人工验收清单.md)，实测数值见[自动验证](验收记录/自动验证.md)。

## F89_StartPython.CATScript

版本 `v0.1`，交互入口 `CATMain`。从 CATIA 异步启动 Python，终端列出来源并提示是否生成新 CATPart。该入口依赖同项目的 `.venv`、Python 引擎和 CATIA 桥接宏。移动项目后，可在启动 CATIA 前设置环境变量 `F89_PROJECT_DIR` 为项目根目录。

1. 按 **Alt+F8** 打开宏对话框，进入 **Macro libraries**，将库类型选为 **Directories**，添加本项目的[源码目录](源码/)。
2. 选择 [F89_StartPython.CATScript](源码/F89_StartPython.CATScript) 并运行。转换独立文件时，在文件框选取 `*.cgr`、`*.stl`、`*.wrl` 或 `*.obj`。可先用[机械件 ASCII STL](测试样件/F89_MechBlockWithHole.stl)。
3. 在 CATProduct 中转换 CGR 时，预选结构树中的一个或多个组件，也可选子装配。未预选时，宏先询问是否在树中选择。选 **Yes** 进入组件选择，选 **No** 浏览独立文件，选 **Cancel** 退出。选择时可按 **Esc** 退出，文件框也可点取消。
4. 在终端看到来源和 `转换？[y/N]` 后输入 `y` 确认。直接回车或输入结束符会报告取消。完成后终端会显示输出文档、重建层级、面数和偏差，再按 Enter 关闭终端。

## F89_LightweightToBRep.py

版本 `v0.1`。支持 ASCII 或二进制 STL、OBJ、VRML97 的网格节点、独立 CGR，以及 CATProduct 中预选的 CGR 组件。STL 和 OBJ 坐标按 mm 解释。VRML 读取嵌套 Transform、IndexedFaceSet 及 DEF/USE，共享组件以各自的变换实例读取。CATIA 导出包裹网格的 `0.001` 缩放会还原为 mm。

在项目根目录运行以下 PowerShell 命令搭建 Python 3.12 环境。依赖固定为本次实测版本，OCP 7.9 使用当前源码调用的 API 形式。

```powershell
py -3.12 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r ".\源码\requirements.txt"
& ".\.venv\Scripts\python.exe" -m pip check
```

保持 CATIA 运行。在项目根目录可交互启动，也可在参数已复核时使用 `--yes` 批处理。

```powershell
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --file ".\测试样件\F89_MechBlockWithHole.stl"
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --file ".\测试样件\F89_FreeformHoodPatch.stl" --mode surface-fit --yes
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --selected --per-component --yes
```

- `--selected` 使用活动 CATProduct 的预选组件。默认合为一个 CATPart，`--per-component` 按组件生成各自的 CATPart。两种输出都按装配坐标放置。
- `--mode auto` 默认尝试解析平面与圆柱或光顺曲面。 `--mode surface-fit` 对开放片优先拟合 NURBS。 `--mode facets` 直接生成并合并同域的精确三角构面。
- Python 可调用 `convert(source=..., app=..., mode="auto")` 或 `convert(app=..., selected=True, per_component=True)`。输入可通过 `tolerance` 调整顶点合并容差，通过 `safety` 调整解析重建的最大偏差阈值，默认分别为 0.00001 mm 和 0.20 mm。NURBS 仍受 0.10 mm 目标约束。
- `F89_ConversionInfo` 保存来源、实际重建模式、输出类型、面数、压缩率、识别项和最大实测顶点偏差。识别到圆柱时，`F89_DetectedFeatures` 中生成参考点和轴线，`F89_ConversionInfo` 中写入 `Cyl_i_Radius_mm` 长度参数。
- 水密流形网格可生成实体。开放壳体整理到 `F89_Reconstructed_Surface`。自由曲面拟合适合可投影成单值高度场的开放片。完整圆柱环可重建解析面，其他圆柱拓扑可能触发构面回退。非流形边、无有效三角面及缝合失败会报告诊断。输出保留可编辑 B-Rep 与参考参数，原零件的设计历史需要工程师另行建立。

## F89_CatiaBridge.CATScript

版本 `v0.1`。由 Python 通过 CATIA `SystemService.ExecuteScript` 调用，无弹窗。负责 CGR 临时装配导出、装配组件位姿读取、STEP AP214 原生导入、必要的闭合壳体实体化，以及参数与参考几何写入。机验还用该桥读取 SPA 体积、面积与几何极值，并执行切除、偏置和加厚。交互用户从启动宏进入。

## F89_LightweightToBRep_Native.CATScript

版本 `v0.1`，交互入口 `CATMain`，自动调用入口 `ConvertLightweightNoUI(sourcePath, "")`。源码是[独立 CATScript](源码/F89_LightweightToBRep_Native.CATScript)，依赖 CATIA 的 VRML 导出及 STEP 导入，无 Python 依赖。适用文档为 `All`，输入为独立 ASCII STL、CATIA 导出的简单 VRML97 和独立 CGR。

在 **Alt+F8** 选取该脚本并运行，浏览[机械件 ASCII STL](测试样件/F89_MechBlockWithHole.stl)或[开放折弯壳](测试样件/F89_OpenBracketShell.stl)，核对路径后选择 **OK**。转换完成后查看结果提示及 CATPart 中的 `F89_ConversionInfo`，再按需另存。可在文件框或确认框取消。自动入口返回以 `|` 分隔的文档名、类型、输入面数、输出面数、压缩百分比和耗时。异常返回 `ERROR|` 和诊断。

| 选择场景 | Python 路线 | 原生路线 |
|---|---|---|
| 机械件或带孔件 | 识别解析平面和完整圆柱，并校核偏差 | 合并共面邻接面，保留孔的多边形面 |
| 造型开放片 | 拟合并裁剪光顺曲面，校核失败时回退 | 保留分片平面几何，适合比较 CATIA 编辑表现 |
| CGR | 独立文件和装配预选，可保留空间位姿 | 独立文件 |
| 网格格式与上限 | ASCII/Binary STL、OBJ、静态 VRML97 网格 | ASCII STL、简化 CATIA WRL、CGR。超过 5000 个三角面和带空间变换的 WRL 使用 Python |

## CGR 导出与保存

独立 CGR 经临时 CATProduct 导出 WRL。若导出的 WRL 为空，检查 CATIA 已加载组件，并在 **Tools > Options > Infrastructure > CGR Management** 检查 **Optimize cgr for large assembly visualization**。如该选项开启，关闭后重新加载组件并重试。装配验收应先复制 [CATProduct](测试样件/F89_SupplierAssembly.CATProduct) 以及 [底板 CGR](测试样件/F89_BasePlate.cgr) 和 [圆柱 CGR](测试样件/F89_CylinderBoss.cgr)，再确认组件链接指向副本。

转换完成后保留新 CATPart 供检查。确认后可另存为 CATPart。关闭并放弃保存会丢失该输出文档中尚未保存的编辑。基准样件按只读管理。
