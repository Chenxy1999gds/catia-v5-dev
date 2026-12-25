# F72 多格式模型静默批量转换导出 v0.1

适用于 Windows x64 上已启动的 CATIA V5。用于外协交付、工艺归档和定时队列。输入为工程文件夹，输出为转换后的文件、CSV 明细和 JSON 汇总。原件保持原路径，已有文档按当前内存状态导出，工具不保存、不关闭这些文档。跨文件扫描、去重、失败隔离和双清单由 Python 引擎负责，CATIA 原生宏执行对象访问和转换。

## 整包使用与首次添加宏库

1. 将 `F72_v0.1_免安装.zip` **完整解压到可读的本地目录**，保留两份宏、README 和 `runtime\F72_Engine\_internal` 等全部内容。无需安装 Python、Anaconda 或 pycatia。请确认本机具备所选格式的 CATIA 工作台、转换器和许可，源数据与关联文件可读，输出目录可写。
2. 在同一用户、桌面和权限下启动一个 CATIA 会话。按 **Alt+F8 → 宏库 → 目录（Directories）→ 添加**，选含两份 CATScript 的解压根目录。开发环境选项目下的 `源码`。建议只挂载一套 F72。运行 `F72_StartBatchExport.CATScript`，无需选取树节点。
3. 例如将含零件、装配及图纸的整套工程复制到 `D:\Job\Input`，在控制台输入源目录，指定输出为 `D:\Job\Output`。接受递归默认 y，格式输入 all，其余按回车采用默认。核对 Dry-Run 预览中的数量、前十条路径、格式矩阵和目录。**仅在“确认导出？[y/N]”输入 y 并回车才执行**。此处直接回车、n、其他回答或 EOF 均取消。选项阶段回车接受显示的默认值。确认前不建输出、不连接 CATIA。
4. 完成后核对输出根目录 `F72_Export_Manifest.csv` 和 `F72_Export_Summary.json`。同目录再次执行会更新这两份清单，请先归档历史清单并关闭占用它们的程序。源文档由工程师决定是否另存，放弃修改关闭会丢失其他未保存编辑。批次期间请勿切换、关闭或编辑文档及设置。

## F72_StartBatchExport.CATScript

v0.1，入口 `CATMain`，适用于空会话及已有活动文档。已保存文档的文件夹自动带入 `--default-source`。异步启动控制台。自动化入口 `Probe("")` 返回版本，`ResolveLaunchCommand(dir, False)` 返回命令或 ERROR，不启动也不弹窗。

宏目录 D 必须含桥接宏。优先使用显式 dir、F72_HOME、F72_PROJECT_DIR，再查 CATSysMacrosSettingCtrl / CATScriptMacrosSettingCtrl 的默认宏库和已知引擎路径反查。兼容根目录和源码子目录。P、G 分别表示 D 上一级、上两级。启动 CATIA 前可用 F72_ENGINE_EXE 显式覆盖引擎。未覆盖时按下列顺序查找。

|级别|位置|
|---|---|
|1|D 下的 `runtime\F72_Engine\F72_Engine.exe`、`F72_Engine\F72_Engine.exe`、旁置 EXE，再查 P 下的 runtime|
|2|有效的 `%LOCALAPPDATA%\CATIA_F72\runtime_path.txt`|
|3|D、P 下的 `python\python.exe` 或 `runtime\python\python.exe`|
|4|P、G 下的 `_runtime\F72_Engine\F72_Engine.exe`，再查两处的 `_runtime\python\python.exe`|
|5|D、P 下的 `.venv\Scripts\python.exe` 及 PATH 中实际存在的 python.exe，跳过 WindowsApps|
|6|仅交互入口弹一次文件框，选 F72_Engine.exe 或 python.exe 后记忆有效路径，取消即退出|

Python 路径要求 D 内同时有 `F72_BatchExport.py`。若 B33 默认宏库列表为空，首次运行可直接选解压包内 EXE，或在启动 CATIA 前设置 F72_HOME。只使用可信的宏和运行时。

## F72_BatchExport.py 与 F72_Engine.exe

v0.1。命令行从解压根目录运行。默认递归，默认格式 stp,igs,stl,pdf。未给输出时取源目录下 F72_Export。只读预览不读取模型元数据，正式文件名以执行时的 CATIA 属性为准。

```powershell
$exe = ".\runtime\F72_Engine\F72_Engine.exe"
& $exe --self-check
& $exe --source "D:\Job\Input" --output "D:\Job\Output" --formats all --dry-run
& $exe --source "D:\Job\Input" --output "D:\Job\Output" --formats all --layout by-format --conflict suffix --date 20261225 --yes
& $exe --source "D:\Job\Input" --output "D:\Job\AP214" --formats step,iges --step-ap 214 --no-recursive --yes
```

