# V0.4.2-SCI-PRISM-LOOK 验收证据（正式版 v0.4.2 · 构建 33）

## 摘要
- 任务：`V0.4.2-SCI-PRISM-LOOK`（`CFBundleShortVersionString = 0.4.2`，`CFBundleVersion = 33`）
- 改前备份：`/tmp/labarchive-backup-pre-0.4.2/`
- `01-run-tests.json` 结果：`PARTIAL`（退出码 `2` —— 唯一跳过项为 `MAC-APP-13: isolated NSPasteboard SKIPPED`；其余 **6,893 项 Python 断言**、**102 项无头 Edge 检查**、**42/42 热态速度红线**、**362 项受保护基线改动 0 缺失 0** 全部通过）。

## 核心交付（逐项对标经典 SCI 黑白 Prism 论文图 8 大要素）
1. **柱顶直标星号（`sigLayout: "above_bar"`）**：误差棒顶帽正上方直接居中绘制加粗 `*`（或 P 值），零横跨括号 `<path>`，兼容既有 `brackets` 并支持在「显著性标注」面板一键切换。
2. **Y 轴刻度小数位自动严格对齐（`yAxis.tickDecimals`）**：默认 `"auto"`（步长 `0.2` → `0.0, 0.2, 0.4, 0.6, 0.8`），支持手动指定 `0 / 1 / 2 / 3`。
3. **紧凑竖长画布比例（`aspectPreset: "compact_sci"`）**：2 组约 `240×300` 竖长挺拔比例（3 组约 `338×300`、4 组约 `436×300`），保留 `standard` 与 `wide` 及手动 `plotWidth`/`plotHeight` 优先。
4. **纯黑 `#000000` 粗轴圆角 + 宽帽 `T` 型误差棒**：坐标轴与外刻度线宽 `2.5px`、`stroke-linecap="round"`、外刻度 `8px`，柱体先于坐标框绘制以保证白柱底边严丝合缝；`errorBarCapWidth` 上限扩至 `36px`（SCI 预设半宽 `16px` = 总帽宽 `32px`）。
5. **2:1 宽矩形右上图例（`legendSwatchShape: "rect"`）**：`34×17 px` 宽矩形色块 + `1.1px` 纯黑框 + 常规字重（`legendBold: false`），行距 `32px` 与 Y 轴顶部对齐。
6. **显示/隐藏主标题（`titleVisible`）**：设为 `false` 时完全省略 `<text data-role="chart-title">` 并收紧顶部留白至 `24px`。
7. **字重精细分控**：新增 `tickBold`（粗体 Y 刻度与 45° X 标签）与 `legendBold`（常规字重图例），45° 标签精确锚定在对应外刻度正下方。
8. **一键置顶「SCI 黑白发表（Prism）」风格预设（`sci_bw`）**：置于配色列表首位，一键切换 `bar_only`、`sci_bw`、纯黑粗轴、宽帽误差棒、柱顶直标星号、`0.0` 对齐小数、紧凑竖长比例、2:1 宽矩形常规字重右上图例、`Times New Roman` 与隐藏主标题；样式魔杖同步支持跨图复用。

## 7 项核验结果
| 核验项 | 结果 | 摘要 |
|---|---|---|
| `tests/mac_app/run_tests.py`（含 `EDGE_SHOT_DIR` 与只读私有样本） | `PARTIAL`（exit `2`） | 6,893 断言通过；102 项无头 Edge 检查全过；42/42 速度门禁全过（`graph.render 3.266ms`、`graph.update_style 3.403ms`、`graph.export_svg 2.443ms`，限 `<60ms`）；362 基线改动 0 缺失 0；`helper-v2` 在包内且无 `jdk-21`；仅 `MAC-APP-13: isolated NSPasteboard SKIPPED` |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`） | ImageJ1 1.54p 核验通过 |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） | NumPy / SciPy / statsmodels / scikit-posthocs 核验通过 |
| `codesign --verify --strict` | `PASS`（exit `0`） | 签名严格通过 |
| `tools/arch/check_deps.py` | `PASS`（exit `0`） | 0 违规 |
| `docs/workstation/check.py --sync && check.py` | `PASS`（exit `0`） | 文档索引同步通过 |
| `node --check`（4 个 JS 文件） | `PASS`（exit `0`） | 零语法错误 |

## 实拍复刻截图（纯合成公开示例数据 `Control` vs `Treatment`）
- [prism9-06-sci-bw-replica.png](screenshots/prism9-06-sci-bw-replica.png)：一键点击 `SCI 黑白发表（Prism）` 实拍效果（`0.0–0.8` 对齐小数、`Relative cell growth` 粗体 Y 轴标题、纯黑 `2.5px` 圆角粗轴、白柱黑框 + 纯黑实心柱、宽帽 T 型误差棒、柱顶直标 `*` 无括号、2:1 宽矩形常规字重右上图例、隐藏主标题紧凑留白、`Times New Roman` 100% 内联、`105%` 自动适应完整居中）。
- 肉眼并排对比参考图：纵横比例、粗细反差（粗体刻度/轴题 vs 常规图例）、`*` 与顶帽间距、2:1 图例方块与 45° X 轴标签锚点均高度一致，无裁切无重叠。

## 已知局限与未验证项
- 未复制参考原图或真实样本基因名进入仓库与证据目录；复刻截图全部使用纯合成公开示例数据（`Control` `[0.42, 0.52, 0.62]` vs `Treatment` `[0.16, 0.22, 0.28]`）。
- 右侧 220px 窄栏中 `Times New Roman · 衬线` 与 `SCI 黑白发表（Prism）` 选项文案末尾略有省略号截断，不影响点击与图表渲染。
- 未启动可见 `.app` 或可见浏览器窗口（Edge 仅 `--headless=new`），未实测真实 macOS `WKWebView`、硬件中文 IME 及剪贴板粘贴进 AI/PPT/Keynote/Word。
- 本次未跑隔离 `NSPasteboard` Swift harness（`01-run-tests.json` 状态为 `PARTIAL` / exit `2`）。
- 未执行 `git commit` / `git push`；未触碰 362 项基线、两份不可变 CSS、v0.3.1 权威引擎及邻仓。
- 隐私扫描：已确认不含本机路径、用户名、参考图路径或真实样本/基因名。
