# F89 轻量化数据参数化 v0.3

把供应商的 STL、OBJ、静态 WRL 或装配中的 CGR 转成可在 CATIA V5 继续切除、加厚和偏置的 CATPart。输入以毫米解释，源文件和原装配不写回。转换后的 B-Rep 可继续建模，检测参数供尺寸复核，无法恢复原设计历史。

[下载本地免安装包](打包构建/F89_v0.3_免安装.zip) · [机验报告与三维截图](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md) · [结果件](验收记录/机验产物/) · [交付哈希](验收记录/SHA256.txt)

## 整包拷贝和首次使用

1. 在装有 CATIA V5、可使用 STEP 导入和相应建模工作台的 Windows x64 电脑上，将 ZIP **全部解压到同一目录**。包内含三份 CATScript 和 `runtime\F89_Engine\`。保留 EXE 旁的 `_internal`，无需安装 Python、Anaconda、pycatia 或另配 PATH。已在本机 B33 SP4 验证，跨电脑和其他 Release 仍需实测。
2. 启动 CATIA，按 **Alt+F8 → Macro libraries → Directories → Add**，加入含三份宏的解压目录。在开发机使用[源码目录](源码/)。同一会话建议只挂载一个 F89 版本。选择 `F89_StartPython.CATScript` 运行。
3. 在文件框选择[机械件副本](测试样件/F89_MechBlockWithHole.stl)，核对终端来源，输入 `y` 并回车。预期得到 12 面实体、Ø16 mm 通孔、20 mm 直段和 26 mm 参考轴。核实后用 **文件 → 另存为** 保存新的 CATPart。关闭时放弃保存会一并丢失该文档中的其他未保存编辑。
4. 若运行时定位失败，按提示从解压目录选取 `runtime\F89_Engine\F89_Engine.exe`。本机 B33 的默认宏库列表可能为空，工具也支持在启动 CATIA **之前** 将 `F89_HOME` 设为解压目录。两进程需处于同一用户、桌面会话和权限级别。

## F89_StartPython.CATScript

[启动宏](源码/F89_StartPython.CATScript) v0.3，入口 `CATMain`，适用于 All。文件模式可从空会话启动。在 CATProduct 树中预选 CGR 实例或根装配可保留位姿。无预选时，`Select CGR components?` 的 Yes 进入选择，No 浏览文件，Cancel 或选择时按 Esc 退出。文件框取消也安全退出。

终端提示“转换？[y/N]”。`y` 自动重建，`y surface-fit` 优先拟合开放片，`y facets` 直接缝合并合并同域面，`y per-component` 按组件输出，可组合一个模式和拆分选项。直接回车、EOF、未知选项或互斥模式均取消。生成后按 Enter 关闭终端，CATPart 留在 CATIA 中。首选浏览 [Case 9 压铸壳体](测试样件/F89_DieCastHousing.stl) 或 [Case 10 密封垫片](测试样件/F89_RubberGasket.stl) 检查曲面和圆角。

**查找顺序**。宏目录 D 先看 `F89_HOME`、`F89_PROJECT_DIR`，再读宏设置控制器返回的目录，兼容根目录和源码子目录。P 为 D 的父目录，G 为 P 的父目录。目标目录必须有桥接宏。明确配置的 `F89_ENGINE_EXE` 可指定引擎文件。未指定时依次检查下列位置。

| 顺序 | 运行时位置 |
|---|---|
| 1 | `D\runtime\F89_Engine\F89_Engine.exe`、`D\F89_Engine\F89_Engine.exe`、`D\F89_Engine.exe`、`P\runtime\F89_Engine\F89_Engine.exe` |
| 2 | 仍然有效的 `%LOCALAPPDATA%\CATIA_F89\runtime_path.txt`。新包内的 EXE 优先于旧记忆 |
| 3 | D、P 下依次检查 `python\python.exe` 和 `runtime\python\python.exe` |
| 4 | P、G 下的 `_runtime\F89_Engine\F89_Engine.exe`，然后两处的 `_runtime\python\python.exe` |
| 5 | D、P 下的 `.venv\Scripts\python.exe`，再检查 PATH 中的实际 python.exe，跳过 WindowsApps 占位程序 |
| 6 | 仅交互入口弹一次 `F89 - locate F89_Engine.exe or python.exe`。选中有效文件后记录路径，取消即退出 |

Python 路径均要求 D 中有配套的 `F89_LightweightToBRep.py`。本包只附冻结引擎。宏库列表为空时，可从显式引擎位置、记忆路径或人工所选 EXE 反查桥接目录。若同时挂载多个版本且 CATIA 没有返回当前路径，建议显式设置 `F89_HOME` 并移除过时的引擎覆盖。`ResolveLaunchCommand(dir, False)` 仅返回命令或错误，不启动、不弹窗。

## F89_LightweightToBRep.py 与 F89_Engine.exe

[主引擎](源码/F89_LightweightToBRep.py) v0.3。由 pywin32 直接连接已运行的 CATIA。独立转换需要 NumPy、SciPy、trimesh 和 OCCT，宏负责选取对象，Python 负责几何重建。`--self-check` 只检查库、版本及桥接位置，不连接 CATIA。

在解压目录执行下面的 PowerShell 命令。`--yes` 用于已核实来源的无交互运行。

```powershell
& ".\runtime\F89_Engine\F89_Engine.exe" --self-check
& ".\runtime\F89_Engine\F89_Engine.exe" --file "$env:TEMP\F89_DieCastHousing.stl" --yes
& ".\runtime\F89_Engine\F89_Engine.exe" --selected --per-component
```

第二条命令要求事先在临时目录准备同名 STL 副本。`--bridge-dir`、`F89_BRIDGE_DIR` 可优先指定桥接目录，随后检查 EXE 当前目录、父目录、祖父目录、祖父目录下的源码和 PyInstaller 内部目录。源码态检查脚本所在目录及其源码子目录。找不到时列出尝试过的路径。

| 选项 | 行为和限制 |
|---|---|
| `--file` / `--selected` | 二选一。支持 ASCII 和二进制 STL、OBJ、静态 VRML97、CGR。CGR 经临时装配导出 WRL，恢复 CATIA 的 0.001 比例 |
| `--per-component` | 分别清洗和重建每个组件，可输出多个文档。合并模式保留贴合实体，不做布尔并集 |
| `--tolerance` | 默认 0.00001 mm。近点按质心合并，过大的容差可能吞掉间隙 |
| `--no-repair` | 遇重复或退化面片时报错。默认执行有限清理，拒绝真实非流形边 |
| `--mode auto` | 大面优先生长，用加权法向、点距、连续转向与局部 SVD 控制合并。圆柱弧段支持从 15° 起识别，圆锥使用原顶点细化轴向。识别圆环面与球角，球面将极轴避开补丁中心 |
| `--mode surface-fit` | 开放片优先按 21、35、51 级加密拟合。闭合件保留解析面和残余补面路径。显著尖折边保留折线 |
| `--mode facets` | 直接缝合分片并合并同域面。高密度模型的 STEP 文件和耗时可能大幅增加 |
| `--safety` | 默认 0.20 mm。正向精查最多 128 个候选顶点加 64 个边界点，反向最多 1,200 个离散点测到网格三角面的距离。仅为采样误差，不能证明全域公差 |

闭合件的剩余三角片按约 32° 的邻接角分区。过大包角沿法向分扇区。共用边界链采用直线、圆弧或 C2 样条。无孔补丁优先以真实三维边和内部点约束 Filling。双同轴圆环采用周期 B-Spline，其他孔形尝试二次趋势与 RBF 拟合再裁剪。解析周期面按自身参数域处理接缝，最终校核缝合拓扑。失败优先定位原区域并局部降级，无法恢复时才回退到整块分片。`checks` 列出补面与后处理检查，`fallbacks` 列出降级原因。

球面覆盖极点、环面缺少有效断面、交叠壳、极稀疏网格、深度折返或复杂孔链仍可能导致局部碎面。圆角半径、薄壁和密封面请用原始尺寸复核。自由曲面与相邻面约束位置连续，未保证处处相切。

## F89_CatiaBridge.CATScript

[桥接宏](源码/F89_CatiaBridge.CATScript) v0.3，由引擎用 `SystemService.ExecuteScript` 调用。与启动宏同库，无需直接运行。`SelectedSources` 读取装配位姿，`ExportCgr` 导出临时模型，`ImportStep` 导入 AP214 并整理 Solid、Surface 和 Mixed。开放面位于 `F89_Reconstructed_Surface`。三维测量用 `MeasureResult` 与 `MeasureBounds`，仅在验证副本上执行编辑测试入口。

`F89_ConversionInfo` 保留来源、压缩率、模式、修复数与偏差等参数，新增 `DetectedTori`、`DetectedSpheres`、`DetectedFreeformPatches`。旧 7/8/9 列圆柱记录和带标记的 CYL/CONE 仍可读取。`F89_DetectedFeatures` 的参考轴从轴向起点前 3 mm 延伸至终点后 3 mm。终端 JSON 的 `tori`、`spheres` 给出检测参数。核对后另存。

## F89_LightweightToBRep_Native.CATScript

[纯宏入口](源码/F89_LightweightToBRep_Native.CATScript) 保持 v0.2 和原哈希，适用 All。首次加库同上，Alt+F8 运行 `CATMain`，选[机械件](测试样件/F89_MechBlockWithHole.stl)或[折弯壳](测试样件/F89_OpenBracketShell.stl)的副本，核对路径后点 OK，检查结果并另存。文件框和确认框均可取消。机验使用 `ConvertLightweightNoUI(sourcePath, "")`。

仅支持不超过 5,000 三角片的独立 ASCII STL、简单 CATIA WRL 和 CGR，保留多边形孔和分片曲面。二进制 STL、装配预选、曲面拟合和大网格应使用主引擎。

## 开发和重打包

在项目根目录用 Python 3.12 x64 建立本项目专用 `.venv`。已有环境可跳过第一条命令。打包使用[构建脚本](打包构建/build_runtime.ps1)、[规格文件](打包构建/F89_Engine.spec)、[构建依赖](打包构建/requirements-build.txt)和[运行依赖](源码/requirements.txt)。`-Clean` 清理临时构建缓存，重新生成项目内同名运行时。运行中的引擎需先退出。

```powershell
py -3.12 -m venv .venv
powershell -NoProfile -ExecutionPolicy Bypass -File ".\打包构建\build_runtime.ps1" -Clean
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F89_LightweightToBRep.py" --self-check
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\打包构建\portable_zip.py"
```

构建结束自动执行 pip check 和冻结自检。最后一条用[打包校验脚本](打包构建/portable_zip.py)逐文件核对 ZIP。打包产物为 [F89_Engine.exe](runtime/F89_Engine/F89_Engine.exe) 及同目录依赖。使用者复制完整 ZIP 即可。

## 装配与验收

- [分离装配](测试样件/F89_SupplierAssembly.CATProduct)配套[底板](测试样件/F89_BasePlate.cgr)和[圆柱](测试样件/F89_CylinderBoss.cgr)。[贴合装配](测试样件/F89_TouchingAssembly.CATProduct)配套[块 A](测试样件/F89_TouchBlockA.cgr)和[块 B](测试样件/F89_TouchBlockB.cgr)。复制完整文件组并核对引用路径。若导出为空，检查组件加载和 Tools → Options → Infrastructure → CGR Management 下的 Optimize cgr for large assembly visualization。
- [全部样件](测试样件/)按只读管理。[机验数据](验收记录/机验数据/)含 SPA、尺寸、编辑及重开记录。[v0.2 归档清单](验收记录/v0.2归档/SHA256.txt)和[原样件哈希](验收记录/v0.2归档/原样件SHA256.txt)用于历史比对。
- 当前为项目内 v0.3 验收件，未写入发布目录。历史发布记录仍对应当时版本。