|源文档|处理格式|规则|
|---|---|---|
|CATPart|stp,igs,stl,3dxml,wrl|读取 Product.PartNumber 与 Revision|
|CATProduct|stp,igs,3dxml,wrl|请求 stl 单列 UNSUPPORTED_CATPRODUCT_STL 跳过，不发 UI 命令|
|CATDrawing|pdf,dwg,dxf|优先首个生成视图的关联 3D，其次参数 PartNumber / DrawingNumber / 图号、Revision / Version / 版本，再回退文件名|

- `--formats` 支持 all、3d、2d 和别名 step、iges、vrml。仅打开有交集的文件，CATIA 可自动载入其关联件。`--recursive` / `--no-recursive` 控制子目录，扫描跳过链接和联接，按相对路径排序。
- `--date YYYYMMDD` 默认本地当天。例为 `STEP/F72-BRK-001-B-20261225.stp`。空版本省略该段，或用 `--empty-rev-token NA`。非法路径符号、控制字符、首尾空格与尾点替换为下划线，避开 Windows 设备名。完整临时及目标路径均受传统 MAX_PATH 限制。
- `--layout by-format` 分 STEP、IGES、STL、3DXML、VRML、PDF、DWG、DXF 八类目录。flat 平铺，mirror 镜像源子目录。`--conflict suffix` 从 _2 递增，skip 跳过，overwrite 用已成功暂存的新文件替换同名文件。同号同版使用 overwrite 以最后一件为准。不会清理往批其他文件。
- `--step-ap keep|203|214|242` 默认为 keep。指定协议时校验 STEP 头，无法实现的协议记 ERR。B33 SP4 实测 AttAP 0、4、5 对应 AP203、AP214、AP242。IGES 沿用会话的几何配置，临时关闭可写的完成通知。`--pdf-multisheet keep|single` 默认 keep。控制器无法写入时保留 CATIA 行为，并枚举本次实际输出，不合并或删减页面。本机 B33 SP4 未发现可写的 PDF 合页控制器，两页图实测为 _Sheet_1 和 _Sheet_2，DWG 与 DXF 也按页登记。
- CSV 为 UTF-8 BOM。每个源文档与目标格式一行，OutputFile 为相对路径，多文件以竖线分隔，SizeBytes 为合计。JSON 另含实际打开项、设置快照、恢复与错误。可用 `--manifest-json` 另写一份 .json。`--bridge-dir` 指定可信桥接宏目录。`--from-catia` 用于宏启动，`--default-source` 预填源目录。
- `--yes` 跳过确认，适合已有交互式 CATIA 桌面会话的自动队列。退出码 0 表示无失败或安全取消，1 表示批次有错误，2 表示参数或运行错误。单个转换错误不阻断后续项目。COM 导出调用超时 120 秒，其余 60 秒。超时只停止代理进程，CATIA 端可能仍在处理，请检查文档与设置。CATIA 未启动时检查进程、用户和权限。

## F72_CatiaBridge.CATScript

v0.1，和启动宏放在同一目录，供 SystemService.ExecuteScript 调用，无需在菜单单独运行。Probe / GetSessionInfo 获取版本和会话。SnapshotSettings / ApplyExportSettings / RestoreSettings 负责设置快照、临时切换和回读，未写入设置仓库。OpenAndInspectMeta / ExportOpenDoc / CloseIfOpened 对应打开、导出和释放。仅在机验临时副本使用 ImportAndMeasure3D（SPA 体积 mm³ 与面积 mm²，可另存新 CATPart）和 CaptureDocumentView（可见窗口 JPEG）。测量只接受空白测试会话，使用 CNEXT -batch 执行以避开 B33 可见窗口导入 STEP 时的非模态完成通知。IGES 若导入为单个几何图形集的曲面，则仅在复核副本中做 0.001 mm Join 与 Close Surface，不补面，不改导出文件。

多实例复验可通过 `--session-key` 指向复验程序注册的临时 COM 标识文件，校验目标进程标识后才执行，连接失败时不会改用其他实例。日常单会话运行请省略此参数。

## 开发与重打包

源码项目中 `测试样件` 为只读基准，连同依赖复制后使用。详见项目的 `验收记录/自动验证.md` 及 `验收记录/SHA256.txt`。这些目录不随免安装 ZIP 分发。Windows x64 Python 3.12.7 下，在项目根目录执行下列命令。脚本创建或复用项目专用 .venv，检查依赖、冻结自检、逐成员校验 ZIP 并替换目标包。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\打包构建\build_runtime.ps1" -Clean
```

运行库仅 pywin32 312，构建依赖见打包构建目录。已在线查阅 [pycatia Document.export_data](https://github.com/evereux/pycatia/blob/master/pycatia/in_interfaces/document.py) 和 [Application](https://github.com/evereux/pycatia/blob/master/pycatia/in_interfaces/application.py)（MIT，Copyright © 2018 Paul Bourne），以及 [catia-v5-mcp-server](https://github.com/daiemon12/catia-v5-mcp-server) 的 Windows COM 架构。仅参考接口与思路，未复制这两个项目的代码，也未捆绑它们。启动查找规则沿用本工作区 F89。随包 Python、pywin32 及 PyInstaller 引导程序各自遵循上游许可。
