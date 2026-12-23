# V0.4.0-PRISM9-STUDIO 验收证据（正式版 v0.4.0 · 构建 31）

## 摘要
- 任务：`V0.4.0-PRISM9-STUDIO`（`CFBundleShortVersionString = 0.4.0`，`CFBundleVersion = 31`）
- 目标：在保留 v0.3.1 权威引擎（ImageJ1 1.54p + `helper-v2` + SciPy/NumPy/statsmodels/scikit-posthocs）与 362 项受保护基线零改动的前提下，完成 Prism 9 核心作图体系 P0 + P1 升级。
- `01-run-tests.json` 结果：`PARTIAL`（退出码 `2` —— 唯一跳过的项目为 `MAC-APP-13: isolated NSPasteboard SKIPPED`，因本次未在受控环境启用系统剪贴板隔离 Swift harness；其余 **6,782 项 Python 断言**、**全部 42 项热态速度红线**、**362 项受保护基线零改动** 及 **无头 Edge 端到端验收** 全部通过）。

## 核心交付
1. **7 层视觉解耦与默认白柱黑框对照**（`runtime/prism_svg.py`）：
   - 修复 `chart()` 共享引用（改为 `copy.deepcopy(STYLE)`），`seriesOverrides`、`xAxis`、`yAxis` 支持两层按 key 合并（传 `null` 清除）。
   - 默认 `controlWhiteBar: true`（首组或组名匹配 `对照组/Control/Ctrl/Vehicle/WT/NC/Mock/Sham` 自动白底 `#FFFFFF` + 黑框 `#172033` `1.5px` + 深色散点），图例色块同步反映填充/图案/边框；新增 `journal_control_white` 与 `journal_bw_print` 预设并保留原有 5 套配色 ID。
   - 多图拼版 `<defs><pattern id="pat-...">` 使用确定性短哈希防 ID 碰撞；空 `<defs/>` 不再输出。
   - 全局 `barFillOpacity` 默认 `0.85` 时白柱保持纯白 `fill-opacity="1.0"`；显式拖动透明度滑块时各组与 0ms 实时预览一致。
2. **坐标轴格式、学术排版与 4 种新图型**：
   - 支持 `frameStyle`、`tickDirection`、`tickLength`、`minorTickCount`、`gridStyle`/`gridColor`、`xAxis.labelAngle`（`0/45/90` 自动增高底部画布）、`yAxis.scale`（`linear/log10/log2`，正数柱状图不被 0 基线误回退，含 `≤ 0` 数据优雅回退线性并给出中文提示）、`yAxis.breakEnabled`（两段断轴 `//` 标记与刻度防重叠）。
   - 安全 `^{}` / `_{}` `<tspan baseline-shift="super/sub">` 矢量排版（XML 自动转义，无 XSS 风险），行内编辑框上方浮现学术微工具条（`B`、`X²`、`X₂`、`α β γ δ μ ± ≤ ≥ °`）。
   - 新增 `bar_only`、`violin`（直接调用 `scipy.stats.gaussian_kde` 与 `numpy.percentile`，`n < 3` 或零方差降级为散点 + 中位数并中文提示；本轮实测 `9.87 ms`）、`before_after` 配对连线与水平横柱 `barOrientation: "horizontal"`。
3. **「点谁改谁」画布直操与极简菜单**（`hosts/mac/web/prism.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 未触碰不可变 CSS（`prism-workbench.css`、`prism-ux-v2.9.css`），新增独立样式表 `prism-studio-v4.css` 并解除旧版 `.prism-canvas-inline-edit` 的 `max-width: 340px` 截断限制。
   - 点柱/箱/提琴只在 HTML `#p-direct-overlay` 画蓝色选中框（导出 SVG 零选中框/零手柄），右侧切换「柱与数据外观」及 `仅修改「…」 | 修改全部组` 分段开关；点坐标轴切换「坐标轴格式」；支持可折叠「组顺序与显隐」及 `inside` 图例拖动。
   - 修复 `updateColorLiveDom()` 解耦缺陷（改填充不再动边框）；柱子右键菜单扩展为 `一键白柱黑框经典对照` / `仅改柱子填充色` / `仅改边框颜色` / `柱子填充图案` / `散点形状与颜色` / `隐藏` / `左侧加分组竖线` / `重命名`（默认写入 `seriesOverrides`）；自定义配色弹窗区分「仅应用到本图」与「存为常用配色方案」；新增样式刷（不跨图复制数据专属的 Y 轴断轴区间）。

## 7 项核验结果
| 核验项 | 结果 | 摘要 |
|---|---|---|
| `run_tests.py`（含 `EDGE_SHOT_DIR` 与只读私有样本检查） | `PARTIAL`（exit `2`） | 6,782 断言通过；42/42 速度门禁通过（`graph.render 2.624ms`、`graph.update_style 2.834ms`、`graph.export_svg 2.323ms`，红线 `<60ms`）；362 基线改动 0、缺失 0；`helper-v2` 已打入 `.app` 且不含 `jdk-21`；仅 `MAC-APP-13: isolated NSPasteboard SKIPPED` |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`） | 与 ImageJ1 1.54p 核验通过 |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） | NumPy `2.0.2`、SciPy `1.13.1`、statsmodels `0.14.6`、scikit-posthocs `0.19.0` 核验通过 |
| `codesign --verify --strict` | `PASS`（exit `0`） | 签名严格通过 |
| `tools/arch/check_deps.py` | `PASS`（exit `0`） | 0 违规 |
| `docs/workstation/check.py --sync && check.py` | `PASS`（exit `0`） | 文档与索引同步通过 |
| `node --check`（4 个 JS 文件） | `PASS`（exit `0`） | 零语法错误 |

## 实拍无头 Edge 截图
- [prism9-01-white-control-default.png](screenshots/prism9-01-white-control-default.png)：默认白柱黑框对照 + 实验组高对比填色与散点 + 同步图例色块
- [prism9-02-bar-selected-pattern-ctx.png](screenshots/prism9-02-bar-selected-pattern-ctx.png)：HTML 覆盖层蓝框选中（SVG 零框）+ 右斜线填充覆写 + 分段作用域开关 + 柱子右键菜单（`返回概览` 单行不折行）
- [prism9-03-axis-break-45deg-academic.png](screenshots/prism9-03-axis-break-45deg-academic.png)：两段断轴 `//`（轴线与柱身同步断开）+ 45° X 标签 + 分组虚线 + 学术微工具条与完整不截断的 `^{}`/`_{}` 行内标题编辑框
- [prism9-04-violin-before-after.png](screenshots/prism9-04-violin-before-after.png)：SciPy KDE 小提琴图（含白心圆中位数与 IQR）及样式刷无误报提示

## 已知局限与未验证项
- 未启动可见 `.app` 或可见浏览器窗口（Edge 仅 `--headless=new`），未实测真实 macOS `WKWebView` 视觉与硬件中文 IME。
- 未实测将剪贴板 PDF/SVG 粘贴进 Adobe Illustrator / PowerPoint / Keynote 的终端解析效果。
- 本次未跑隔离 `NSPasteboard` Swift harness（`01-run-tests.json` 状态为 `PARTIAL` / exit `2`）。
- 未执行 `git commit` / `git push`；未触碰任何受保护基线与邻仓。
- 隐私扫描：已确认 `01-run-tests.json`、`01-run-tests.txt` 与本说明不含本机路径、用户名、真实图片名或逐带私有数组。
