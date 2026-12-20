# MAC-APP-12B（v2.15.2，构建号 19）验证与变更说明

## 1. 本轮范围与 5 大根因修复

严格保留 `v2.15.0` 已验证准确的 `runtime/wb_box_quant.py`（字节级未改，与真 ImageJ1 1.54p 维持 `diff = (0.0, 0.0)`），一次性根治 5 项实机 Bug 并新增真实无头 Microsoft Edge DOM/CSS/输入验收与 `1344×1096` 旋转耗时红线门禁。

### 1. 根治「清空全部框」点击无效 + 变量遮蔽清理 + 全局点击兜底（`hosts/mac/web/app.js`）
- 将全局点击监听中的局部变量 `nbClearBoxes` 改名为 `nbClearBoxesBtn`（消除对 `async function nbClearBoxes()` 的遮蔽）。
- 全量清理 7 处局部 `bands` 变量遮蔽（改名为 `profileBands` / `stripBands` / `writeBands` / `boxBands` / `curBands` / `hoverBands`），静态正则校验零残留。
- 给全局 `document.addEventListener('click', async event => ...)` 整段包裹 `try { ... } catch (err) { toast('操作失败：' + (err?.message || err), 'err'); console.error(err); }`，杜绝按钮抛错静默假死。

### 2. 布局缩放告别 CSS `transform: scale(...)` + 顺手 Mac 缩放手感（`hosts/mac/web/app.js` + `app.css`）
- 主卡片（`.wb-nb-card-world`）与 ROI 编辑器（`.wb-nb-roi-world`）均彻底移除 `transform: translate(...) scale(...)`；改为按 `zoom` 直接更新真实布局宽高（`width = Math.round(baseW * zoom) + 'px'`, `height = Math.round(baseH * zoom) + 'px'`）。
- 放大至 `4×` 经真实无头 Edge `getComputedStyle` / `getBoundingClientRect` 实测：`worldTransform === "none"`、`borderTopPx === 2`、`tagH === 14`、`delW === 16`、`delH === 16`、`delOpacity === 1`（彻底消除边框/标签/`×`/手柄跟着放大成巨块）。
- 视口改为 `display: block; overflow: auto; text-align: center;`（消除 flex 居中与 `transform-origin: 0 0` 错位），缩放按指针在内容区的相对位置调整 `scrollLeft`/`scrollTop`。
- 滚轮事件仅在 `ctrlKey || metaKey`（Mac 触控板双指捏合 / `⌘+滚轮`）时缩放，`if (!event.deltaY) return;` 提前到 `preventDefault()` 之前（纯横向滚动不乱缩、不吞原生双指平移），倍率改用平滑指数 `zoom * Math.exp(-event.deltaY * 0.0025)`；工具栏保留 `－` / `100%`（复位适应） / `＋`（`×1.25` / `÷1.25`）。
- `nbPatchStripCard()` 同步保存并恢复主卡片与 ROI 视口的 `scrollLeft` / `scrollTop`。

### 3. 放大后丝滑平移（不与 `Shift+拖` 整排平移冲突）
- `overflow: auto` 放开 Mac 触控板双指原生二维平移。
- 主卡片顶栏新增二态切换 **`▢ 画框`（默认）/ `✋ 拖动画布`**；切到 `✋ 拖动画布` 时左键拖动任意位置直接滚动 `viewport.scrollLeft / scrollTop`（`grab`/`grabbing` 光标，不误触发画框/改框）。
- `beginDrag(e, owner, finish, allowedButtons = [0])` 支持指定按钮集合，画框模式下可随时使用 **`Space + 左键拖动`** 或 **中键拖动** 平移（监听统一挂在外层 `[data-nb-card-viewport]`，ROI 编辑器同步支持）。
- `Shift + 拖动` 继续专用于框上的整排刚体平移（`moveAll`），零冲突。

### 4. 旋转 `1433ms → 45.4ms`（8-bit）/ `52.8ms`（16-bit）+ 前端 0ms 预览 + 保留框 + 耗时硬门禁
- **前端（`hosts/mac/web/app.js`）**：`nbPreviewRotate()` 在 `0ms` 同步给 `#nb-img-<sid>` 与 `#nb-drawer-img-<sid>` 施加仅作用于 `<img>` 的 `transform: rotate(deltaDeg)` 预览并更新角度显示；`nbScheduleRotate()` 用 `180ms` 防抖把连点 `±0.5°` / 自动拉直 / 输入框修改合并为单次 `wb_slot.update` RPC，返回新图后自动清除临时 `transform` 并同步 `customBoxes`。
- **后端（`runtime/mac_bridge.py`）**：
  - 在 `self.wb_slots[slot_id]["srcCache"]` 缓存已解码的原图灰度像素与 numpy 数组，旋转/改框零重复读盘与 PNG 解码；
  - 优先采用本机 `PIL 11.3.0` + `numpy 2.0.2` 加速旋转与 `compress_level=1` PNG 编码及裁切缩略图（`try/except ImportError` 优雅回退至原有 `sips`/纯 Python 路径）；**16-bit 旋转显式使用 `mode='F'` float32（实测规避了 Pillow `I;16` 双线性旋转值回绕 bug，中心插值均值与纯 Python 严格对齐为 `29250.0`）**；
  - 0 框（`customBoxes == []`）时跳过 `detect_uniform_boxes` / `analyze_pixels` 图像分析（`0ms`）；缓存 `fullPreviewDataURL` 与 `_cropPreviewCache`；
  - **修复旋转丢框/乱补框 Bug**：0 框旋转保持 0 框；有手动框时按 `delta_deg = new_rot - old_rot` 绕图心同步旋转保留框中心及 `boxW`/`boxH`，绝不偷偷自动检测冒出多余框。
