# CATIA V5 二次开发工具集 (`catia-v5-dev`)

[![CATIA V5](https://img.shields.io/badge/CATIA-V5--6R2023%20(B33)-005386)](https://github.com/Chenxy1999gds/catia-v5-dev)
[![Scripts](https://img.shields.io/badge/Scripts-CATScript%20%7C%20Python%203.12-2ea44f)](./03_%E5%8F%91%E5%B8%83%E5%8C%85/README.md)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078d4)](https://github.com/Chenxy1999gds/catia-v5-dev)

面向机械与汽车结构设计工程师的 **CATIA V5 工程自动化宏脚本与几何处理工具库**，聚焦零件几何分析、结构树批处理、最小包络计算以及轻量化网格 / CGR 重建等高频工程场景。

仓库中的每一项正式发布功能均配套：
- 独立可运行的交付脚本（优先零依赖 `.CATScript`，复杂几何计算补充 Python + COM / OpenCASCADE 方案）
- 可复现的基准测试样件（`.CATPart` / `.stl` 等）
- CATIA 实机自动验证报告、3D 视图截图、操作说明与 **SHA-256** 交付校验记录

---

## 已正式发布功能

完整交付校验索引请查看 [**03_发布包/README.md**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/README.md)。

<!-- AUTO-RELEASE-TABLE:START -->
| 编号与名称 | 版本 | 适用文档 | 技术路线 | 核心功能简介 | 源码与验收 |
|---|---|---|---|---|---|
| [**F01 指定坐标系精准包围盒生成**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F01_%E6%8C%87%E5%AE%9A%E5%9D%90%E6%A0%87%E7%B3%BB%E7%B2%BE%E5%87%86%E5%8C%85%E5%9B%B4%E7%9B%92%E7%94%9F%E6%88%90/README.md) | `v0.1` | `CATPart` | CATIA V5 / CATScript | 基于选定 Body/HybridBody 及参考坐标系自动计算极值，生成完整线框包围盒与长宽高参数；用于毛坯下料尺寸评估、包装体积测算与模具初评。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F01_%E6%8C%87%E5%AE%9A%E5%9D%90%E6%A0%87%E7%B3%BB%E7%B2%BE%E5%87%86%E5%8C%85%E5%9B%B4%E7%9B%92%E7%94%9F%E6%88%90/) |
| [**F02 结构树特征与点集智能重命名**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F02_%E7%BB%93%E6%9E%84%E6%A0%91%E7%89%B9%E5%BE%81%E4%B8%8E%E7%82%B9%E9%9B%86%E6%99%BA%E8%83%BD%E9%87%8D%E5%91%BD%E5%90%8D/README.md) | `v0.1` | `CATPart` | CATIA V5 / CATScript | 按选中顺序或几何类型批量重命名特征、点/线/面，自动支持前缀定制与补零对齐（01/001），解决设计交付前结构树杂乱、规范检查不通过的痛点。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F02_%E7%BB%93%E6%9E%84%E6%A0%91%E7%89%B9%E5%BE%81%E4%B8%8E%E7%82%B9%E9%9B%86%E6%99%BA%E8%83%BD%E9%87%8D%E5%91%BD%E5%90%8D/) |
| [**F12 塑料件加强筋、卡扣与定位柱 UDF 特征库批量种植**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F12_%E5%A1%91%E6%96%99%E4%BB%B6%E5%8A%A0%E5%BC%BA%E7%AD%8B%E5%8D%A1%E6%89%A3%E4%B8%8E%E5%AE%9A%E4%BD%8D%E6%9F%B1UDF%E7%89%B9%E5%BE%81%E5%BA%93%E6%89%B9%E9%87%8F%E7%A7%8D%E6%A4%8D/README.md) | `v0.1` | `CATPart` | VBA / C# / EKL | 将符合注塑工艺规范的十字筋、防错定位销与弹性卡扣封装为 UDF/PowerCopy，工程师点选安装面与中心点即可批量实例化并自动完成布尔运算与根部圆角。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F12_%E5%A1%91%E6%96%99%E4%BB%B6%E5%8A%A0%E5%BC%BA%E7%AD%8B%E5%8D%A1%E6%89%A3%E4%B8%8E%E5%AE%9A%E4%BD%8D%E6%9F%B1UDF%E7%89%B9%E5%BE%81%E5%BA%93%E6%89%B9%E9%87%8F%E7%A7%8D%E6%A4%8D/) |
| [**F13 法规包络与外部突出物（R2.5 圆球滚检）自动校核**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F13_%E6%B3%95%E8%A7%84%E5%8C%85%E7%BB%9C%E4%B8%8E%E5%A4%96%E9%83%A8%E7%AA%81%E5%87%BA%E7%89%A9%E8%87%AA%E5%8A%A8%E6%A0%A1%E6%A0%B8/README.md) | `v0.2` | `CATPart / CATProduct` | Python / VBA | 根据整车安全法规（如外部突出物最小圆角 R2.5mm 或视野包络），自动生成包络校验球体与外饰件外表面执行批量曲率/干涉筛查，提前规避认证风险。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F13_%E6%B3%95%E8%A7%84%E5%8C%85%E7%BB%9C%E4%B8%8E%E5%A4%96%E9%83%A8%E7%AA%81%E5%87%BA%E7%89%A9%E8%87%AA%E5%8A%A8%E6%A0%A1%E6%A0%B8/) |
| [**F22 批量白底等轴测高清模型截图**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F22_%E6%89%B9%E9%87%8F%E7%99%BD%E5%BA%95%E7%AD%89%E8%BD%B4%E6%B5%8B%E9%AB%98%E6%B8%85%E6%A8%A1%E5%9E%8B%E6%88%AA%E5%9B%BE/README.md) | `v0.1` | `All` | CATScript (VBScript + WIA PNG) | 遍历文件夹内所有 CATPart/CATProduct，自动隐藏结构树与罗盘、切纯白背景、等轴测居中全屏截图并压缩为 PNG，专供 BOM 附图与评审 PPT。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F22_%E6%89%B9%E9%87%8F%E7%99%BD%E5%BA%95%E7%AD%89%E8%BD%B4%E6%B5%8B%E9%AB%98%E6%B8%85%E6%A8%A1%E5%9E%8B%E6%88%AA%E5%9B%BE/) |
| [**F23 装配体线性自动爆炸视图生成**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F23_%E8%A3%85%E9%85%8D%E4%BD%93%E7%BA%BF%E6%80%A7%E8%87%AA%E5%8A%A8%E7%88%86%E7%82%B8%E8%A7%86%E5%9B%BE%E7%94%9F%E6%88%90/README.md) | `v0.2` | `CATProduct` | VBA / CATScript | 选定结构树或3D视口多个零部件，支持沿全局轴、基准件局部轴或任意向量，在增强场景（Enhanced Scene）中按固定步距或只读包围盒净间隙自动防干涉排布爆炸视图，支持已有场景多轴增量叠加及沿轴自动排序与共面同层聚类，主装配名义坐标无损。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F23_%E8%A3%85%E9%85%8D%E4%BD%93%E7%BA%BF%E6%80%A7%E8%87%AA%E5%8A%A8%E7%88%86%E7%82%B8%E8%A7%86%E5%9B%BE%E7%94%9F%E6%88%90/) |
| [**F33 基于标准的塑料件公差自动标注**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F33_%E5%9F%BA%E4%BA%8E%E6%A0%87%E5%87%86%E7%9A%84%E5%A1%91%E6%96%99%E4%BB%B6%E5%85%AC%E5%B7%AE%E8%87%AA%E5%8A%A8%E6%A0%87%E6%B3%A8/README.md) | `v0.1` | `CATDrawing` | VBA / C# | 参照 ISO 20457 按材料推荐公差等级，智能区分模具相关/非模具相关线性尺寸并批量施加一般公差；极易改造为企业国标（GB/T）公差自动标注工具。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F33_%E5%9F%BA%E4%BA%8E%E6%A0%87%E5%87%86%E7%9A%84%E5%A1%91%E6%96%99%E4%BB%B6%E5%85%AC%E5%B7%AE%E8%87%AA%E5%8A%A8%E6%A0%87%E6%B3%A8/) |
| [**F43 工程图尺寸线自动对齐、间距整理与规范核查**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F43_%E5%B7%A5%E7%A8%8B%E5%9B%BE%E5%B0%BA%E5%AF%B8%E7%BA%BF%E8%87%AA%E5%8A%A8%E5%AF%B9%E9%BD%90%E9%97%B4%E8%B7%9D%E6%95%B4%E7%90%86%E4%B8%8E%E8%A7%84%E8%8C%83%E6%A0%B8%E6%9F%A5/README.md) | `v0.1` | `CATDrawing` | CATScript (VBScript) | 自动对齐视图中杂乱错位的尺寸标注并按国标间距（如 7~10mm）均匀排布，同步排查未闭合公差、重叠文字与不规范小数位数。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F43_%E5%B7%A5%E7%A8%8B%E5%9B%BE%E5%B0%BA%E5%AF%B8%E7%BA%BF%E8%87%AA%E5%8A%A8%E5%AF%B9%E9%BD%90%E9%97%B4%E8%B7%9D%E6%95%B4%E7%90%86%E4%B8%8E%E8%A7%84%E8%8C%83%E6%A0%B8%E6%9F%A5/) |
| [**F54 DMU 空间干涉/间隙批量自动检查与截图报告导出**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F54_DMU%E7%A9%BA%E9%97%B4%E5%B9%B2%E6%B6%89%E9%97%B4%E9%9A%99%E6%89%B9%E9%87%8F%E8%87%AA%E5%8A%A8%E6%A3%80%E6%9F%A5%E4%B8%8E%E6%88%AA%E5%9B%BE%E6%8A%A5%E5%91%8A%E5%AF%BC%E5%87%BA/README.md) | `v0.2` | `CATProduct` | VBA / Python / C# | 调用 SPATypeLib Clashes 接口自动运行整机或指定子总成间的干涉、接触与安全间隙检查，提取干涉深度、涉及零件名并输出带自动截图的 Excel 评审报告。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F54_DMU%E7%A9%BA%E9%97%B4%E5%B9%B2%E6%B6%89%E9%97%B4%E9%9A%99%E6%89%B9%E9%87%8F%E8%87%AA%E5%8A%A8%E6%A3%80%E6%9F%A5%E4%B8%8E%E6%88%AA%E5%9B%BE%E6%8A%A5%E5%91%8A%E5%AF%BC%E5%87%BA/) |
| [**F55 装配体双版本 BOM 与 3D 几何差异对比着色**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F55_%E8%A3%85%E9%85%8D%E4%BD%93%E5%8F%8C%E7%89%88%E6%9C%ACBOM%E4%B8%8E3D%E5%87%A0%E4%BD%95%E5%B7%AE%E5%BC%82%E5%AF%B9%E6%AF%94%E7%9D%80%E8%89%B2/README.md) | `v0.1` | `CATProduct` | Python / C# | 自动比对新旧两版总成（含多级子装配）的 BOM 增删、版本号、质量/体积/表面积变化、质心偏移与位姿偏移，在不修改原装配的前提下生成独立 3D 对比场景（新增标绿、删除标红、变更标黄、未变更浅灰半透明，可选旧版变更虚影）并导出含前后 3D 截图的 Excel 评审报告。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F55_%E8%A3%85%E9%85%8D%E4%BD%93%E5%8F%8C%E7%89%88%E6%9C%ACBOM%E4%B8%8E3D%E5%87%A0%E4%BD%95%E5%B7%AE%E5%BC%82%E5%AF%B9%E6%AF%94%E7%9D%80%E8%89%B2/) |
| [**F57 一键隐藏全部辅助几何元素（点/线/面/草图/轴系）**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F57_%E4%B8%80%E9%94%AE%E9%9A%90%E8%97%8F%E5%85%A8%E9%83%A8%E8%BE%85%E5%8A%A9%E5%87%A0%E4%BD%95%E5%85%83%E7%B4%A0/README.md) | `v0.1` | `All` | VBA / Python | 利用底层语言无关 Selection.Search（精准限定点/线与曲线/平面与基准面/草图/轴系五类，不误藏实体与 3D 曲面）结合 VisPropertySet.SetShow，一键隐藏或按类筛选/恢复显示零件、整机或预选范围内的辅助几何元素，交付数模或评审截图前秒级清爽化。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F57_%E4%B8%80%E9%94%AE%E9%9A%90%E8%97%8F%E5%85%A8%E9%83%A8%E8%BE%85%E5%8A%A9%E5%87%A0%E4%BD%95%E5%85%83%E7%B4%A0/) |
| [**F59 3D DFM 工艺性辅助筛查（拔模/圆角/壁厚预警）**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F59_3D_DFM%E5%B7%A5%E8%89%BA%E6%80%A7%E8%BE%85%E5%8A%A9%E7%AD%9B%E6%9F%A5/README.md) | `v0.1` | `CATPart` | C# / CAA / Python | 通过遍历实体面法向、曲面曲率半径及抽壳/厚度参数，辅助筛查注塑件或压铸件中小于最小拔模角、过小圆角及壁厚突变区域，高亮标记并记录坐标。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F59_3D_DFM%E5%B7%A5%E8%89%BA%E6%80%A7%E8%BE%85%E5%8A%A9%E7%AD%9B%E6%9F%A5/) |
| [**F62 跨零件公差链（1D/3D Stack-up）关键尺寸自动提取**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F62_%E8%B7%A8%E9%9B%B6%E4%BB%B6%E5%85%AC%E5%B7%AE%E9%93%BE%E5%85%B3%E9%94%AE%E5%B0%BA%E5%AF%B8%E8%87%AA%E5%8A%A8%E6%8F%90%E5%8F%96/README.md) | `v0.1` | `CATProduct / CATPart` | Python | 按指定装配配合链路径自动提取各组成环零件特征的名义尺寸与上下偏差，直接导入 Excel 公差分析模板计算极值法（WC）与方和根法（RSS）累积公差。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F62_%E8%B7%A8%E9%9B%B6%E4%BB%B6%E5%85%AC%E5%B7%AE%E9%93%BE%E5%85%B3%E9%94%AE%E5%B0%BA%E5%AF%B8%E8%87%AA%E5%8A%A8%E6%8F%90%E5%8F%96/) · [免安装下载](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F62-v0.1) |
| [**F72 多格式模型静默批量转换导出（STEP/IGES/STL/PDF）**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F72_%E5%A4%9A%E6%A0%BC%E5%BC%8F%E6%A8%A1%E5%9E%8B%E9%9D%99%E9%BB%98%E6%89%B9%E9%87%8F%E8%BD%AC%E6%8D%A2%E5%AF%BC%E5%87%BA/README.md) | `v0.1` | `All` | Python / C# | 无人值守批量读取目录中的 3D 数模与工程图，一键导出 STEP、IGES、STL、3DXML、VRML 或 PDF/DWG，并按“图号-版本-日期”规则自动归档命名。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F72_%E5%A4%9A%E6%A0%BC%E5%BC%8F%E6%A8%A1%E5%9E%8B%E9%9D%99%E9%BB%98%E6%89%B9%E9%87%8F%E8%BD%AC%E6%8D%A2%E5%AF%BC%E5%87%BA/) · [免安装下载](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F72-v0.1) |
| [**F79 轻量级模块化 CATVBA 宏启动菜单**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F79_%E8%BD%BB%E9%87%8F%E7%BA%A7%E6%A8%A1%E5%9D%97%E5%8C%96CATVBA%E5%AE%8F%E5%90%AF%E5%8A%A8%E8%8F%9C%E5%8D%95/README.md) | `v0.1` | `All` | CATVBA | 无需部署 .NET 或外部运行环境，纯 CATVBA 实现的集中式菜单面板，可按工作模块归类挂载团队所有宏脚本，适合小团队快速起步。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F79_%E8%BD%BB%E9%87%8F%E7%BA%A7%E6%A8%A1%E5%9D%97%E5%8C%96CATVBA%E5%AE%8F%E5%90%AF%E5%8A%A8%E8%8F%9C%E5%8D%95/) |
| [**F88 自动近似最小包络生成**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F88_%E8%87%AA%E5%8A%A8%E8%BF%91%E4%BC%BC%E6%9C%80%E5%B0%8F%E5%8C%85%E7%BB%9C%E7%94%9F%E6%88%90/README.md) | `v0.6` | `CATPart` | 方案一：CATScript；方案二：Python + pycatia / trimesh | 只选实体或几何图形集，无需指定轴系。自动寻优定向包围盒姿态，再从原始几何计算极值。支持实体、点集和线框；按实际维度生成盒、矩形、线段或点。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F88_%E8%87%AA%E5%8A%A8%E8%BF%91%E4%BC%BC%E6%9C%80%E5%B0%8F%E5%8C%85%E7%BB%9C%E7%94%9F%E6%88%90/) · [免安装下载](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F88-v0.6) |
| [**F89 轻量化数据参数化**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F89_%E8%BD%BB%E9%87%8F%E5%8C%96%E6%95%B0%E6%8D%AE%E5%8F%82%E6%95%B0%E5%8C%96/README.md) | `v0.3` | `All` | Python + OCP + CATScript | CGR经临时Product导出VRML97并还原0.001缩放；OCP三层分级B-Rep重建（共面生长+圆柱拟合/自由曲面NURBS拟合/UnifySameDomain兜底）与纯CATScript直写STEP AP214双路线 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F89_%E8%BD%BB%E9%87%8F%E5%8C%96%E6%95%B0%E6%8D%AE%E5%8F%82%E6%95%B0%E5%8C%96/) · [免安装下载](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F89-v0.3) |
| [**F90 根据造型面推荐拔模方向**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F90_%E6%A0%B9%E6%8D%AE%E9%80%A0%E5%9E%8B%E9%9D%A2%E6%8E%A8%E8%8D%90%E6%8B%94%E6%A8%A1%E6%96%B9%E5%90%91/README.md) | `v0.1` | `CATPart` | CATIA V5 / CATScript | 对选定造型曲面/几何图形集/实体经临时隔离件导出VRML97提取三角面片与法向，结合斐波那契球面全局采样与多级局部寻优，按最小倒扣面积、欠拔模约束与最大最小拔模角推荐主拔模方向（对比平均法向与最优整车轴），自动生成质心点、方向线、参考平面、拔模坐标系、最差拔模预警点及参数集。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F90_%E6%A0%B9%E6%8D%AE%E9%80%A0%E5%9E%8B%E9%9D%A2%E6%8E%A8%E8%8D%90%E6%8B%94%E6%A8%A1%E6%96%B9%E5%90%91/) |
| [**F91 零件装配定位**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F91_%E9%9B%B6%E4%BB%B6%E8%A3%85%E9%85%8D%E5%AE%9A%E4%BD%8D/README.md) | `v0.1` | `CATProduct` | CATIA V5 / CATScript | 基于 SPAWorkbench 惯性主轴与顶点极值偏度校验法，只读提取目标 Body 全局位姿并补偿种子件局部重心偏移，自动将种子零件批量实例化并精准装配对齐到多个目标位置（无损源 Part 特征树）。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F91_%E9%9B%B6%E4%BB%B6%E8%A3%85%E9%85%8D%E5%AE%9A%E4%BD%8D/) |
| [**F92 曲面展平**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F92_%E6%9B%B2%E9%9D%A2%E5%B1%95%E5%B9%B3/README.md) | `v0.1` | `CATPart` | CATIA V5 / CATScript | 基于 CATPart 与默认 HD2 许可（零 DL1/Unfold 许可依赖），通过临时隔离导出 VRML97 三角网格与空间哈希焊接，对单曲/折弯/带内孔可展面采用线性时间对偶 BFS 铰链精确展开，对双曲自由面采用闭式 2x2 极分解 + 稀疏 PCG 的 ARAP 局部-全局等距展平，并支持 360° 闭合套筒沿撕裂边/最短母线剖开；结合 2D 最小外接矩形（OBB）自动摆正，利用纯 HD2 原生 GSD Fill + HybridSplit 挖孔重建严格解析平面曲面与模切轮廓，可选 PDG ThickSurface 复原平片泡棉实体并写入畸变率与下料尺寸参数集。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F92_%E6%9B%B2%E9%9D%A2%E5%B1%95%E5%B9%B3/) |
| [**F93 Body工作场景极速管理**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F93_Body%E5%B7%A5%E4%BD%9C%E5%9C%BA%E6%99%AF%E6%9E%81%E9%80%9F%E7%AE%A1%E7%90%86/README.md) | `v0.1` | `CATPart` | CATIA V5 / CATVBA | 彻底零全量遍历：关闭HSO与视口实时刷新，通过Selection.Search一次内核全隐当前可见Body并用PutSelectionSetIntoCSO一次内核全显目标场景（0次全量part.Bodies遍历、0次GetShow、最多2次SetShow）；单文件CATVBA进程内非模态浮窗，会话内存多步回退不标脏参数，兼容原BodyScenes_Catalog_v1数据。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F93_Body%E5%B7%A5%E4%BD%9C%E5%9C%BA%E6%99%AF%E6%9E%81%E9%80%9F%E7%AE%A1%E7%90%86/) |
| [**F94 行李架曲线拉弯曲率光顺优化**](./03_%E5%8F%91%E5%B8%83%E5%8C%85/F94_%E8%A1%8C%E6%9D%8E%E6%9E%B6%E6%9B%B2%E7%BA%BF%E6%8B%89%E5%BC%AF%E6%9B%B2%E7%8E%87%E5%85%89%E9%A1%BA%E4%BC%98%E5%8C%96/README.md) | `v0.5` | `CATPart` | CATIA V5 / CATScript + Python 免安装引擎 (PyInstaller) | 选定待调曲线、点A与端点，在整车绝对坐标XY/ZX双平面解耦执行G3衔接+端点固定+无反弯+至多单峰+Rmin硬约束曲率光顺，共用单调x(t)输出精确单段5/6阶3D Bezier蓝线及Join整线，满足行李架拉弯工艺且极小化3D法向偏差。 | [源码与报告](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F94_%E8%A1%8C%E6%9D%8E%E6%9E%B6%E6%9B%B2%E7%BA%BF%E6%8B%89%E5%BC%AF%E6%9B%B2%E7%8E%87%E5%85%89%E9%A1%BA%E4%BC%98%E5%8C%96/) · [免安装下载](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F94-v0.5) |
<!-- AUTO-RELEASE-TABLE:END -->

