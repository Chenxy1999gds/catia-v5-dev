# F12 塑料件加强筋、卡扣与定位柱 UDF 特征库批量种植

## F12_PlasticFeatureBatchPlant.CATScript · v0.1

在已加厚的饰板内壁布置加强筋、定位柱和卡扣。每批选一个安装面、一组中心点和一种特征，在预览中确认后写入当前 **CATPart**。可在同件上分批种植。先用[平板副本](测试样件/F12_PlanarPlasticPlate.CATPart)练习，或直接打开[综合结果](验收记录/机验产物/F12_Case3_Mixed_Flange.CATPart)检查结构树。

**环境**　已在 CATIA V5-6R2023 B33 SP4 中文界面机验。内置模式仅需 CATIA 的零件设计、曲面、测量和公式能力及 Windows 自带脚本组件，零外部模板依赖，无需安装 Python、Excel、插件或另购模板库。外部模式另需已封装的 CATPart 模板和站点相应的知识工程许可。菜单实测与自定义模板验收见[人工验收清单](验收记录/人工验收清单.md)。

### 第一次加载与一次完整操作

1. 将只读样件复制到工作目录，解除**副本**的只读属性。打开副本，确认主实体已更新。已有未保存工作时先另存。
2. 按 `Alt+F8`，选择「宏库」→ 类型「目录」→ 添加[源码目录](源码/)。在列表选择 [F12_PlasticFeatureBatchPlant.CATScript](源码/F12_PlasticFeatureBatchPlant.CATScript)，运行入口 `CATMain`。
3. 在「请选择安装面、参考曲面或平面」点平板上表面，也可从树中选 `GS_Support / Ref_MountingSurface`。实体 Face 取所属 Body，单独的曲面或平面默认取 `Part.MainBody`。安装面应与实体外边界重合。
4. 在「请选择中心点或几何图形集，多选后确认」选择 `GS_CrossRib_Pts` 并完成多选。可按 Ctrl 选多个点，或预选安装面和点集后再启动，已选步骤会跳过。几何图形集会递归展开，忽略线、面和空子集。同一对象只处理一次，不同点间距小于 0.5 mm 时整批拦截。
5. 输入类型 `1`，第二框保留默认值，或只输入 `H=9;Angle=30`。用半角分号分隔，长度用 mm，角度用度，数字用小数点，内置参数不带单位。核对中文预览中的实体、数量、方向、尺寸、组装及圆角，再点「确定」。选面、选点、任一输入框或预览取消均不写模型。
6. 默认生成 3 个十字筋和 3 个 R0.5 根部圆角。再对 `GS_LocatingBoss_Pts` 和 `GS_SnapFit_Pts` 分别运行类型 `2` 和 `3`。复现[平板机验产物](验收记录/机验产物/F12_Case1_Planar_All.CATPart)时，分别对两个柱点输入 `ID=3.6` 与 `ID=0`。截图和留存件为便于辨认已把筋、柱、扣分别着蓝、橙、绿色，脚本本身沿用模型配色。
7. 核对更新状态、键和钩的朝向、根部及外观面，再「另存为」。文档始终留给操作者检查，宏不会保存。放弃修改关闭会同时丢失该文档内其他未保存编辑。

**操作提示**　B33 的轴系需通过 CATIA 剪切、粘贴移到各自参考集，正式写入会替换剪贴板内容。请先保存需要保留的剪贴板内容，运行期间不要切换活动文档或复制粘贴。只读预览不使用剪贴板。

### 四种输入模式

**1　十字加强筋 · CROSS_RIB**

```text
L=24;W=24;T=1.2;H=10;Draft=1.0;R=0.5;Angle=0;Dir=NORMAL;Assemble=1
```

