# MAC-APP-11A（v2.14.1，构建号 15）验证与变更说明

## 1. 本轮范围与根治结论

针对主人在实机试用 `v2.14.0` 后反馈的 2 个核心交互问题（外加 1 处工具栏换行整理），在不新增第三批无关功能的前提下完成精准修复：

### A. WB「自动框选」改为可选开关（默认关）
- **`runtime/user_presets.py`**：新增持久字段 `wbAutoCrop`（默认 `false`）及 `set_wb_auto_crop(enabled: bool)`，沿用用户预设隔离机制（测试可通过 `LABARCHIVE_USER_PRESETS_PATH` 隔离到临时目录）。
- **`runtime/mac_bridge.py` & `hosts/mac/HostApp.swift`**：新增 `presets.settings` 路由并登记 Swift 白名单；`wb_slot.open` 仅在显式传入 `autoCrop: true` 或用户开启 `wbAutoCrop` 时执行自动膜定位，否则保留完整原图（`cropRoi = null`、`autoCropped = false`）；`wb_slot.update` 在仅旋转且未传 `cropRoi` 时遵守同一规则。
- **`hosts/mac/web/app.js` & `app.css`**：在 WB 实验记录本顶部控制栏新增 `#nb-auto-crop-toggle`（「自动框选条带」，默认关闭并附说明提示），同时将原「重新自动定位」改名为「一键自动定位」，关闭开关时仍可按需手动定位一次。

### B. 根治 WB「重新框选」与「划线分割」鼠标错位、乱跑与松手失效
1. **额外抓到的线上关键根因（`beginDrag` 事件顺序吞掉提交）**：
   - 此前 `beginDrag` 在 `document` 上先注册的 `endDrag` 会在 `pointerup` 时率先执行 `finish()`，将 `nbRoiDrag`、`nbSplitDrag` 与 `nbDrag` 置为 `null`；随后才执行的独立 `document.addEventListener('pointerup', ...)` 看到空引用，导致框选与拖线（以及泳道拖刷）在松手时被静默丢弃。
   - 现已将三者的提交逻辑统一迁入 `beginDrag` 的 `finish(completed)` 回调（仅 `completed === true` 即正常 `pointerup` 时提交一次），并移除重复的末尾 `pointerup` 监听。
2. **「重新框选」紧贴图片像素盒与零 RPC 拖拽**：
   - 在 `app.css` 新增 `.wb-nb-roi-stage`，内部 `<img>` 采用 `width: 100%; height: 100%; object-fit: fill`，彻底消除 `object-fit: contain` 黑边留白误差。
   - 蓝框选区层与四角手柄直接盖在像素盒上；`nbRoiPointerToPx` 统一按紧贴容器的实时 `getBoundingClientRect()` 换算归一化 `[0, 1]` 坐标（`nbRoiNormFromRect`），在 `1× / 2× / 4×` 缩放与平移下零重复缩放。
   - `pointermove` 期间仅以百分比样式 `0ms` 更新蓝框位置与宽高（支持任意方向拉框并取 `min/max`），不重建 DOM、不发 RPC；仅在松手时提交一次 `wb_slot.update`。
3. **「划线分割」统一坐标换算与防穿越钳位**：
   - 放大条带分割视图改用紧贴图片的 `.wb-nb-drawer-strip`（`display: inline-block; line-height: 0`），覆盖层 `inset: 0`。
   - 波峰曲线 SVG 通过 `nbSvgRatioFromClient` 使用 `getScreenCTM().inverse()` 换算 `viewBox` 横坐标（并带 `xMidYMid meet` 留白修正回退）。
   - 悬停虚线预览、空白处单击加线与拖线移动统一调用 `nbClientToSplitPos`，确保预览虚线与实际落点完全一致。
   - 拖线通过 `nbSplitNeighborBounds` 严格钳位在 `[prev + 2, next - 2]` 之间（相邻极近时保护 `lo <= hi` 不反转），拖动期间 `0ms` 同步移动曲线与条带两侧竖线且零 RPC，松手后一次性提交。

### C. 替换漂移的原生 `<input type="color">` 为自研锚定式科研取色浮层
- **`hosts/mac/web/prism.js` & `app.css`**：彻底移除自定义配色弹窗里的原生 `<input type="color">`，改为点击 `.prism-swatch-btn` 打开自研固定定位浮层 `#p-color-popover`。
- 浮层按色块实时 `getBoundingClientRect()` 锚定定位（`computePopoverPos` 负责视口右缘钳位与底缘自动上翻），内置：
  - 36 色科研常用色板快捷格（`SCI_SWATCHES`）；
  - 2D 饱和度/明度选色板 + 色相（Hue）滑条（均基于 `getBoundingClientRect()` + `setPointerCapture` `0ms` 跟手拖动）；
  - 实时色块预览 + 与行内输入框双向同步的 `#RRGGBB` 十六进制输入（支持输入编辑时实时同步 HSV 且不抢焦点）+「完成」按钮；点击外部或按 `Escape` 收起浮层且不误关配色弹窗。
- 完整保留自定义配色命名、1–12 色增删、持久化保存、跨图复用与删除回退 `nature`。

### D. Prism 科研图表顶部工具栏单行紧凑整理
- 收紧 `.prism-workbench .prism-toolbar` 为单行 `flex-wrap: nowrap; gap: 6px; padding: 6px 10px; overflow-x: auto`，并精简单图工具栏文案为 `夜间/白纸`、`拼版`、`300/600 DPI`、`复制图`、`PNG`、`PDF`、`SVG`（唯一主按钮）、`样式`（保留完整 `title` 悬浮提示）。

## 2. 自动化验证结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `node --check hosts/mac/web/app.js && node --check hosts/mac/web/prism.js && node --check tests/mac_app/node_ui_harness.js` | `0` | 全部前端脚本与 Node 校验脚本语法通过 |
| `python3 -m py_compile tests/mac_app/run_tests.py runtime/user_presets.py runtime/mac_bridge.py` | `0` | Python 语法通过 |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（版本 `2.14.1` / 构建号 `15`，4,618 条 Python 断言，32 项 MAC-APP-11A Node UI 校验，既有 07/08/09/09A/10/11 全部零回归，ImageJ1 2D 净积分比值 `0.9995–1.0008`，362 项受保护基线零改动） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过 |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS` |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |

## 3. 未在无头环境中验证的项目（待主人实机确认）

1. 真实 macOS `WKWebView` 下 `svg.getScreenCTM().inverse()` 在 Retina 缩放与窗口拖拽后的视觉跟手度；
2. `1×–6×` 滚轮缩放 + `Shift` 拖平移时重新框选四角手柄与划线分割线的实机手感；
3. 自研锚定式取色浮层 `#p-color-popover` 在 macOS 不同屏幕位置（靠近底边/右边）的弹出位置、2D 选色板拖拽流畅度与浅/深色主题视觉观感；
4. Prism 科研图表顶部工具栏在 `1120–1440px` 实机窗口下的单行显示宽度与不换行效果。

## 4. 备份与隐私说明

- 施工前备份位于 `<local>`（包含 `runtime/`、`hosts_mac/`、`tests_mac_app/`）。
- 仓库代码、测试脚本与本目录证据文件不包含任何真实实验图像路径、文件名、蛋白名、哈希或像素。
- 未执行可见 `.app` 弹窗启动，未执行 `git commit` / `git push`，未改动 `contracts/` 或 362 项受保护基线文件。
