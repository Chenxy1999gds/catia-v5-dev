# F89 轻量化数据参数化 v0.2

将供应商网格或装配中的 CGR 重建为可继续切除、偏置或加厚的 CATPart。适用于 Windows 和 CATIA V5-6R2023 B33 SP4。输出保留 B-Rep、转换记录和检测出的参考几何，无法还原原设计树。输入文件与原装配保持不变。检查结果后请另存为独立的 CATPart，放弃关闭会丢失该文档中其他未保存的编辑。

[机验报告和截图](验收记录/自动验证.md) · [可双击复查的 CATPart](验收记录/机验产物/) · [人工验收清单](验收记录/人工验收清单.md) · [测试样件](测试样件/)

## F89_StartPython.CATScript

v0.2，菜单入口 `CATMain`。适用文档为 All。独立文件可从空会话启动，预选组件需要活动 CATProduct。首次使用先按下一节配置项目环境。

1. 按 **Alt+F8**，进入 **Macro libraries → Directories**，添加本项目的[源码目录](源码/)。选中 [F89_StartPython.CATScript](源码/F89_StartPython.CATScript) 并运行。宏从项目的 `.venv` 异步启动终端。移动项目后请在启动 CATIA 前把环境变量 `F89_PROJECT_DIR` 设为项目根目录。
2. 在文件框选取独立 CGR、STL、WRL 或 OBJ，例如[机械件 STL](测试样件/F89_MechBlockWithHole.stl)。也可以先在装配树预选 CGR 或子装配。活动装配没有预选时，“Select CGR components?” 中 Yes 进入树选择，No 打开文件框，Cancel 退出。树选择可按 Esc 取消。
3. 在终端核对来源和“转换？[y/N]”提示。输入 `y` 按默认模式生成，`y surface-fit` 优先拟合开放片，`y facets` 直接使用分片面，`y per-component` 按组件分开输出。可以组合模式与拆分选项。回车、EOF、未知选项或互斥模式会取消。查看终端结果后按 Enter 关闭终端。
4. 在新 CATPart 检查 `F89_ConversionInfo`、几何和尺寸。机械件应有 Ø16 mm、直段高 20 mm 的孔和长 26 mm 的参考轴。按需要另存。

## F89_LightweightToBRep.py

v0.2，主路线。依赖 Python 3.12、[固定版本依赖清单](源码/requirements.txt)及同目录的[桥接宏](源码/F89_CatiaBridge.CATScript)。在项目目录执行以下命令配置新环境。已有本项目环境可直接运行 `pip check`。

```powershell
py -3.12 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r ".\源码\requirements.txt"
& ".\.venv\Scripts\python.exe" -m pip check
```

保持 CATIA 运行。以下命令从项目根目录执行，`--yes` 用于已经核过来源和参数的无交互转换。

```powershell
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --file ".\测试样件\F89_FilletedBracket.stl" --tolerance 1e-5 --safety 0.20
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --file ".\测试样件\F89_FreeformWithCutout.stl" --mode surface-fit --yes
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --selected --per-component --yes
```

[Python 源码](源码/F89_LightweightToBRep.py)提供 `convert(source=..., app=...)` 与 `convert(app=..., selected=True, per_component=True)`。STL 支持文本及二进制，STL、OBJ 坐标按 mm 解释。静态 VRML97 支持嵌套 Transform、IndexedFaceSet 和 DEF/USE。CATIA 导出 CGR 的 0.001 包裹缩放会被还原。

| 参数 | 行为与边界 |
|---|---|
| `--selected`、`--per-component` | 读取预选组件的装配位姿。默认先分别清洗、重建，再合为一个 CATPart。拆分时每个组件一个 CATPart。相贴实体不做布尔并集。单个网格内的非连通块也分别重建。 |
| `--tolerance` | 正数，默认 0.00001 mm。按簇质心合并近点，过大会消除小间隙。 |
| `--no-repair` | 默认删除重复、反向重合、退化片及符合严格面积与重叠条件的小碎片。关闭后遇到重复或退化面会报错。真实非流形边需先修复。 |
| `--mode auto` | 识别平面、完整或至少 45° 的圆柱弧段、斜切端口、半顶角 5°–80° 的圆锥。平面边界去共线点，非解析局部可保留三角片。 |
| `--mode surface-fit` | 开放片优先拟合，按 21、35、51 的网格加密。内孔反向裁剪，光滑段采用 B-Spline，尖角分段。大包角按法向分片。尖折边或拟合不合格时回退。 |
| `--mode facets` | 直接缝合三角面并合并同域面。大网格会显著增加耗时和 STEP 大小。 |
| `--safety` | 正数，默认 0.20 mm，曲面拟合取它与 0.10 mm 的较小值。全部源顶点参与粗筛，最多 128 个候选点加 64 个边界点做精确距离检查，反向最多 4,000 点筛查异常鼓包。报告值是候选点最大值，无法作为全域误差上界。 |

