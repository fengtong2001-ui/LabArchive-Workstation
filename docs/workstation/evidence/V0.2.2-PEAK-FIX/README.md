# V0.2.2-PEAK-FIX 离线验证证据（`0.2.2`，构建号 `28`）

本轮针对实机截图暴露的 4 个波峰模式视觉与交互缺陷完成彻底根治，并在 `tests/mac_app/edge_headless_verify.js` 中新增可选 `EDGE_SHOT_DIR` 实拍截图输出（默认不写盘，不进入仓库）及防截断几何硬断言；同时保留全部既有修复、ImageJ1 1.54p 等宽框 `diff = (0.0, 0.0)` 核心公式、362 项受保护基线与 42+ 项严格响应时限门禁。

## 1. 交付变更范围

- `hosts/mac/web/app.js`：
  - **Bug 1（提示条左右截断）**：移除 `.wb-nb-peak-roi-box.is-draw-mode` 内部会被窄图裁剪的静态提示胶囊（`[data-nb-peak-pill]` 仅在拖拽期间显示动态 `W × H px`）；将完整提示文案移至横跨整张卡片宽度的 `.wb-nb-card-tools` 顶栏行（`[data-nb-card-hint]`）。
  - **Bug 2（4:3 自动定位图切波峰缩成芝麻小图 + 缺缩放）**：新增 `nbPeakShowsFull()`、`nbCardImgSrc()`、`nbCardDisplayRoi()`；切入 `profile_peak` 直拉框态时保留当前清晰放大的 `previewDataURL` 裁切视图（不再强行退回全图），右键菜单新增「切到完整原图重框」（`peak-redraw-full`）与「复位缩放 100%」，并保留「复位波峰测区为全图」（`peak-reset-roi`）；把 `profile_peak` 与 `uniform_box` 统一接入同一套带 `－ / 100% / ＋` 缩放、`⌘+滚轮`/双指捏合平滑布局缩放、原生 `overflow: auto` 平移及右键拖动画布的 `.wb-nb-card-viewport`（仅放大图片，框线/分割线/标签/`×` 保持恒定屏幕像素）。`nbAlignBubblesToImage()` 选择器扩展为 `[data-nb-canvas]`，`contextmenu` 与 `pointerdown` 优先放行分割线右键删线。
  - **Bug 3（未拉框前满屏绿虚线 + 矛盾旧数字）**：`peakDrawMode` 等待态移除满屏绿虚线框与绿底，仅拖拽时显示动态草稿框与尺寸标签；等待态隐藏 `.wb-nb-lane-values` 与失配告警条，展示简洁提示「请先在上方条带上拉出波峰测区大方框」。
  - **Bug 4（抽屉自动框选开关撑满整行）**：将 `.wb-nb-drawer-tabs` 与 `<label class="wb-nb-autocrop-toggle">` 放入同一 `.wb-nb-drawer-toprow` 弹性行。
- `hosts/mac/web/app.css`：`.wb-nb-card-viewport` 调整为 `min-height: 240px; max-height: 360px`；`.wb-nb-strip-stage.is-in-viewport` 撑满布局缩放世界盒且 `overflow: visible`；`.wb-nb-peak-roi-box.is-draw-mode` 设为 `border: none; background: transparent;`；`.wb-nb-card-hint` 支持整宽自然换行不截断；`.wb-nb-drawer-toprow` 与紧凑 `.wb-nb-autocrop-toggle`（`width: auto; display: inline-flex; flex: 0 0 auto; white-space: nowrap;`）。
- `hosts/mac/web/app.html`、`hosts/mac/build-app.sh`：升级至 `0.2.2` / 构建号 `28` / `V0.2.2-PEAK-FIX`。
- `tests/mac_app/run_tests.py`、`tests/mac_app/edge_headless_verify.js`：更新版本、构建号与证据目录；新增 `EDGE_SHOT_DIR` 可选输出 5 张关键状态实拍 PNG（`01-peak-draw-ready.png` 至 `05-top-status-clean.png`）；新增防截断几何硬断言（提示文字 `scrollWidth <= clientWidth + 2` 且不超出卡片、抽屉开关 `< 280 px`、4:3 自动定位图切波峰宽度不缩超过 30%、等待态无满屏绿虚线框且有 3 个缩放按钮）。

## 2. 自动化验证结果

| 命令 / 维度 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<external sample> python3 tests/mac_app/run_tests.py` | exit `0`（`PASS`，`6,560` 条 Python 断言） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | exit `0` |
| `python3 tools/arch/check_deps.py` | exit `0`（`violations: 0`） |
| `python3 docs/workstation/check.py` | exit `0`（`50 tasks, 104 cases`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | exit `0` |
| `image.thumbnail`（`1344×1096`） | 热态未命中 `0.765 ms`（门禁 `< 15 ms`）、缓存命中 `0.061 ms`（门禁 `< 2 ms`），路径安全全拒绝 |
| 真实无头 Microsoft Edge（`--headless=new`） | `84/84` 全通过，零未捕获异常 / 控制台错误 / RPC 错误 |
| 42 项热态 RPC 延迟中位数 | 全量低于严格阈值（`add=3.11ms / 25ms`、`move=3.08ms / 25ms`、`delete=3.07ms / 25ms`、`graph.update_style=1.99ms / 60ms`） |
| `profile_peak` 几何对齐 | 叠加层偏差 `[0, 0, 0, 0] px`，气泡层偏差 `[0, 0] px` |
| `uniform_box` 对拍 ImageJ1 | `diff = (0.0, 0.0)` |
| 受保护文件与基线 | `362/362` 零改动；`runtime/wb_box_quant.py`、`prism-workbench.css`、`prism-ux-v2.9.css` 与备份逐字节一致 |
| `Info.plist` | `CFBundleShortVersionString = "0.2.2"`，`CFBundleVersion = "28"` |
| 证据文件 | [01-run-tests.json](01-run-tests.json)、[01-run-tests.txt](01-run-tests.txt) |

## 3. 隐私脱敏、视觉核验与未验证项

- 本目录仅含脱敏文本/JSON 证据，不含任何 PNG 截图、本机绝对用户路径、用户名、真实样本文件名/路径、图像指纹或私有样本逐带原始定量明细数组。
- 已使用 `EDGE_SHOT_DIR=/tmp/naiwa-v022-shots` 生成并逐张肉眼审阅 5 张无头 Edge 实拍截图：整宽提示无截断、4:3 自动定位图切波峰保持清晰放大与缩放栏、等待态无满屏绿虚线框、单主图配对齐分割线与下方 1D 曲线、抽屉自动框选开关紧凑、选图悬停缩略图浮卡美观不越界、顶栏零孤立 `✅`。
- **观察到的轻微非阻断排版点**：`02-peak-after-draw.png` 中 1D 波峰曲线 SVG 按容器满宽（`viewBox="0 0 680 152"`）展开，而上方主图在 `820px` 上限内居中，两者功能与坐标换算各自精准（`0 px` 误差），但视觉横向跨度不完全等宽，可留待后续小打磨按主图宽度对齐。
- **未验证项**：
  - 未启动可见桌面 `.app` 窗口，WKWebView 实机手势、触控板捏合惯性与实体中文输入法组合态尚未人工复核。
  - 未写入宿主机剪贴板；Adobe Illustrator / PowerPoint / Word 实际粘贴效果尚未人工复核。
  - 未执行 `git commit` / `git push`。