- **硬性耗时门禁（`tests/mac_app/run_tests.py` `run_mac12b_scenarios`）**：
  - `1344×1096` 8-bit 热态连续 5 次中位耗时：**`45.41 ms`**（`[45.84, 45.41, 45.44, 43.2, 44.71]`，硬断言 `< 200 ms`）；
  - `1344×1096` 16-bit 热态连续 5 次中位耗时：**`52.77 ms`**（`[55.6, 53.4, 52.77, 51.67, 49.3]`，硬断言 `< 350 ms`）。

### 5. 抽屉小坑清理
- `uniform_box` 模式下隐藏无实际作用的旧 `baseline` 下拉框（仅在切回 `profile_peak` 时展示）。
- `.wb-nb-ubox-del` 右上角 `×` 按钮默认 `opacity: 0.78`，悬停/选中为 `1.0`。

### 6. 真实无头 Microsoft Edge 159（`--headless=new`）验收（`tests/mac_app/edge_headless_verify.js`）
已集成进 `tests/mac_app/run_tests.py`，通过 Node 24 原生 `http` + `WebSocket` CDP 驱动真实打包 `Web/` 资源与真实 `mac_bridge.py` 子进程完成 **16/16 项实测全绿**：
- 初始 0 框 → 真实鼠标拖拉第 1 框 → 真实点击盖章第 2 框 → 真实拖 SE 角手柄同步缩放两框且 `.work-content.scrollTop` 零闪回；
- 真实 `4×` 放大实测：`worldTransform: "none"`、`overflowX: "auto"`、`scrollWidth: 3300 > clientWidth: 1118`、`borderTopPx: 2`、`tagH: 14`、`delW: 16`、`delH: 16`、`delOpacity: 1`；
- 真实 `3×` 放大点击 `✋ 拖动画布` 并真实拖动视口 → `scrollLeft` 实际滚动增加；
- 真实点击 `[data-nb-clear-boxes]` → `bandCount: 0, domBoxes: 0, disabled: true`；
- 展开精修抽屉确认 `baseline` 已隐藏 → 真实点击 `+0.5°` → 0ms 立即出现 `inlineTransform: "rotate(0.5deg)"` 与非 `none` `matrix(...)` → 防抖落盘后 `rotationDeg: 0.5, bandCount: 0, inlineTransform: ""`；
- 全程 `uncaughtExceptions: 0`、`consoleErrors: 0`、`bridgeErrors: 0`。

## 2. 自动化验证结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（`2.15.2` / 构建号 `19`，**5,008** 条 Python 断言，**20** 项 MAC-APP-12B Node UI 校验，**16** 项真实无头 Edge 校验，既有 07/08/09/09A/10/11/11A/11B/12/12A 零回归，ImageJ1 对账 `diff=(0.0,0.0)`，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过（`CFBundleShortVersionString=2.15.2`，`CFBundleVersion=19`） |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | `0` | 全部脚本语法通过 |
| `cmp -s runtime/wb_box_quant.py <备份>`（含两份 Prism CSS） | `0` | 三份核心文件逐字节未变 |

详见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)。

## 3. 未在无头环境中验证的项目（待主人实机确认）

1. macOS `WKWebView` 原生双指触控板捏合（`ctrlKey` wheel）与双指惯性滚动手感（Chromium/Edge 无头已验证 `overflow: auto` 与事件路由，真机 `WKWebView` 需实测触控板手势）；
2. `Space + 左键拖动` 与中键拖动在真实鼠标/触控板上的体验；
3. 真机双击打开 v2.15.2 后连点旋转按钮 + 清空按钮 + 缩放至 `4×–6×` 拖动的多图长页面体感。

## 4. 备份、进程与隐私说明

- 施工前备份位于 `<local>`（含 `runtime/`、`hosts_mac/`、`tests_mac_app/`）。
- 隐私扫描：`PRIVACY_CLEAN`（零真实图片路径/文件名/蛋白名/哈希/像素）；未启动可见 `.app` 或可见浏览器窗口，未执行 `git commit` / `git push`。
- 进程检查无残留测试/Edge 进程（仅见主人正在运行的外部 `实验档案工作站-v2.15.1.app` PID `38144`，未触碰）。
