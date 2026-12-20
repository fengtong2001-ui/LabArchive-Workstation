# MAC-APP-12（v2.15.0，构建号 17）验证与变更说明

## 1. 本轮范围与核心成果

彻底将 WB 定量升级为 **「ImageJ1 金标准等宽框扣上下环带背景 + 16-bit 动态范围 + 过曝预警 + 零闪回顶部局部更新 + 一站式精修工作台」**，保持既有 15 条 `prism.*` 契约、Excel 数据表手感（MAC-APP-11B）、不可变设计样式表及 362 项受保护基线零变动。

### A. 核心定量引擎 `runtime/wb_box_quant.py`（接入 `runtime/mac_bridge.py`）
- **默认模式 `quantMethod: "uniform_box"`**（「等宽框逐道（推荐）」），保留 `profile_peak`（「波峰切分」）作为可选切换兼容旧测试与无上下背景边的 1D 竖条夹具。
- **双向 2-pass 峰心跟踪 + 统一 `boxW × boxH`**：
  - 结合水平线性去基线峰心跟踪（`_horizontal_track_center_and_fwhm`）与垂直 FWHM 质心跟踪（`_vertical_track_and_fwhm`），彻底消除 ROI 边缘与渐变背景导致的第 1 道偏左/偏高误差；
  - 所有泳道统一等宽等高（细条带自适应 `22–38px`；粗/高分辨率条带至少包住 `1.35 × med_fwhm`，杜绝上下背景环带落入条带内部），完全与外围大 ROI 高度脱钩；
  - 通过最小二乘线性回归估测膜倾角 `estimatedTiltDeg` 并提供 `suggestedRotationDeg`（在 3° 倾斜 + 强线性渐变 + 脏角合成膜下实测估角 `2.98°`、4 道等强条带收敛至 `[1.0, 0.9997, 0.9995, 0.9996]`）。
- **逐道上下局部环带扣背景（严格等价于真 ImageJ1 1.54p）**：
  - 支持 `ring_mean`（默认，ImageJ 等价）与 `ring_median`（抗黑点）；
  - 与内置真 ImageJ1 1.54p（`image.roi` + `image.measure` 同框测 `IntDen - Area × BgMean`）对账误差 **`diff = (0.0, 0.0)`**（深色条带与浅色条带均为 `< 1e-6`）；过滤 `< 1e-7` 浮点零噪。
- **16-bit 原始动态范围与过曝检测**：
  - `decode_gray_native` 为 16-bit PNG 保留真实 16-bit `array('H')`（`maxVal = 65535`），仅在前端预览缩略图转 8-bit；非 90° 旋转对 16-bit 启用纯 Python `rotate_native_bilinear` 避免 `sips -r` 压成 8-bit；
  - 统计每道极值饱和占比 `saturatedPct`（深色 `== 0`，浅色 `== maxVal`），超过 `5%` 时标记 `saturatedWarning = true` 并在卡片显示 `⚠️ 过曝 X%（定量可能偏低）`。

### B. 所见即所得透明展示 + 跨图横向对齐校验
- 条带图叠加等宽实线测量框 + 上下绿色虚线背景环带（Marker 呈灰虚线 `M`），悬浮浮显 `L2 · 净灰度 ... · 背景均值 ... · 框 W×H px · 饱和 X%`。
- 条带卡片双行展示：**上方大字显示原始「净灰度」**，**下方胶囊显示「÷ 内参 · 归1 ×」**。
- 导出 TSV 追加 `测量模式 / 位深 / 框坐标(x,y,w,h) / 背景均值 / 饱和占比%`。
- 配对计算检查分子/分母归一化 X 中心偏差，超出 `12%` 时提示「检测到泳道横向位置可能错位，建议核对」。

