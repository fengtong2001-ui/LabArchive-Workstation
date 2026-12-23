# V0.4.1-FIT-LEGEND-FONT 验收证据（正式版 v0.4.1 · 构建 32）

## 摘要
- 任务：`V0.4.1-FIT-LEGEND-FONT`（`CFBundleShortVersionString = 0.4.1`，`CFBundleVersion = 32`）
- 改前备份：`/tmp/labarchive-backup-pre-0.4.1/`（已备份全部拟改源码）
- `01-run-tests.json` 结果：`PARTIAL`（退出码 `2` —— 唯一跳过项为 `MAC-APP-13: isolated NSPasteboard SKIPPED`，其余 **6,849 项 Python 断言**、**101 项无头 Edge 检查**、**42/42 热态速度红线**、**362 项受保护基线改动 0 缺失 0** 全部通过）。

## 核心交付
1. **入页自动适应视口缩放**（`hosts/mac/web/prism.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 引入 `zoomMode = 'fit' | 'manual'`（进入第 2 步图表页、新建/切换图表自动回归 `'fit'`）。
   - 挂载后结合 `requestAnimationFrame` 与 `ResizeObserver` 按 `.prism-canvas-viewport` 可用宽高与 SVG `viewBox` 计算适应倍率（`clamp(fitRatio, 0.35, 1.05)`），顶栏实时显示百分比（如 `99%`）且「适应」按钮呈激活态。
   - 点击 `＋` / `－` / `100%` 或 `⌘/Ctrl+滚轮` 立即切换为 `zoomMode = 'manual'`（窗口缩放不重置用户倍率）；再次点击「适应」恢复自适应。
2. **默认右上垂直图例（Prism 9 `top_right` 规范）**（`runtime/prism_svg.py`、`hosts/mac/web/prism.js`）：
   - 默认 `legendPosition = "top_right"`，按中英文字符宽度与字号动态扩充 `rightMargin`（自动扩宽 SVG `viewBox`），图例位于绘图区右侧上方垂直排列，与柱子、误差棒、`****` 显著性括号零交叠、零截断；图例色块继续同步填充色、斜纹图案与边框色/粗细。
   - 高级面板「整图概览」顶部直达切换图例位置，并在画布图例上支持右键菜单快捷切位置或隐藏（含 `Escape` 干净关闭修复）。
3. **11 套本机实装字体直达切换与跨软件字体无损携带**（`runtime/prism_svg.py`、`hosts/mac/HostApp.swift`、`hosts/mac/web/prism.js`）：
   - 支持 `Arial`、`Helvetica`、`Times New Roman`、`Georgia`、`Courier New`、`PingFang SC`、`Songti SC`、`Heiti SC`、`Kaiti SC`、`Arial, Songti SC`、`Times New Roman, Songti SC`（兼容映射旧值如 `Helvetica Neue` → `Helvetica`）。
   - 「整图概览」置顶「全图字体」选择器（下拉项带对应字体预览），与「坐标轴格式」内字体选择器双向同步。
   - `runtime/prism_svg.py` 杜绝 `-apple-system`、`BlinkMacSystemFont`、`system-ui`、`var(--...)` 等浏览器私有关键字，在根 `<svg>` 与 **100% 的 `<text>` / `<tspan>`** 上显式内联规范 `font-family`；`hosts/mac/HostApp.swift` 的 `OffscreenPdfExporter` 移除 `html,body` 上的 `font-family:-apple-system,...` 全局覆盖，保障导出的 SVG/PDF/PNG 与剪贴板矢量图进入 Illustrator / PowerPoint / Keynote / Word 时完整携带所选字体。

## 7 项核验结果
| 核验项 | 结果 | 摘要 |
|---|---|---|
| `tests/mac_app/run_tests.py`（含 `EDGE_SHOT_DIR` 与只读私有样本） | `PARTIAL`（exit `2`） | 6,849 断言通过；42/42 速度门禁全过（`graph.render 2.818ms`、`graph.update_style 2.856ms`、`graph.export_svg 2.346ms`，限 `<60ms`）；362 基线改动 0 缺失 0；`helper-v2` 在包内且无 `jdk-21`；仅 `MAC-APP-13: isolated NSPasteboard SKIPPED` |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`） | ImageJ1 1.54p 校验通过 |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） | NumPy / SciPy / statsmodels / scikit-posthocs 校验通过 |
| `codesign --verify --strict` | `PASS`（exit `0`） | 签名严格通过 |
| `tools/arch/check_deps.py` | `PASS`（exit `0`） | 0 违规 |
| `docs/workstation/check.py --sync && check.py` | `PASS`（exit `0`） | 文档索引同步通过 |
| `node --check`（4 个 JS 文件） | `PASS`（exit `0`） | 零语法错误 |

## 实拍无头 Edge 截图
- [prism9-05-autofit-topright-font.png](screenshots/prism9-05-autofit-topright-font.png)：默认自动适应视口（`适应` 激活 `99%`）+ 右上垂直图例（零重叠零截断）+ 整图概览置顶「全图字体: Times + 宋体」与「图例位置: 右上（默认）」
- [prism9-01-white-control-default.png](screenshots/prism9-01-white-control-default.png)：默认白柱黑框对照 + 右上垂直图例
- [prism9-02-bar-selected-pattern-ctx.png](screenshots/prism9-02-bar-selected-pattern-ctx.png)：HTML 蓝框选中 + 斜纹覆写同步图例 + 柱子右键菜单
- [prism9-03-axis-break-45deg-academic.png](screenshots/prism9-03-axis-break-45deg-academic.png)：Times + 宋体 + 两段断轴 + 45° X 标签 + 无截断行内标题编辑框与学术微工具条
- [prism9-04-violin-before-after.png](screenshots/prism9-04-violin-before-after.png)：Times + 宋体 + SciPy KDE 小提琴图 + 右上垂直图例

## 已知局限与未验证项
- 未启动可见 `.app` 或可见浏览器窗口（Edge 仅 `--headless=new`），未实测真实 macOS `WKWebView` 与硬件中文 IME。
- 未实测将导出 PDF/SVG 粘贴进 Adobe Illustrator / PowerPoint / Keynote / Word 的终端字体解析结果（已通过代码检查与 SVG 100% `<text>/<tspan>` 内联 `font-family` 验证）。
- 本次未跑隔离 `NSPasteboard` Swift harness（`01-run-tests.json` 状态为 `PARTIAL` / exit `2`）。
- 未执行 `git commit` / `git push`；未触碰 362 项基线、两份不可变 CSS、v0.3.1 权威引擎与邻仓。
- 隐私扫描：已确认证据文本不含本机路径、用户名、真实图片名或逐带私有数组。
