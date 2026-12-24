# F92 曲面展平

## F92_SurfaceUnfold.CATScript · v0.1

将装配状态的泡棉贴合面、垫片和保护膜展成可编辑的平面曲面、模切轮廓和矩形毛坯。可按指定厚度另建平片实体。宏只处理活动 **CATPart**，保留原几何，不自动保存。基准环境为 Windows 上的 CATIA V5-6R2023 B33 SP4。

### 首次加载与运行

1. 先将下方只读样件复制到工作目录，去掉副本的只读属性，在 CATIA 中打开副本。
2. 按 `Alt+F8`，点「宏库」，库类型选「目录」，添加本项目的 [源码目录](源码/)。在宏列表选择 [F92_SurfaceUnfold.CATScript](源码/F92_SurfaceUnfold.CATScript)，运行入口为 `CATMain`。
3. 可以先按住 Ctrl 预选。也可按「请选择曲面、实体面、几何图形集或有序几何图形集，完成后确认。」多选。逐级收集集合中可见、有面积的曲面，跳过隐藏构造集、点、线和草图。实体只选同一贴合侧的具体面，避免同时选内壁、端面和外壁。只选整个 Body 会收到中文选面提示。
4. 在同一个输入框填 `编号[,厚度mm[,求解模式[,中性层偏置mm]]]`，使用半角逗号和小数点。默认 `1`，厚度和偏置均默认 0，求解模式默认 `AUTO`。输入 `3` 时再选参考平面或平面面片。输入无效、取消输入或选面时按 Esc 均退出。
5. 核对「输入面数」、偏置前的「总面积」、目标模式、厚度和带符号的偏置。选择「确定」后才展平。若提示「检测到闭合套筒」，选「是」并点选连接两端的撕裂边线，或选「否」自动找最短网格路径。预览取消、剖缝取消或手选撕裂边时按 Esc 均不生成结果。
6. 核对弹窗和下表中的几何、参数。按需保存或另存为。放弃修改关闭会同时丢失该文档中的其他未保存编辑。

| 输入示例 | 适用场景 | 输出位置 |
|---|---|---|
| `1` | 默认下料，单曲、尖角或圆角折弯 | XY 平面、长边沿 +X，矩形左下角从原点起排 |
| `1,3.0` | 厚 3 mm 的泡棉，选择贴合侧的连续面 | 同上，并生成 3 mm 平片实体 |
| `1,3.0,AUTO,-1.5` | R13 外侧三面向内取 1.5 mm 中性层，详见下节 | XY 下料，另建 3 mm 平片实体 |
| `2,3.0,AUTO` | 原地对比曲面与平片 | 过三角网格面积重心，使用面积加权法向和种子三角形方位，不做外接框摆正 |
| `3,0,HINGE` | 在指定平面上展平可展面 | 参考平面局部 U、V 基，长边沿 +U |
| `1,0,ARAP` | 强制使用自由面迭代求解 | XY 平面摆正，记录拉伸和收缩 |

`AUTO` 先检查内点角亏、对偶树闭合偏差和翻转。可展面用刚性铰链展开及少量微调，双曲自由面自动切换 ARAP。`HINGE` 在不满足可展条件时返回 `NOT_DEVELOPABLE`。不相连的片在 XY 或自定义平面依次沿 +X 或 +U 排布，矩形净距 20 mm。原地切平面模式保留各自位置。

### 中性层偏置怎样选

厚度决定是否新建平片实体。偏置决定测量和展开哪一层，两项相互独立。偏置为 0 时直接使用所选面。正值沿 CATIA 曲面默认法向，负值沿反法向。多面偏置先在临时零件中以 0.01 mm 容差连接，再整体偏置。请选连续的一组面。分离片需分别偏置，过小圆角、尖角或自交可能使连接或偏置失败。

以折弯样件为例，按水平外面、R13 圆角、竖直外面的顺序选面。B33 实测传入 -1.5 mm 向内到 R11.5，展开长由 130.416 mm 降至 128.059 mm。两翼直段分别长 65 mm、45 mm，理论中性层长为 65 + 45 + 11.5π/2 ≈ 128.064 mm。传入 +1.5 mm 则向外到 R14.5。其他模型的面方向或连接方向可能不同，请按已知半径、面积或长度核实符号。宏不会按厚度自动推定中性层。

### 核对结果