### C. 彻底根治闪回顶部（`nbPatchStripCard` + `nbPatchResults`）
- 新增局部 DOM 增量补丁：`nbPatchStripCard(slotId)` 复用未变 `src` 的原 `<img>` DOM 元素（杜绝异步解码与高度塌陷）；`nbPatchResults()` 仅原地更新状态徽章与第 3 区结果；
- `renderWbNotebook()` 与回退路径均通过 `nbPreserveScroll` 双保险锁定 `.work-content.scrollTop`（同步回写 + `requestAnimationFrame` 兜底），并在 `app.css` 启用 `overflow-anchor: auto`。

### D. 一站式精修工作台 + 纯视觉增强 + 完整持久化
- Tab 1 顶栏同屏集成：旋转拉直（`−0.5° / 输入 / +0.5° / 0° / 一键自动拉直`、输入时 0ms CSS 旋转预览）、`等宽框逐道（推荐） / 波峰切分` 切换、框宽/框高/背景环/背景法、`首道=Marker` 一键开关、`套用同胶框布局`、`一键自动定位`；保留 `1×–6×` 缩放框选（Tab 2）与框拖拽/空白加框/点角×/右键删框（`beginDrag` `finish(completed)` 提交）。
- 新增 **`亮度` / `对比度` 纯视觉滑块 + `重置视图`**（纯 CSS `filter`，明确提示「仅视觉增强，定量始终读取原始像素」，底层定量数值纹丝不动）。
- `wbNotebook` 完整持久化保存 `quantMethod / boxW / boxH / bgBandPx / bgMethod / customBoxes / firstLaneMarker / visualBrightness / visualContrast`。

### E. 本轮顺手修复的 4 个实测边界问题
1. **旧 1D 全高竖条夹具**（无上下空白膜背景）按 ImageJ1 定义净灰度为 0，在 `replayMac09` 与 `run_mac09_scenarios` 显式指定 `profile_peak`；
2. **粗/高分辨率条带**：旧 `uni_h` 硬上限 `56px` 会让测量框与环带同时落入 82px 高条带内部得出 0，改为至少包住 `1.35 × med_fwhm`（细条带仍保持 `22–38px` 且外框高度翻倍不变）；
3. **倾斜 + 强渐变膜第 1 道偏左**：改用双向 2-pass 去基线峰心跟踪，将 4 道等强条带收敛至 `[1.0, 0.9997, 0.9995, 0.9996]`；
4. **`nbToggleMarker` 无 `replaceWith` 回退**：补齐 `if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook)`。

## 2. 自动化验证结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（版本 `2.15.0` / 构建号 `17`，4,759 条 Python 断言，29 项 MAC-APP-12 Node UI 校验，既有 07/08/09/09A/10/11/11A/11B 零回归，ImageJ1 对账 `diff=(0.0, 0.0)`，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过 |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js && node --check hosts/mac/web/prism.js && node --check tests/mac_app/node_ui_harness.js` | `0` | 全部脚本语法通过 |

## 3. 未在无头环境中验证的项目（待主人实机确认）

1. 真实 macOS `WKWebView` 下拖框/加框/删框、纯视觉亮度/对比度滑块流畅度以及长页面滚到中下部连续操作时的无闪回体感；
2. 真实 16-bit TIFF 经 macOS `sips` 解码时的位深保留行为（16-bit PNG 已全链路验证无损保留，包括非 90° 双线性旋转）；
3. 真实倾斜 WB 膜点击「一键自动拉直」后的视觉与定量结果（可先用实机截图核验 `estimatedTiltDeg` 方向）。

## 4. 备份与隐私说明

- 施工前备份位于 `<local>`（包含 `runtime/`、`hosts_mac/`、`tests_mac_app/`）。
- 隔离 `<temp>` 只读实图核验已即时清理且原图 SHA-256 零改动；仓库代码、测试脚本与本目录证据文件通过隐私扫描（`PRIVACY_CLEAN`）。
- 未执行可见 `.app` 弹窗启动，未执行 `git commit` / `git push`，未改动 `contracts/` 或 362 项受保护基线文件。
