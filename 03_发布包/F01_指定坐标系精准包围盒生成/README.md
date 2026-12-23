# F01 指定坐标系精准包围盒生成

版本 v0.1

基于选定 Body/HybridBody 及参考坐标系自动计算极值，生成完整线框包围盒与长宽高参数；用于毛坯下料尺寸评估、包装体积测算与模具初评。

适用文档为 CATPart，运行环境为 CATIA V5 / CATScript。

## 运行方法

### F01_BoundingBox.CATScript

版本 v0.1 · 宏入口 `CATMain`


1. 将测试样件复制到临时目录，在 CATIA 打开副本。
2. 按 Alt + F8 打开宏窗口，在宏库中添加本发布目录。选择交付宏并运行。
3. 按以下验收步骤操作，核对结构树、参数或输出，按需手动保存副本。

- 实体 · 选 `Solid40x20x10` 和 `OffsetRotated`，点确定 · 预期 创建 8 个角点、12 条棱线，以及 X=20、Y=40、Z=10 mm 的长度参数
- 点集 · 选 `TestPoints` 和同一个轴系，点确定 · 预期 新建独立结果，尺寸同上
- 取消 · 在选择轴系时按 Esc，或在确认窗口点取消 · 预期 无新增包围盒及长度参数

## 测试样件

- [F01_Block.CATPart](../../02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F01_%E6%8C%87%E5%AE%9A%E5%9D%90%E6%A0%87%E7%B3%BB%E7%B2%BE%E5%87%86%E5%8C%85%E5%9B%B4%E7%9B%92%E7%94%9F%E6%88%90/%E6%B5%8B%E8%AF%95%E6%A0%B7%E4%BB%B6/F01_Block.CATPart)
- [F01_IrregularBentTube.CATPart](../../02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F01_%E6%8C%87%E5%AE%9A%E5%9D%90%E6%A0%87%E7%B3%BB%E7%B2%BE%E5%87%86%E5%8C%85%E5%9B%B4%E7%9B%92%E7%94%9F%E6%88%90/%E6%B5%8B%E8%AF%95%E6%A0%B7%E4%BB%B6/F01_IrregularBentTube.CATPart)
- [F01_RectangularBlock_120x60x35.CATPart](../../02_%E5%8A%9F%E8%83%BD%E9%A1%B9%E7%9B%AE/F01_%E6%8C%87%E5%AE%9A%E5%9D%90%E6%A0%87%E7%B3%BB%E7%B2%BE%E5%87%86%E5%8C%85%E5%9B%B4%E7%9B%92%E7%94%9F%E6%88%90/%E6%B5%8B%E8%AF%95%E6%A0%B7%E4%BB%B6/F01_RectangularBlock_120x60x35.CATPart)
