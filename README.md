# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.4

面向科研实验日常的一体化桌面工作站（macOS 原生桌面端，离线本地运行）：在同一工作区内打通 **WB 图像定量 → 数据表格与统计绘图 → 论文动态字段对照 → 文献与档案归档**。

> **版本里程碑**：
> - **`v0.4`（`0.4.4`，构建号 `35`）**：100% 权威科学开源引擎零自写算法（`NIH ImageJ 1.54p` + `SciPy / statsmodels / scikit-posthocs / NumPy`）+ GraphPad Prism 9 深度 1:1 作图工作台（7 层视觉解耦、默认白柱黑框对照、SCI 经典黑白发表一键预设、两段断轴/对数轴/45° 倾斜/小提琴图/跨软件无损携带字体）+ 全文件系统导出加固 + 全新微笑档案烧瓶 Mac 应用图标。
> - **`v0.2`（`0.2.0`，构建号 `26`）**：全软件 42+ 项核心操作压进 `< 30 ms` 极速引擎 + 波峰法主图大方框与像素级对齐 + 所见即所得画布直操 + Excel 表格美颜。
> - **`v0.1`（`0.1.0`，构建号 `22`）**：首个正式发布基线（此前所有早期迭代归为前期构思）。

## v0.4 核心能力与升级

1. **100% 学界权威引擎，零自写测量与统计算法（全程来源透明展示）**
   - **图像测量与处理 100% 交回官方 `NIH ImageJ 1.54p`**：新增常驻无头引擎 `runtime/imagej_v2/ImageJHelperV2.java`，全链路调用 `Opener`、`ChannelSplitter`、`ImageProcessor.rotate(double)`（完整保留 8-bit/16-bit 动态范围与浮点小数角旋转）、单次批量 `ImageStatistics.getStatistics`、`ProfilePlot`、`BackgroundSubtracter`（滚动球）、`AutoThresholder` 与 `ParticleAnalyzer`，独立直调官方 `ij-1.54p.jar` 对拍误差 `0.0`。
   - **统计分析与 1D 波峰/密度估计 100% 交回 `SciPy 1.13.1 / statsmodels 0.14.6 / scikit-posthocs 0.19.0 / NumPy 2.0.2`**：涵盖 t 检验、Welch、Mann-Whitney、单/双因素 ANOVA、Tukey HSD（指纹缓存）、Dunnett（固定种子可复现）、Kruskal-Wallis、Dunn、Shapiro-Wilk、Levene、Bartlett、Pearson/Spearman、Wilcoxon、线性回归/置信带、4PL 拟合、WB 1D 寻峰与梯形积分及小提琴图 `gaussian_kde`；前端彻底零自算。
2. **GraphPad Prism 9 深度 1:1 作图工作台与「SCI 黑白发表」一键质感**
   - **7 层视觉完全解耦 + 三层样式继承**：柱填充色、填充图案（斜纹/网格/横竖纹/圆点，防碰撞短哈希 ID）、边框色/粗细/虚实、散点形状/填充/描边/排布/图层、误差棒颜色/方向/粗细/宽帽、坐标轴与文本完全独立；默认采用 **「对照组白柱黑框 + 实验组有色黑框」**，单组覆写绝不污染其他图表。
   - **一键「SCI 黑白发表（Prism）」发表级预设**：紧凑竖长比例、纯黑 `#000000` 粗轴长刻度、`0.0 / 0.2 / 0.4` 统一小数位、纯白/纯黑满色柱、宽帽 T 型误差棒、**柱顶误差棒正上方无括号直标 `*`**、右上 `2:1` 宽矩形常规字重图例与 45° 加粗 Times New Roman X 轴标签、一键隐藏顶部多余主标题。
   - **「点谁改谁」现代零弹窗画布 & 坐标轴专业能力**：入页自动适应视口完整展示全图；图例默认右上垂直排布零重叠；支持框架样式（L 形/方框/偏移）、刻度内外方向与次刻度、**Y 轴对数刻度（Log10/Log2）**、**Y 轴两段断轴（`//`）**、组顺序重排/隐藏/分组竖隔线、样式魔杖一键套用到同项目其他图、以及纯柱/小提琴/前后配对/水平横柱全图型覆盖。
   - **跨软件无损携带字体与原生剪贴板双通道**：首屏一键切换 11 套本机真实中英科研字体（含 `Arial`、`Helvetica`、`Times New Roman`、`宋体`、`Times + 宋体` 等），支持 `^{上标}` / `_{下标}` 真矢量 `<tspan>` 与希腊字母微浮条；导出 SVG 与 `OffscreenPdfExporter` 矢量 PDF / 剪贴板全面清除浏览器私有字体名并显式内联规范字体，直接 `⌘⇧C` 贴进 Adobe Illustrator 可二次编辑或贴进 PowerPoint/Word。
3. **WB 一页式实验记录本、全文件系统导出加固与全新 Mac 图标**
   - WB 波峰模式支持直接拉大方框、单图极简卡片、选图菜单悬停缩略预览；全软件 42+ 项热态速度门禁全绿（WB 增删改框 `1.1 ms`、绘图/改样式/导出 `2.3–2.8 ms`）。
   - PNG / PDF / SVG 导出全面移除 `os.link` 改用跨文件系统原子独占创建写入，兼容本地盘、iCloud/网盘同步目录与外接硬盘，报错清晰透出中文原因，修齐 `..` 标题清洗与 SVG「在访达中显示」相对路径。
   - 接入全新 Apple HIG 连续超椭圆规范 macOS 应用图标（`AppIcon.icns`）与软件顶栏/欢迎页品牌徽标。

## 本地构建与验证（macOS）

要求：macOS（含 Xcode Command Line Tools / `swiftc`、系统 `python3` 及科学计算库 `numpy` / `scipy` / `statsmodels` / `scikit-posthocs`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物默认生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、看板、权威引擎与语法检查
python3 tools/arch/check_deps.py
python3 docs/workstation/check.py
PYTHONPATH=. python3 tests/mac_app/export_fix_checks.py
PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js
```

## 文档与验证证据

- [正式 v0.4 图标与收口证据](docs/workstation/evidence/V0.4.4-APP-ICON/README.md)（6,904 项 Python 断言、102 项真无头 Edge 端到端校验、42/42 性能红线、5/5 导出专项、ImageJ 1.54p & SciPy 权威核验、隔离 `NSPasteboard` 双通道核验、362 项受保护基线零变动）
- [v0.4.3 跨文件系统导出修复](docs/workstation/evidence/V0.4.3-EXPORT-FIX/README.md) · [v0.4.2 SCI 黑白发表复刻](docs/workstation/evidence/V0.4.2-SCI-PRISM-LOOK/README.md) · [v0.4.1 自动适应/右上图例/跨软件字体](docs/workstation/evidence/V0.4.1-FIT-LEGEND-FONT/README.md) · [v0.4.0 Prism 9 作图大升级](docs/workstation/evidence/V0.4.0-PRISM9-STUDIO/README.md)
- [v0.3.1 NIH ImageJ 1.54p 全面替换](docs/workstation/evidence/V0.3.1-AUTH-IMAGEJ/README.md) · [v0.3.0 SciPy 权威统计替换](docs/workstation/evidence/V0.3.0-AUTH-STATS/README.md)
- [v0.2 证据](docs/workstation/evidence/V0.2.0-DIRECT-UX/README.md) · [v0.1 首发证据](docs/workstation/evidence/V0.1-RELEASE/README.md)
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