> **持续更新中** · CATIA 实机自动验证通过即自动发布。我们根据实际使用反馈复现问题、修复并补充回归用例，新版本通过机验后再发布。

---

## 实机效果预览

以下截图均由 CATIA V5-6R2023 实机自动验证流程直接采集：

### F88 · 自动近似最小包络生成（斜置弯管）

| 原始模型 | 自动生成紧凑最小包络 |
| :---: | :---: |
| ![F88 弯管原始模型](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F88_%E8%87%AA%E5%8A%A8%E8%BF%91%E4%BC%BC%E6%9C%80%E5%B0%8F%E5%8C%85%E7%BB%9C%E7%94%9F%E6%88%90/%E9%AA%8C%E6%94%B6%E8%AE%B0%E5%BD%95/%E6%9C%BA%E9%AA%8C%E6%88%AA%E5%9B%BE/BentTube_before.jpg) | ![F88 弯管最小包络结果](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F88_%E8%87%AA%E5%8A%A8%E8%BF%91%E4%BC%BC%E6%9C%80%E5%B0%8F%E5%8C%85%E7%BB%9C%E7%94%9F%E6%88%90/%E9%AA%8C%E6%94%B6%E8%AE%B0%E5%BD%95/%E6%9C%BA%E9%AA%8C%E6%88%AA%E5%9B%BE/BentTube_after.jpg) |

