# F88 自动近似最小包络生成 · v0.5

在 CATIA V5 的单个 CATPart 中，选择实体（Body）或几何图形集（HybridBody），估计紧凑的摆放方向，再沿三个正交方向测量原几何两侧的极值。结果是可测量的线框快照、尺寸参数和局部轴系。几何更新后需要重新生成。算法不保证任意曲面都能达到全局最小体积。

本版在 V5-6R2023 B33 中文界面验证，尚未发布。建议先把[斜块](./测试样件/F88_SkewBlock.CATPart)、[挑战件](./测试样件/F88_OptBenchmark.CATPart)或[退化与线框件](./测试样件/F88_DegenerateAndWire.CATPart)复制到自己的临时目录，打开副本操作。

## 首次添加宏库

1. 在 CATIA 中进入 **工具 → 宏 → 宏…**（Alt+F8），打开 **宏库…**。
2. 库类型选 **目录**，选择 **添加现有库**，定位到本项目的[源码目录](./源码/)，确认并关闭宏库窗口。
3. 每次只运行下列一个入口。使用 Python 时须保留同目录下的主宏和 Python 文件。若机器同时开了多个 CATIA 会话，先确认 COM 连接的是目标会话，检查控制台列出的对象名再确认。

## F88_AutoBoundingBox.CATScript

[单文件宏](./源码/F88_AutoBoundingBox.CATScript) · v0.5 · 入口 `CATMain`。适用于活动 CATPart，依赖 CATIA 的 HybridShape、SPA 测量和 VRML 导出能力。只使用此宏时不需要 Python。

- 在树中选中 `Skew_Block_120x60x35`，通过上述宏库运行。也可先运行宏，在 `Select one or more bodies or geometrical sets.` 提示下选择并完成选择。Esc 退出。
- 单选时核对 `Find a compact bounding box for …?`，确定后生成 120 × 60 × 35 mm 盒，取消不会写入。
- 多选时按首次出现顺序去重。选 **是** 生成一个总包络，选 **否** 逐个生成，选 **取消** 不写入。以四面体和 L 件为例，联合结果以 `Skew_Tetrahedron_100_Plus1_` 开头。逐项遇错会停止，保留已成功项并列出失败、未处理项。
- 默认标准精度。自动化入口 `BuildAutoBox(doc, target)` 与原调用兼容，`BuildAutoBoxMulti(doc, targets, combined, highPrecision)` 接受单对象或对象数组。传 `True` 开启高精度，菜单默认值由 `MENU_HIGH_PRECISION` 控制。
- 按下方说明核对结果，使用 **文件 → 另存为** 保存新 CATPart。宏不自动保存。

## F88_AutoBoundingBox.py

[Python 程序](./源码/F88_AutoBoundingBox.py) · v0.5 · 入口 `main()`，自动化接口 `create_box`。适用于活动 CATPart。使用现有项目 `.venv`，依赖 [NumPy、SciPy 和 pywin32](./源码/requirements.txt) 以及同目录主宏。Python 文件无需单独添加宏库。需要从 CATIA 发起时，按上文添加目录并运行下节启动宏。

在 CATIA 树中预选一个或多个目标，在项目根目录的 PowerShell 中执行以下命令。

```powershell
& .\.venv\Scripts\python.exe -B -X utf8 .\源码\F88_AutoBoundingBox.py
```

单选输入 `y` 确认，直接回车取消。多选输入 `c` 联合或 `e` 分别生成，直接回车取消。也可指定 `--mode combined` 或 `--mode each`，随后按 `y/N` 确认。可追加 `--precision high`。控制台打印尺寸、体积及耗时。以斜块为例，预期体积为 252,000 mm³。核对后在 CATIA 中另存。更多示例见[方案二使用说明](./方案二使用说明.md)。

## F88_StartPython.CATScript

[启动宏](./源码/F88_StartPython.CATScript) · v0.5 · 入口 `CATMain`。适用于活动 CATPart，依赖 Windows Script Host 与上节的 Python 环境。按上文添加目录宏库，在树中预选斜块或同时预选四面体和 L 件，运行启动宏。它会异步打开控制台，按上节输入，结果直接写回原窗口。看到 `按 Enter 关闭窗口。` 后按回车，回到 CATIA 检查线框和参数，按需另存。

## 结果核查与限制

| 几何维度 | 线框 | 同名局部轴系 | Volume |
|---|---|---|---|
| 三维 | 8 点、12 棱 | 有 | L × W × H |
| 共面 | 4 点、4 边 | 有 | 0 |
| 共线 | 2 点、1 边 | 无 | 0 |
| 单点 | 1 点 | 无 | 0 |

- 图形集与参数集同名，格式为 `名称_L…_W…_H…_mm`，非法字符转为下划线，重名依次追加 `_2`、`_3`。参数集含降序的 `Length_X`、`Width_Y`、`Height_Z` 和包络体积 `Volume`。长度单位为 mm。CATIA 可按显示精度显示 m³，读取原始 `Volume.Value` 后乘 10⁹ 得 mm³。
- 右手轴系原点为最小角点，X、Y、Z 沿长、宽、高正向。新轴系不设为当前轴系。轴系引用输出点和棱，删除一组结果时应先处理对应轴系。
- 空实体、空集、含草图的集合、无限平面和已识别的无限直线会被拒绝。请先修剪成有界几何。多体、可疑可见性或已有线框会触发隔离导出，耗时可能明显增加，过程中请勿切换文档或操作剪贴板。
- 本版不加毛坯余量，不生成实体盒，不提供批量报表。需要放弃结果时，关闭不保存也会丢弃该文档其他未保存编辑。

[立项方案](./立项方案.md) · [机器验证](./验收记录/自动验证.md) · [人工验收清单](./验收记录/人工验收清单.md)