| 结构树或参数 | 工程含义 |
|---|---|
| `F92_Unfold_<目标>_01` | 每个连通片一个几何图形集，同名参数集保存本次指标。重复执行递增编号，隐藏的 `Aux_Construction` 存放依赖几何。 |
| `Unfolded_Surface` | 青绿色平面曲面。沿外圈填充后逐孔分割，以保留面积校核方向。失败时撤掉该孔的分割与构造线，用闭合折线重试。 |
| `Unfolded_Boundary` | 橙色、线宽 3，包含外圈和最终用于分割的内孔。直边用直线，圆角和曲段优先用样条。与矩形重合时会看到叠加的虚线。 |
| `FlatBlank_Rect` | 青灰虚线最小外接矩形。`FlatLength_mm`、`FlatWidth_mm` 为网格外圈包络长、宽。 |
| `F92_FlatSolid_<目标>_01` | 厚度大于 0 时创建的独立实体。厚度为用户指定值，沿重建平面一侧加厚。 |
| `Area3D_CAD_mm2`、`Area3D_Mesh_mm2`、`MeshArea2D_mm2`、`Area2D_mm2` | 依次为 CAD 实测面积（非零偏置时取中性层）、离散 3D 面积、展平三角形面积和 CATIA 实测重建面积。 |
| `AreaDistortion_Pct`、`MeshAreaDistortion_Pct` | 分别为重建面积相对本次 CAD 面积、2D 网格相对 3D 网格的有符号百分比。偏差为正表示面积增大。 |
| `MaxEdgeStretch_Pct`、`MaxEdgeShrink_Pct` | 网格边最大伸长和缩短幅度，均用正值表示。面积误差小也可能有局部拉伸。 |
| `NeutralOffset_mm`、`ThicknessRestored_mm` | 带符号的测量层偏置和实际要求恢复的厚度，单位 mm。 |
| `MaxDistortion_Point` | 当 `MaxLocalDistortion_Pct`（最大伸长或缩短幅度）或面积偏差绝对值超过 2% 时，`DistortionWarning` 和 `HasDistortionPoint` 均为 True。红点位于最差边所属三角形的重心，`MaxDistortionCoord_mm` 为展平后世界坐标。请优先复核附近的起皱、拉裂风险和是否要加切口。 |
| `Initialization`、`SolverIterations` | 初值和实际迭代次数。铰链初值翻转或闭合差过大时先试自由边界 LSCM，仍有翻转时回退 Tutte。自由面 ARAP 上限为 50 轮，达到上限时应结合局部畸变复核。 |
| `HoleCount`、`Perimeter2D_mm`、`FlatnessMaxZDev_mm` | 孔数、外圈与内孔实测总周长、原生结果平面相对目标矩形四角的最大法向距离。 |
| `Summary`、`UnfoldModeUsed`、`SeamMode` | 中文摘要、实际求解模式、无剖缝或指定／自动剖缝。 |

### 许可、精度与适用范围

- 以 HD2 为默认许可，使用 GSD、PDG、COM 和知识工程参数接口。脚本自带网格与数值计算，不调用 DL1 展开或钣金接口。仅依赖 CATIA 和 Windows 内置脚本组件，无需另装 Python、插件或求解器。
- 曲面在临时 CATPart 内隔离。多张实体面按所属载体复用一次复制和一次面表测量。以面积和重心匹配并做无传播提取，重心距离小于 0.01 mm 的候选若不唯一，再按 0.001 mm 筛选。仍不唯一时返回 `AMBIGUOUS_BREP`。复制会占用系统剪贴板。
- VRML97 目标弦高取输入总面积平方根的 0.0005 倍，限制在 0.01～0.25 mm。已有精度更细时保留原值。隔离完成后清理临时文档和文件，恢复文件警告及三维精度。面积用于校验尺度。
- 0.01 mm 网格焊接要求两侧共边顶点相符。极窄间隙、不同采样的接缝、重合面、非流形或自交输入可能分片或报错。单个源特征含多个分离片时，按各片网格面积比例分摊该特征的 CAD 总面积。为逐片取得精确 CAD 面积，请分别选择独立曲面。
- 闭合套筒可带侧孔。指定母线须连接两个开口，按长度自适应采样 16～64 段。自动模式先试周长最大的两环，剖缝未消除绕行误差时再试其他环对。剖缝沿网格边通过，须复核其与侧孔的距离。完全封闭的壳体需要先在 CATIA 中开口。平均法向近零时，原地切平面采用种子面法向。
- 单圈的橙色轮廓是从合并曲线创建的显式曲线，多圈为 Join。结果与装配态源面无关联，修改源面后应重新运行。手工调整辅助几何后也应复核显式轮廓、包络框与参数。
- 双曲面通常需要材料拉伸或压缩。宏给出几何展平估计，不含材料本构、预压、胶层和回弹补偿。投产前应核对孔位、局部畸变、轮廓自交和材料试样。

