# F88 v0.5 复验程序

这是验收工具，独立于[交付源码](../../源码/)。在项目根目录执行，使用项目的 `.venv\Scripts\python.exe`。所有样件按只读管理，脚本通过 TemporaryDirectory 生成测试副本。复跑会更新当前目录所在项目的记录、截图及结果件，保留本次证据时请使用工作区副本。

- [static.py](./static.py) 核对源文件、归档和基准件哈希，检查 WRL 词法、退化投影及五次冷启动。[numerical.py](./numerical.py) 对照全点二维凸包和随机旋转盒。
- [common.py](./common.py) 管理 COM 会话、独立临时副本、45 秒单次调用超时和归档加载。通常使用默认活动 CATIA。多个项目同时自动化时，本次机验用环境变量 `F88_TEST_MONIKER` 指向临时注册的本机测试会话连接，测试结束即注销。复验时可只打开一个空闲 CATIA，不设置该变量。
- [Inspect.CATScript](./Inspect.CATScript) 只提供无交互的复验函数。[checks.py](./checks.py) 回读角点、轴系、体积，独立测量六向极值。它们不属于用户宏库。
- [matrix.py](./matrix.py) 的参数 `0 3 pads foil 2 1 errors each high` 依次覆盖斜块、弯管、三凸台、超薄板、挑战件、退化件、异常、逐项和精测。参数 `base0 base3 base2` 对应只读归档。仅在准备重建记录的副本里使用 `init`。
- [safety.py](./safety.py) 核对三次命名、仅轴系占名、远端可见点、激活轴、告警与刷新恢复，以及写入体积后的注入失败。[repeat.py](./repeat.py) 的参数 `3` 表示每个计时项目用三个新副本。
- [interactive.py](./interactive.py) 在默认 COM 会话中通过管道测试 Python 输入和启动宏的无弹窗函数。请独占活动会话，保持选区不变。脚本不会调用宏菜单。
- [idle.py](./idle.py) 与 [idle_ab.py](./idle_ab.py) 依次运行，单独留存无其他自动化负载时的复测。起始状态要求窗口数为零。[audit.py](./audit.py) 离线检查已有机验明细、返回状态、原始值与成果文件。
- 若外部调用超时，先检查 CATIA 是否仍在运行该调用，确认临时副本和临时窗口归属再处理。不要在交互文档上执行清理。

结果见[自动验证](../自动验证.md)。