### F89 · 轻量化数据参数化（网格重建为可编辑 B-Rep 实体）

| 输入轻量化网格 | 重建后的 B-Rep 实体与检测孔轴 |
| :---: | :---: |
| ![F89 原始网格](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F89_%E8%BD%BB%E9%87%8F%E5%8C%96%E6%95%B0%E6%8D%AE%E5%8F%82%E6%95%B0%E5%8C%96/%E9%AA%8C%E6%94%B6%E8%AE%B0%E5%BD%95/%E6%9C%BA%E9%AA%8C%E6%88%AA%E5%9B%BE/case1_before.jpg) | ![F89 重建结果](./02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F89_%E8%BD%BB%E9%87%8F%E5%8C%96%E6%95%B0%E6%8D%AE%E5%8F%82%E6%95%B0%E5%8C%96/%E9%AA%8C%E6%94%B6%E8%AE%B0%E5%BD%95/%E6%9C%BA%E9%AA%8C%E6%88%AA%E5%9B%BE/case1_after.jpg) |

---

## 快速开始

### 下载免安装引擎（Windows x64）

使用 Python 增强功能时，可从上表的「免安装下载」或 [GitHub Releases](https://github.com/Chenxy1999gds/catia-v5-dev/releases) 选择对应版本，例如 [F88 v0.6](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F88-v0.6) 或 [F89 v0.3](https://github.com/Chenxy1999gds/catia-v5-dev/releases/tag/F89-v0.3)。**无需安装 Python 或 Anaconda**。

1. 下载 `*_Portable_Win64.zip` 和 `SHA256.txt`，核对 ZIP 的 SHA-256。仓库源码压缩包不含运行时。
2. 完整解压，保留启动宏与 `runtime/` 的相对位置。
3. 在 CATIA 中打开样件副本，按 `Alt+F8`，在宏库中添加解压后含启动宏的目录，按包内 README 选择宏并运行。

### 环境要求
- **操作系统**：Windows 10 / 11
- **CAD 软件**：CATIA V5（已在 **CATIA V5-6R2023 B33** 中文界面完成实机验证）
- **脚本依赖**：
  - 纯 `.CATScript` 宏：**零外部依赖**，直接在 CATIA 中挂载运行
  - Python 增强功能可直接用免安装包。仅从源码运行时需按功能说明配置 **Python 3.12** 和独立虚拟环境 `.venv`

### 1. 在 CATIA 中加载 `.CATScript` 宏
1. 克隆或下载本仓库到本地：
   ```powershell
   git clone https://github.com/Chenxy1999gds/catia-v5-dev.git
   ```
2. 首次试用时，请先将对应功能 `02_功能项目/<功能目录>/测试样件/` 中的样件复制到临时文件夹，在 CATIA 中打开副本。
3. 在 CATIA V5 中按 `Alt + F8`（或点击 **工具 → 宏 → 宏…**）：
   - 点击 **宏库（Macro libraries）** → 库类型选择 **目录（Directories）**
   - 点击 **添加现有库（Add existing library）**，选择 `03_发布包/<对应功能目录>/`
   - 返回宏列表选中对应 `.CATScript`（入口固定为 `CATMain`），点击 **运行（Run）**

### 2. 从源码运行 Python 增强功能（可选）
以 `F89 轻量化数据参数化` 为例，在对应功能目录下安装固定版本依赖：

```powershell
cd "02_功能项目\F89_轻量化数据参数化"
py -3.12 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r ".\源码\requirements.txt"
```

安装完成后即可通过 CATIA 内的启动宏（如 `F89_StartPython.CATScript`）或命令行直接调用，详细参数请查阅各功能目录内的 `README.md`。

---

## 仓库目录结构

```text
catia-v5-dev/
├── 03_发布包/                      # 正式发布件目录（推荐直接挂载为 CATIA 宏库）
│   ├── README.md                  # 全部已发布功能的版本、日期与 SHA-256 索引
│   └── Fxx_<功能名>/               # 固定文件名脚本 + 中文使用说明（升级不丢工具栏绑定）
├── 02_功能项目/                    # 已发布功能的完整工程源码与验证证据
│   └── Fxx_<功能名>/
│       ├── 源码/                  # 原始交付脚本与依赖清单
│       ├── 测试样件/               # 只读基准测试模型（CATPart / STL 等）
│       └── 验收记录/               # 自动验证报告、3D 机验截图、机验产物与发布归档
└── 04_流程管理/
    └── data/catalog.json          # 功能全生命周期台账与发布审计记录
```

---

## 工程规范与安全约定

- **固定文件名与入口**：每个发布功能的目录名、主脚本文件名与 `CATMain` 入口在版本升级时保持不变，确保 CATIA 工具栏快捷图标绑定不失效。
- **不自动覆盖保存文档**：所有批量修改或几何生成宏在执行前均会给出预览或确认提示（支持取消 / `Esc` 无损退出），执行完成后保留当前文档供工程师核查，由人工决定保存或另存。
- **可追溯交付**：发布包脚本均经过字节格式检查（`.CATScript` 无 BOM、CRLF 换行、首行 `Language="VBSCRIPT"`）以及源码与发布件的 **SHA-256 一致性校验**，升级时自动归档上一版本交付件。

---

## 反馈与说明

- 生产数据运行宏之前，请先备份或在副本中验证效果。
- 如在不同 CATIA V5 版本（如 R20 / R21 / R28 / R30+）或不同界面语言下遇到兼容性问题，欢迎提交 Issue 并附上 CATIA 版本号与复现步骤。