缝合按 0.0001、0.001、0.01、0.05 mm 依次尝试。终端 JSON 的 `fallbacks` 记录降级原因，`checks` 记录精确检查数量、反向采样值及耗时。对稀疏网格、近切交线、交叠壳体、非单值曲面等，请额外复核尺寸与拓扑。若一个 STL 中的两个部件已经共用整条边或整面，可能无法恢复原始组件身份，宜保留独立组件输入。

## F89_CatiaBridge.CATScript

v0.2，由 Python 通过 `SystemService.ExecuteScript` 调用，无弹窗。负责导出 CGR、读取位姿、导入 AP214 STEP，保留原有实体并尝试封闭独立闭壳。开放面整理在 `F89_Reconstructed_Surface`，类型分为 Solid、Surface、Mixed。机验接口 `MeasureResult` 的前两项为实体体积和面积，含开放面时第二项为开放面面积，Mixed 的第三项为实体表面积。`MeasureBounds` 汇总所有结果几何。

`F89_ConversionInfo` 记录来源、脚本版本、模式、输入三角面、输出面、压缩率、检测数量、`RepairedDefects` 与候选点偏差。圆柱有半径、直径、高度、包角，圆锥有半顶角和高度。`F89_DetectedFeatures` 中的中心点位于轴向起点，参考轴从 −3 mm 延伸到实际高度加 3 mm。旧七列圆柱没有高度，按高度 0 处理。参考参数不驱动导入几何。通过启动宏转换后检查并另存。

## F89_LightweightToBRep_Native.CATScript

v0.2，独立[原生宏](源码/F89_LightweightToBRep_Native.CATScript)，入口 `CATMain` 和 `ConvertLightweightNoUI(sourcePath, "")`。适用 All，依赖 CATIA 的 STEP 导入和 CGR 导出，无需 Python。首次按上方步骤添加目录库。Alt+F8 运行宏，选[开放折弯壳](测试样件/F89_OpenBracketShell.stl)或[机械件](测试样件/F89_MechBlockWithHole.stl)，核对路径后点 OK。文件框和确认框均可取消。核对结果及参数后另存。

该路线支持不超过 5,000 个三角面的独立 ASCII STL、简单 CATIA WRL 和 CGR。按连通壳区分开放面与实体，共面判定为法向点积大于 0.9999985 且面距小于 0.001 mm，简化直边、正交化 STEP 局部坐标，并保护引号内的 `#`。保留多边形孔和分片曲面，不做圆锥、圆柱和 NURBS 拟合或双向距离验证。自动入口返回文档名、类型、三角面数、输出面数、压缩百分比及耗时，失败返回 `ERROR|` 和诊断。装配预选、带空间变换的 WRL、二进制 STL 和大网格使用 Python 路线。

## 样件与 CGR 排查

- [供应商装配](测试样件/F89_SupplierAssembly.CATProduct)需连同[底板](测试样件/F89_BasePlate.cgr)及[圆柱](测试样件/F89_CylinderBoss.cgr)复制。[贴合装配](测试样件/F89_TouchingAssembly.CATProduct)需连同[块 A](测试样件/F89_TouchBlockA.cgr)和[块 B](测试样件/F89_TouchBlockB.cgr)复制。打开副本后核实实际链接指向副本。
- [机加支架](测试样件/F89_FilletedBracket.stl)、[混合件](测试样件/F89_MixedSolidAndPatch.stl)、[带孔自由曲面](测试样件/F89_FreeformWithCutout.stl)和[高密度机械件](测试样件/F89_HighDensityMech.stl)用例详见[自动验证](验收记录/自动验证.md)。
- 若导出的 WRL 无可用网格，先确认组件已加载，再检查 **Tools → Options → Infrastructure → CGR Management → Optimize cgr for large assembly visualization**。如已开启，可关闭后重新加载组件并重试。请在独立临时副本上操作。