### 无弹窗入口

`ProbeVersion()` 返回 `v0.1`。用 `SystemService.ExecuteScript` 调用以下函数，文档须为当前活动零件。此入口直接写入，自动化时请传入可写副本。

```vb
UnfoldSurfaceNoUI(doc, targetSpec, targetPlaneMode, customPlaneRef, solverMode, thicknessMm, tearEdgeSpecs, alignOBB)
UnfoldSurfaceExNoUI(doc, targetSpec, targetPlaneMode, customPlaneRef, solverMode, thicknessMm, tearEdgeSpecs, alignOBB, offsetMm)
```

- 原八参数入口等同于九参数入口的 `offsetMm=0`。有符号偏置只在末尾追加。例如 `UnfoldSurfaceExNoUI(doc, Array(face1, face2, face3), "XY", "", "AUTO", 3, "", True, -1.5)`。
- `targetSpec` 可为单个曲面、Face、HybridBody、OrderedGeometricalSet、对象数组或以 `|` 分隔的树节点名。名称应唯一。多张实体面传 `Array(face1, face2, face3)`，元素来自 `Selection.Item2(i).Value`，不要传整个实体。几何图形集按可见性收集，单独点名可用隐藏构造面。B33 对部分嵌套有序集不提供确定的显示状态，此时检查各子项。要排除某一面，可直接隐藏该面，或隐藏其可控的父集。
- `targetPlaneMode` 取 `XY`、`TANGENT` 或 `CUSTOM`。自定义模式传平面对象、引用或名称，其他模式传 `""`。`solverMode` 取 `AUTO`、`HINGE` 或 `ARAP`。厚度为非负毫米数。`alignOBB` 为布尔值，取 False 时保持求解坐标系方向，原地模式忽略该项。
- `tearEdgeSpecs` 可为空串、曲线或边对象、对象数组、曲线名称或 `AUTO_SEAM`。闭合套筒空串返回含 `SEAM_REQUIRED` 的 `ERROR|`。例如用 `"Foam_Sleeve", "XY", "", "AUTO", 0, "Seam_TearEdge", True` 作为文档后的 7 个参数。
- 返回 `OK|license=HD2|patches=...` 或 `ERROR|原因`。第一片的 `area3dCad`、`area3dMesh`、`area2d`、`areaErrPct`、`flatL`、`flatW`、`holes`、`flipped`、`resultSet` 等字段无前缀，后续各片带 `p2.`、`p3.` 等前缀。可通过 `neutralOffsetMm`、`localPct`、`worstCoord`、`warning`、`init`、`passes`、`holeFallbacks`、`guideSegments` 和 `sagTargetMm` 核查偏置、局部畸变、求解及重试。自由面还可核查 `startEnergy`、`lastEnergy`、`energyRelChange`、`converged`。最后一项表示是否触发能量相对变化小于 10⁻⁶ 的早停条件。达到迭代上限也可返回几何，需复核畸变。批量计算全部成功后才进入写入。若写入失败，停止后续写入并逆序清理本次新建对象，看到 `rollback=CHECK` 时请核查结果树后再决定是否保存。

### 样件与验收

- [圆弧、R10 折弯实体、G0 尖角和自定义平面](测试样件/F92_BentFoamStrip_Ruled.CATPart) · 选 `Foam_ArcStrip` 可得约 104.71 × 60 mm。实体的 R10 贴合侧外加厚 3 mm，机验选择 R13 外侧三个面。
- [带圆孔和矩形槽的垫片](测试样件/F92_GasketFilm_WithCutouts.CATPart) · 选 `Gasket_Film`，预期两孔。
- [斜置双曲保护膜](测试样件/F92_FreeformFilm_DoubleCurved.CATPart) · 选 `DoubleCurved_Film`，预期 ARAP。改选 `HighCurvature_Film` 可核对 LSCM 和红色预警点。
- [闭合套筒和母线](测试样件/F92_ClosedFoamSleeve_TearEdge.CATPart) · 选 `Foam_Sleeve`，撕裂边为 `Seam_TearEdge`。隐藏原筒，显示并选 `Sleeve_WithHole` 测试侧孔保留。
- [有序集圆角板](测试样件/F92_Ordered_RoundedPanel.CATPart) · 选 `OGS_Panels`，预期找到子集内的圆角板，100 × 60 mm，保留一个 Ø24 mm 孔。
- [自动验证、产物和截图](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md)
