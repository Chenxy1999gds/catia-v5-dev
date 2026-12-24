# F91 零件装配定位

## F91_AssemblyPartPositioning.CATScript v0.1

在 CATIA V5 的已加载 `.CATProduct` 中，用一个现有零件实例对齐多个目标实体。每个目标实体应与种子零件的主实体具有相同的三维几何，且具有稳定可区分的惯性主轴。宏把原种子定位到首个目标，并在其直属父级下复制引用以定位其余目标。计算考虑目标所在零件的各级装配位姿、种子主实体在零件内的偏移以及种子父级的装配位姿。

### 安装与运行

1. 在 CATIA 中用「工具 → 宏 → 宏」打开宏对话框，进入「宏库」，类型选「目录」，添加本项目的 [源码](源码/) 目录。
2. 在设计模式打开工作装配，确保目标和种子零件的 CATPart 已加载。从宏对话框选择 [F91_AssemblyPartPositioning.CATScript](源码/F91_AssemblyPartPositioning.CATScript)，运行 `CATMain`。
3. 展开结构树，多选目标 `Body`，点击多选确认。选择一个种子零件实例。可按 Esc 退出选择。
4. 核对「步骤 3：核对定位预览」中的目标数、新增数、种子所在装配和告警。点「确定」执行，点「取消」退出。
5. 在结构树核对实例数量，在 3D 视图核对重合。检查后选择保存、另存或关闭。关闭时若放弃保存，该文档中其他未保存的编辑也会丢失。

例如，把 [五文件样件](测试样件/) 一起复制到工作目录，清除工作副本只读属性，先打开两个零件和两个子装配，再打开 `F91_AssemblyPositioning.CATProduct`。依次选择 `F91_SourceSubAsm.1/F91_MultiBodySource.1` 下的 `Body_Pos1` 至 `Body_Pos4`，再选 `F91_TargetSubAsm.1/F91_SeedBracket.1`。确认后目标子装配从 1 件变为 4 件。

宏基于 SPAWorkbench 测量实体惯性和顶点。对称、主惯性矩接近或体积不一致时，预览会告警。告警情况下应核查方向和实际几何。预览会清除宏使用的装配选择集。自动执行入口 `ProbeVersion()`、`PreviewBatchPositionSilent(doc, bodySpecsCsv, seedPath)` 和 `RunBatchPositionSilent(doc, bodySpecsCsv, seedPath)` 供 COM 使用，路径由实例名按 `/` 分隔，目标以 `实例路径::Body名` 表示，多项以逗号分隔。宏依赖 CATIA V5 的产品结构与 SPA 自动化接口，验证环境为 V5-6R2023 B33 SP4。

[自动验证](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md)

