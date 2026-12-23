# F88 自动近似最小包络生成 · v0.4

在 CATIA V5 中打开一个 CATPart，选一个实体（Body）或几何图形集（HybridBody）即可自动定向。无需指定轴系。首次试用请把[斜放长方体](./测试样件/F88_SkewBlock.CATPart)复制到临时目录，打开副本。

## F88_AutoBoundingBox.CATScript

[方案一源码](./源码/F88_AutoBoundingBox.CATScript) · v0.4 · 宏入口 `CATMain`，无弹窗入口 `BuildAutoBox(doc, target)`。

1. 按 Alt + F8 打开宏窗口，在「宏库」中选目录类型，添加[源码目录](./源码/)。使用发布件时添加三个程序所在的功能目录。此方案只需要这个 CATScript、CATIA V5 的几何建模和 SPA 测量能力。
2. 运行 `F88_AutoBoundingBox.CATScript`。可预选 `Skew_Block_120x60x35`，也可按提示在树上选择。未选择时按 Esc 退出。
3. 核对 `Find a compact bounding box for …?` 中的对象名。点确定生成，点取消退出。查看结果名与耗时，检查树中的角点、连线和长度参数，决定保存、另存或放弃修改。

## F88_AutoBoundingBox.py

[方案二程序](./源码/F88_AutoBoundingBox.py) · v0.4 · 命令行入口 `main()`，无交互入口 `create_box(app, document, target)`。

适合在已配置 Python 的 Windows 工作站对 CATPart 做凸包寻优。保留同目录的方案一脚本供采样、测量和写回。使用本项目 `.venv` 中的 NumPy、SciPy 和 pywin32。直接从 PowerShell 运行时无需添加宏库。预选上述实体，在本项目目录执行

~~~powershell
.\.venv\Scripts\python.exe -B -X utf8 .\源码\F88_AutoBoundingBox.py
~~~

核对终端显示的对象，输入 `y` 确认，直接回车或输入 `n` 取消。确认后查看长度和分段耗时，在 CATIA 中检查后自行保存。详见[方案二使用说明](./方案二使用说明.md)。

## F88_StartPython.CATScript

[方案二启动宏](./源码/F88_StartPython.CATScript) · v0.4 · 宏入口 `CATMain`，无弹窗启动函数 `LaunchF88(project)`。

使用与上一节相同的 Python 环境和配套文件。首次按方案一第 1 步添加目录宏库。在活动 CATPart 中预选一个实体或几何图形集，按 Alt + F8 运行 `F88_StartPython.CATScript`。终端出现后保持当前文档和选择，输入 `y` 确认或直接回车取消。看完结果按 Enter 关闭窗口，在 CATIA 中检查后自行保存。移动目录时可在 CATIA 启动前设置 `F88_PROJECT_DIR`。

## 核对结果

- 两案的长方体示例都应生成 `Skew_Block_120x60x35_L120_W60_H35_mm` 几何图形集和同名参数集。长度参数 `Length_X`、`Width_Y`、`Height_Z` 依次是 120、60、35 mm，对应定向后的长、宽、高。名称保留至多七位小数，非法字符替换为下划线，重复运行追加 `_2`、`_3`。
- 三维件生成 8 点 12 棱，平面件生成 4 点 4 边，直线件生成 2 点 1 边，单点保留 1 点。可用[挑战件](./测试样件/F88_OptBenchmark.CATPart)和[点线件](./测试样件/F88_DegenerateAndWire.CATPart)的副本检查。空集和含草图的图形集会报错。
- 姿态由有限采样和多起点搜索近似确定，无法保证任意零件的全局最小体积。尺寸取自原几何六向极值。结果是快照，源几何变化后需重算。隔离复制会占用系统剪贴板。程序不会自动保存，放弃修改关闭也会丢失文档中其他未保存的编辑。

[自动验证](./验收记录/自动验证.md) · [人工验收清单](./验收记录/人工验收清单.md) · [立项方案](./立项方案.md)
