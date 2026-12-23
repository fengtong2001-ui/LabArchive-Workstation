# V0.2.1-PEAK-UX-THUMB 离线验证证据（`0.2.1`，构建号 `27`）

本轮围绕 4 项直觉体验精简与增效完成交付：切入波峰模式立刻直接拉大方框、彻底去掉波峰抽屉里重复渲染的第二张条带图、WB 选图/更换图片菜单新增极速悬停缩略图预览浮卡、消灭顶栏孤立绿色 `✅` 图标；同时保留全部既有修复、ImageJ1 1.54p 等宽框 `diff = (0.0, 0.0)` 核心公式、362 项受保护基线与 42 项严格响应时限门禁。

## 1. 交付变更范围

- `hosts/mac/HostApp.swift`：在桥接白名单 `allowed` 中登记只读轻量 RPC `"image.thumbnail"`。
- `runtime/mac_bridge.py`：新增 `image_thumbnail(params)`（`image.thumbnail`），复用 `_project_child()` 严格校验项目边界、禁绝对路径/`..`/反斜杠/符号链接，校验图像后缀，采用 Pillow 双线性 `.thumbnail((maxW, maxH))` + `compress_level=1` PNG（无 Pillow 时自动降级纯 Python 采样），以 `(target, st_mtime_ns, st_size, max_w, max_h)` 做 128 条 `OrderedDict` LRU 内存缓存。
- `hosts/mac/web/app.js`：
  - **波峰模式立刻直拉框**：切入未确认测区的 `profile_peak`（或新开未自动裁切且无 preset 测区的波峰条带）立即进入 `peakDrawMode = true`，提示「按住左键在条带上直接拉出一个大方框（框住要测的一排条带），松手即生成波峰曲线与分割线」，拉框期间隐藏旧分割线与气泡；松手后 `< 10 ms` 生成框内 1D 波峰曲线与分割线，标记 `peakRoiConfirmed = true` 并持久化（重开项目精确还原不强迫重画）。
  - **波峰模式单图精简**：彻底移除抽屉内重复渲染的 `.wb-nb-drawer-strip` / `#nb-drawer-img-*` / 重复 `nbStripProfileSvg`；将紧贴主图的 1D 波峰曲线与均分/恢复按钮直接放在唯一主条带图正下方；切换波峰模式不再自动展开精修抽屉，抽屉内仅保留辅助参数。
  - **悬停缩略图预览选图菜单**：空槽选图、抽屉「更换图片 ▾」及条带头文件名统一接入锚定式 `#wb-nb-img-picker`（取代原生 `<select>`，保留「从访达导入新图…」），悬停/键盘聚焦任意图片名经 `50ms` 防抖、128 条前端缓存与 `reqSeq` 防乱序后在右侧（空间不足自动翻到左侧，视口边界钳位）展示 `#wb-nb-thumb-preview`（缩略图 + 文件名 + 原图尺寸）；移出、`Escape`、失焦或选中即收起。
  - **顶栏状态清理**：`nbComputeResults()` 移除 `✅` / `⚠️` emoji，空闲态留空并配合 `nbFormatTopStatus()` 去除前导 ` · `；改用 CSS `6×6px` 小圆点配合简洁人话状态。
- `hosts/mac/web/app.css`：新增 `.wb-nb-status` 细圆点与 `:empty` 隐藏、`.wb-nb-peak-inline-curve`、`.wb-nb-file-trigger`、`.wb-nb-img-picker`、`.wb-nb-picker-item`、`.wb-nb-thumb-preview`（适配浅/深色主题变量）；保留既有 `.wb-nb-drawer-strip` 规则名以兼容 `MAC-APP-11A` 静态样式检查，实际 DOM 中渲染数量为 `0`。
- `hosts/mac/web/app.html`、`hosts/mac/build-app.sh`：升级至 `0.2.1` / 构建号 `27` / `V0.2.1-PEAK-UX-THUMB`。
- `tests/mac_app/run_tests.py`、`tests/mac_app/node_ui_harness.js`、`tests/mac_app/edge_headless_verify.js`：新增 `image.thumbnail` 路径安全与 `<15ms` / `<2ms` 耗时门禁，新增 Edge 波峰直拉框、唯一单图（0 `.wb-nb-drawer-strip`）、悬停缩略图浮卡与顶栏无 `✅` 断言。

## 2. 自动化验证结果

| 命令 / 维度 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<external sample> python3 tests/mac_app/run_tests.py` | exit `0`（`PASS`，`6,560` 条 Python 断言） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | exit `0` |
| `python3 tools/arch/check_deps.py` | exit `0`（`violations: 0`） |
| `python3 docs/workstation/check.py` | exit `0`（`50 tasks, 104 cases`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | exit `0` |
| `image.thumbnail`（`1344×1096`） | 热态未命中 `0.74 ms`（门禁 `< 15 ms`），缓存命中 `0.07 ms`（门禁 `< 2 ms`），路径穿越/软链/非法后缀/缺失文件全拒绝 |
| 真实无头 Microsoft Edge（`--headless=new`） | `81/81` 全通过，零未捕获异常 / 控制台错误 / RPC 错误 |
| 42 项热态 RPC 延迟中位数 | 全量低于严格阈值（`add=3.09ms / 25ms`、`move=3.07ms / 25ms`、`delete=3.07ms / 25ms`、`graph.update_style=2.16ms / 60ms`） |
| `profile_peak` 几何对齐 | 叠加层偏差 `[0, 0.03125, 0, 0] px`，气泡层偏差 `[0, 0] px` |
| `uniform_box` 对拍 ImageJ1 | `diff = (0.0, 0.0)` |
| 受保护文件与基线 | `362/362` 零改动；`runtime/wb_box_quant.py`、`prism-workbench.css`、`prism-ux-v2.9.css` 与备份逐字节一致 |
| `Info.plist` | `CFBundleShortVersionString = "0.2.1"`，`CFBundleVersion = "27"` |
| 证据文件 | [01-run-tests.json](01-run-tests.json)、[01-run-tests.txt](01-run-tests.txt) |

## 3. 隐私脱敏与未验证项

- 本目录全部证据文件已扫描，不含本机绝对用户路径、用户名、真实样本文件名/路径、图像指纹或私有样本逐带原始定量明细数组。
- **未验证项**：
  - 未启动可见桌面 `.app` 窗口，WKWebView 实机手势、触控板捏合惯性与实体中文输入法组合态尚未人工复核。
  - 未写入宿主机剪贴板；Adobe Illustrator / PowerPoint / Word 实际粘贴效果尚未人工复核。
  - 未执行 `git commit` / `git push`。