`L/W` 是局部 X/Y 跨长，均须大于筋厚 `T`。十字闭合轮廓由双向 Pad 和侧壁 Draft 构成，根部按浸入量补偿。顶厚约为 `T − 2H tan(Draft)`，须大于 0.01 mm。通用装饰件可从壁厚的 50%～60% 试算筋厚，结合树脂流动性、皮纹、交叉处积胶和背面缩印评估。基准件的 1.2/3.0 为 40%，高 10 mm，用于几何验收，量产前要复核充模与顶出。参阅 [Protolabs 注塑设计基础](https://www.protolabs.com/resources/design-tips/injection-molding-basics/) 和 [Fictiv 筋设计指南，第 18 页](https://www.fictiv.com/wp-content/uploads/2021/07/IM-Design-Guide-ebook.pdf#page=18)。

**2　防错定位柱或销 · LOCATING_BOSS**

```text
OD=8.0;ID=3.6;H=16;KeyW=1.8;KeyL=2.2;Chamfer=1.0;Draft=1.0;R=0.6;Angle=0;Dir=NORMAL;Assemble=1
```

`OD` 为根部外径，`0 ≤ ID < OD − 1.2`。非零 ID 形成由顶端开口的减胶盲孔，孔底高于安装点 `0.05H`，默认深 15.2 mm。实心销用 `ID=0`。键沿局部 +X 伸出 `KeyL`，宽 `KeyW`，高 `0.65H`，任一键尺寸为零时省略。导向倒角 `Chamfer` 可为零，须小于 `0.34H`，拔模并倒角后仍须留出孔口环壁。检查局部堆胶、配合间隙、螺钉规格及孔底到外观面的余量。

**3　悬臂弹性卡扣 · SNAP_FIT**

```text
W=8.0;Tbase=2.0;Ttip=1.4;H=15;Hook=1.8;HookH=3.5;Lead=30;Ret=80;Draft=0.5;R=0.6;Angle=0;Dir=NORMAL;Assemble=1
```

局部 XZ 轮廓沿 ±Y 等距拉伸，宽 `W`，根厚 `Tbase ≥ Ttip > 0`，钩头向 +X 伸出 `Hook`。钩高 `0 < HookH < H`。导入角 `5° < Lead < 80°` 和保持角 `45° ≤ Ret ≤ 95°` 相对生长轴量取，钩高须容纳两段斜面及其间的短直边。用 `Angle=180` 对调钩向。量产前核算允许应变、装配挠度、疲劳及滑块或斜顶退出空间。

**共用控制与边界**

- `H` 是沿局部 Z 的正高度。`Draft` 为单边拔模角，范围 0～15°，还需保证收顶后有正厚度。`Angle` 绕局部 Z 旋转。用 `Dir=NORMAL` 随面，或用 `+Z/-Z/+X/-X/+Y/-Y` 指定出模轴。宏用 ±0.5 mm 探针选择空气侧，因此轴的正负号可能自动调整；平行于安装面的方向会被拦截。追加 `,FLIP` 在自动判向之后反转。装配反向特征若有穿壁风险会停下，独立体可用于方向试排。
- 可追加 `BaseEmbed=0.8`。内置模式按中心和轮廓采样检查浸入，必要时每次增加 0.15 mm，最多增加 1.2 mm，并检查往壁内再深 0.15 mm 的余量。强曲率、小圆角、复杂多壁和临近孔洞仍需剖切复核。采样不能证明任意形状处处不穿刺。
- `Assemble=0` 留独立体并跳过根圆角。`Assemble=1` 组装到目标体。仅处理本次组装产生且中点离安装面小于 0.15 mm 的边。`R=0` 不倒圆角。参数集中的 `FilletStatus` 分别以 `FULL / REDUCED / SKIPPED / OFF` 表示足额、减半、移除失败圆角、未启用。减半或跳过时须检查局部空间。
- 每点创建 `F12_PlasticPlant_Refs / F12_Ref_<类型>_<序号>`，含 `P_proj`、`SurfaceNormal`、`GrowthDirection` 和 `F12_Axis_*`。参数集 `F12_Params_*` 保存来源、版本、方向、组装和圆角状态。展开 `F12_Assemble_*` 可见独立体及其草图。参数与关系未显示时可在零件基础结构的显示选项中打开。
- 用参数集的 `H`、筋厚、柱径、卡扣尺寸、拔模角及 `RootFilletR` 等已关联尺寸驱动特征，修改后执行更新并复核外观面。方向、旋转、来源、开关和状态用于记录创建条件。增删孔或键、更换安装面、重定向时应重新种植。修改公式输入后不会自动重跑防穿刺检查。
- 遇错即停。`Done` 是已成功项，`Failed` 是失败点，`Pending` 是未处理项。当前点生成对象按逆序清理。出现 `CLEANUP` 时请核查残留项，勿直接覆盖原件。已执行过建模再回滚时，CATIA 可能仍将文档标为已修改。

**4　企业 UDF / PowerCopy · UDF_TEMPLATE**

```text
File=D:\Library\Plastic.CATPart;Name=Boss_PC;SurfIn=MountingSurface;PtIn=CenterPoint;DirIn=;Params=;Assemble=1;R=0.5;Mode=FACTORY
```

1. 在单独的模板 CATPart 建一张安装面、一个定位点和按需使用的方向线。令特征仅依赖这些外部参考和模板参数。需要自动组装时每次输出一个独立正实体 Body，底端与壁体有受控交叠。模板自行管理方向、浸入和孔底安全。
2. 在零件设计或 Product Knowledge Template 中创建 PowerCopy 或用户自定义特征，选取所需草图、特征、关系和输出体。将保留的外部输入依次命名为 `MountingSurface`、`CenterPoint`，可选方向线命名为 `GrowthDirection`。在参数页发布可覆盖的长度，例如 `Height`、`Radius`。给定义命名并保存，关闭库文件。
3. 把示例路径和定义名换成实际值。槽名不同可改 `SurfIn/PtIn/DirIn`，有方向线时填 `DirIn=GrowthDirection`。参数例为 `Params=Height=12mm,Radius=0.5mm`，按发布名精确匹配并带单位。不要在路径或名称中使用分号。安装面、中心点必填。
4. `FACTORY` 用一个工厂循环实例化 PowerCopy 或 UDF。`ADD` 只适用于 UDF，通过只读模板引用逐点调用 AddInstance。已直接在目标体内创建的特征不会再次组装。自动组装和根圆角仅衔接新独立体。先在可放弃副本单点确认，再试多点。外部模板可能还生成自定义关系或容器，失败时应逐项核查。
5. 本机已验证工厂获取、模板不存在、定义名不存在和不匹配的真实 UDF 输入槽。符合上述约定的企业模板正向实例化、覆写和组装仍待实测。

### 无弹窗调用

| 入口 | 参数与返回 |
|---|---|
| `ProbeVersion()` | 返回 `v0.1` |
| `BatchPlantPlasticFeaturesNoUI(targetBodyName, supportName, pointsSpec, featureType, paramSpec, dryRun)` | 目标体名为空时自动取目标。点名或集名可用逗号分隔。最后一项为布尔值，True 只读预检，False 写入。返回前缀为 PREVIEW、OK 或 ERROR。 |
| `BatchPlantUdfTemplateNoUI(targetBodyName, supportName, pointsSpec, templateFile, templateName, inputMapSpec, paramOverrideSpec, autoAssemble, rootFilletR, protoMode)` | 直接执行外部模板。映射例为 `SurfIn=MountingSurface;PtIn=CenterPoint;DirIn=`，覆盖串例为 `Height=12mm,Radius=0.5mm`。需预览可用上一入口指定 UDF_TEMPLATE 和完整参数串。 |

```vb
BatchPlantPlasticFeaturesNoUI("PartBody","Ref_MountingSurface","GS_CrossRib_Pts","CROSS_RIB","Angle=0",True)
```

### 样件与记录

| 只读基准件 | 练习内容 |
|---|---|
| [平板](测试样件/F12_PlanarPlasticPlate.CATPart) | 160 × 120 × 3 mm，顶面 Z=3，底面 Z=0。筋 3、柱 2、扣 2。 |
| [双曲率饰板](测试样件/F12_CurvedTrimShell.CATPart) | 180 × 120 mm，厚 2.8 mm。选择 `Inner_MountingSurface` 与 `GS_CurvedRib_Pts` 或 `GS_CurvedBoss_Pts`。用 `Outer_ClassA_Surface` 核对外侧。 |
| [带框综合饰板](测试样件/F12_MixedFullFeatureDemo.CATPart) | 3 mm 底板、2.8 mm 翻边，点集同平板，每组 2 点。 |
| [边界件](测试样件/F12_EdgeCasesAndValidation.CATPart) | 有效组、空集、纯线、近点、越界、薄壁和逐点止损。 |

[自动验证与截图](验收记录/自动验证.md) · [人工验收清单](验收记录/人工验收清单.md) · [四个可重开产物](验收记录/机验产物/)
