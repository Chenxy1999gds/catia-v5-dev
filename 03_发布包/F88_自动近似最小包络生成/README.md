# F88 自动近似最小包络生成 · v0.6

在活动 CATPart 中选择一个或多个实体（Body）或几何图形集（HybridBody），生成联合包络或逐项包络。工具先估计紧凑的摆放方向，再从原几何量取六侧边界，输出线框、尺寸、体积及适用的局部轴系。结果是静态快照，原件改动后需重新生成。任意曲面不保证达到全局最小体积。

[下载本地免安装 ZIP](打包构建/F88_v0.6_免安装.zip) · [实测与三维截图](验收记录/自动验证.md) · [结果件](验收记录/机验产物/) · [人工验收](验收记录/人工验收清单.md) · [SHA-256](验收记录/SHA256.txt)

本目录为 v0.6 候验件。ZIP 与 runtime 仅在本地分发，尚未更新正式发布包。原生几何宏沿用 v0.5，启动宏和独立引擎为 v0.6。

## 整包拷贝和首次使用

1. 在装有 CATIA V5 的 Windows x64 电脑上，将 ZIP **完整解压到同一文件夹**。根目录应有两个 `.CATScript` 和 `runtime\F88_Engine\`。保留 EXE 旁的 `_internal`。使用者无需安装 Python、Anaconda 或 pycatia，也无需配置 PATH。可先在解压目录按下文执行自检。
2. 复制[斜块](测试样件/F88_SkewBlock.CATPart)到临时目录，在 CATIA 打开副本。按 **Alt+F8 → 宏库 → 目录 → 添加现有库**，加入有两个宏的解压根目录。开发机使用[源码目录](源码/)。同一会话建议只挂载一个 F88 版本。
3. 在结构树预选 `Skew_Block_120x60x35`，通过 **工具 → 宏 → 宏…** 运行 `F88_StartPython.CATScript`。核对终端中的对象名，输入 `y` 回车。看到“按 Enter 关闭窗口。”后再次回车。预期尺寸为 120 × 60 × 35 mm，体积 252,000 mm³。
4. 首次定位框若出现，选当前解压目录下的 `runtime\F88_Engine\F88_Engine.exe`。若 CATIA 没有返回宏库路径，也可在启动 CATIA 前将 `F88_HOME` 设为本版解压根目录。多版本并存时移除失效的覆盖变量。
5. 检查线框、轴系和参数集，使用 **文件 → 另存为** 保存新 CATPart。程序不自动保存。放弃保存会丢失该文档其他未保存的编辑。

## F88_StartPython.CATScript

[启动宏](源码/F88_StartPython.CATScript) v0.6，入口 `CATMain`。需要可用的 Windows Script Host、活动 CATPart 和至少一个预选对象。引擎异步启动，CATIA 和引擎需在同一 Windows 登录会话、相同权限级别下运行。建议只开一个目标 CATIA 会话，勿在执行中切换文档、选区或操作剪贴板。

单选输入 `y` 确认。Ctrl 多选[挑战件](测试样件/F88_OptBenchmark.CATPart)的 `Skew_Tetrahedron_100` 和 `Skew_L_Bracket` 后，输入 `c` 生成一个带 `Plus1` 的总包络，输入 `e` 生成两套结果。直接回车取消。按首次出现的顺序去重。逐项失败时保留已完成项，列出失败原因和未处理项。

### 六级查找顺序

宏目录 D 必须含 `F88_AutoBoundingBox.CATScript`，兼容根目录和 `源码` 子目录。显式目录依次取 `overrideDir`、`F88_HOME`、`F88_PROJECT_DIR` 中首个非空值，指定错误会报缺失。未指定则读 CATIA 默认宏库，再从 `F88_ENGINE_EXE`、记忆路径反查文件所在目录及上两级。P 为 D 的父目录，G 为 P 的父目录。

| 顺序 | 依次检查 |
|---|---|
| 1 | `F88_ENGINE_EXE`、`D\runtime\F88_Engine\F88_Engine.exe`、`D\F88_Engine\F88_Engine.exe`、`D\F88_Engine.exe`、`P\runtime\F88_Engine\F88_Engine.exe` |
| 2 | `%LOCALAPPDATA%\CATIA_F88\runtime_path.txt` 中仍可用的路径。已定位的新包 EXE 优先于旧记忆 |
| 3 | 先 D 后 P，各查 `python\python.exe`、`runtime\python\python.exe` |
| 4 | 先 P 后 G 的 `_runtime\F88_Engine\F88_Engine.exe`，再查两处的 `_runtime\python\python.exe` |
| 5 | D、P 下的 `.venv\Scripts\python.exe`，再查 PATH 里的真实 `python.exe`，跳过 WindowsApps 占位程序 |
| 6 | 仅菜单交互时弹一次 `F88 - locate F88_Engine.exe or python.exe`。有效选择会记住，取消安静退出 |

使用解释器时 D 中还须有 `F88_AutoBoundingBox.py` 和解释器所需的运行依赖。ZIP 只含冻结引擎和配套宏。`Probe("")` 返回版本，`ResolveLaunchCommand(dir, False)` 只返回命令或错误。`LaunchF88(project)` 无文件选择框，成功异步启动后返回空串。若宏库列表为空且只有旧记忆可用于反查，建议明确设置 `F88_HOME` 指向新包。

## F88_AutoBoundingBox.py 与 F88_Engine.exe

[引擎源码](源码/F88_AutoBoundingBox.py)与[本地 EXE](runtime/F88_Engine/F88_Engine.exe)均为 v0.6。`main()` 用 pywin32 连接活动 CATIA。`--self-check` 只检查引擎、依赖、桥接位置和哈希，无需打开 CATIA。以下 PowerShell 命令在解压目录执行，除自检外先在 CATPart 里预选。每行独立运行。

```powershell
& ".\runtime\F88_Engine\F88_Engine.exe" --self-check
& ".\runtime\F88_Engine\F88_Engine.exe"
& ".\runtime\F88_Engine\F88_Engine.exe" --precision high --mode combined
& ".\runtime\F88_Engine\F88_Engine.exe" --bridge-dir "." --mode each --yes
```

`--yes` 跳过确认，直接写入，未指定多选模式时默认联合。仅在已核对目标的副本上使用。`--precision standard` 为默认档，`high` 增加原几何接触探测。命令行、`F88_BRIDGE_DIR`、`create_box` 和排错见[方案二说明](方案二使用说明.md)。

## F88_AutoBoundingBox.CATScript

[单文件宏兼桥接内核](源码/F88_AutoBoundingBox.CATScript) v0.5，入口 `CATMain`。适用于活动 CATPart，使用 CATIA HybridShape、SPA 测量和 VRML 导出能力。只运行此宏无需引擎。按上述方法加库，可先预选斜块，也可运行后在 `Select one or more bodies or geometrical sets.` 提示下选择，按 Esc 退出。

单选在 `Find a compact bounding box for …?` 点确定生成 120 × 60 × 35 mm 盒，取消不写入。多选时点“是”联合、“否”逐项、“取消”退出。默认标准档。自动化可调用 `BuildAutoBox(doc,target)`、`BuildAutoBoxMulti(doc,targets,combined,highPrecision)`。检查后自行另存。内核与 ZIP 配套，请勿改写它来切换精度。

## 结果核查与限制

| 几何维度 | 线框 | 同名局部轴系 | Volume |
|---|---|---|---|
| 三维 | 8 点 12 棱 | 有 | L × W × H |
| 共面 | 4 点 4 边 | 有 | 0 |
| 共线 | 2 点 1 边 | 无 | 0 |
| 单点 | 1 点 | 无 | 0 |

- 同名图形集和参数集采用 `名称_L…_W…_H…_mm`，非法字符转下划线，重名追加 `_2`、`_3`。`Length_X`、`Width_Y`、`Height_Z` 按降序排列，单位 mm。`Volume.Value` 乘 10⁹ 得 mm³，界面可能舍入。
- 右手轴系原点是最小角点，正向沿长、宽、高，原当前轴系不变。删除结果先处理引用同组点和棱的轴系。
- 参见[退化与线框件](测试样件/F88_DegenerateAndWire.CATPart)。空目标、集合内草图、无限平面及已识别的无限直线会被拒绝。多体、历史线框或可见性不明时需隔离导出，可能明显变慢。本版无毛坯余量、实体盒和批量报表。

## 开发和重打包

开发机使用 Python 3.12 x64 和项目专用 `.venv`，须能取得[锁定运行依赖](源码/requirements.txt)及[构建依赖](打包构建/requirements-build.txt)。本机 `pywin32==305.1` 来自 Anaconda 现有安装，普通 pip 源可能缺少该构建。请使用能提供该版本的解释器创建项目环境，勿替换版本或改元数据。退出正在运行的 F88 引擎后，在项目根目录执行。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\打包构建\build_runtime.ps1" -Clean
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\源码\F88_AutoBoundingBox.py" --self-check
& ".\.venv\Scripts\python.exe" -B -X utf8 ".\打包构建\portable_zip.py"
```

[构建脚本](打包构建/build_runtime.ps1)用项目解释器在 `%TEMP%\F88_pyinstaller_build` 建立隔离环境，复用匹配的 pywin32，执行 `pip check`、[PyInstaller onedir](打包构建/F88_Engine.spec) 和冻结自检。`-Clean` 清理 PyInstaller 缓存。[ZIP 校验脚本](打包构建/portable_zip.py)核对全部成员与哈希后才替换旧包。重建后按[立项方案](立项方案.md)复测，重新记录文件哈希。
