# MAC-APP-09A 交付证据（v2.12.1｜构建号 12）

## 范围与根因修复

1. **全视野 4:3 WB 大图自动聚焦裁切与放大预览**
   - `runtime/gel_profile.py` 新增/强化 `detect_wb_crop_roi`（`_best_span` 支持 `max_gap` 跨泳道合并，差分阈值 `max(12, min(60, std*3.5+10))`）、`infer_roi_polarity`、`equal_lane_boundaries`：
     - 亮场白底全视野图自动剥离四周空白并聚焦膜区域（避免泳道间白底导致单峰误切）；
     - 暗盒黑框白膜全视野图由外向内剥离黑框并严格在 ROI 内判断极性为 `dark_bands`（消除暗框误导为白条带）；
     - 已裁切细长条带保持 `already_cropped`，与 ImageJ1 1.54p 2D 净积分光密度比值零回退。
   - `runtime/mac_bridge.py` 的 `wb_slot.open / wb_slot.update` 输出裁切放大后的 `previewDataURL`（匹配 `previewWidth/previewHeight`）、完整原图 `fullPreviewDataURL`、`sourceWidth/sourceHeight`、`cropRoi`、`autoCropped`、`boxKind`。
   - 顺手修复两处真实隐藏缺陷：
     - `gel_profile.py::_local_maxima` 右边缘等值平台越界（`i + 1 < len(values)` 守卫）；
     - `mac_bridge.py::_wb_slot_analyze` 在 `autoCrop: true` 时覆写 `autoCropped=False` 的状态 Bug，并引入显式 `keep_empty_segments` 参数以兼顾 `equalSplitCount` 保留平坦区泳道与旧版 `image.profile_recompute` 零回归。

2. **气泡零漂移对齐 + 大画布 1×–6× 缩放 ROI 框选**
   - `hosts/mac/web/app.js` 新增 `computeContainRect` 与 `nbAlignBubblesToImage`，按 `naturalWidth/naturalHeight` 与容器盒模型精确计算图像渲染矩形，泳道气泡按裁切后 ROI 相对坐标映射到图像正上方，消除留白漂移。
   - 条带卡主预览高度抬升（`min-height: 156px; max-height: 210px`），展示 `自动聚焦：白底膜` / `自动聚焦：暗盒白膜` / `已手动框选` 徽章。
   - `重新框选 / 微调条带` 抽屉内置 `min-height: 420px` 缩放视口（`1×–6×` 按钮与滚轮缩放、`Shift+拖拽` 平移、绘制/拖动/四角调整 `cropRoi`、`重新自动定位`、`重置全图`、中文极性选项「深色条带（白底）/ 浅色条带（黑底）」）。

3. **零模式切换分割线交互（曲线图与放大条带图双端同步）**
   - 空白区悬停显示竖向虚线落点预览（`data-nb-ghost`），**单击直接加线**；
   - 每条分割线配备 `±10px` 宽透明热区（`cursor: ew-resize`），悬停高亮、**左键丝滑拖动**，松手提交；
   - **3 种删除方式全部可用**：① 顶部常驻圆形 **`×`** 按钮；② **右键**（`contextmenu`）或**双击**分割线；③ 点击选中后按 **`Delete / Backspace`**（在输入框内自动屏蔽）；
   - 右上角提供 **`一键按当前 N 孔均分`** 与 **`恢复自动分割`**，附简短提示 `点空白处加线 · 拖线微调 · 点顶部×/右键删线`。

4. **粘性引导条遮挡修复与主按钮收口**
   - `hosts/mac/web/app.css` 为 `.topbar` / `.guide-strip` / `.alert-bar` / `.stage` 建立明确层叠与 `isolation: isolate`，`.work-content` 改为 `flex: 1 1 0; height: auto; min-height: 0; scroll-padding-top: 18px;`，`.wb-nb-card` 设 `scroll-margin-top: 18px`。
   - 顶部保留唯一蓝色主按钮 `#nb-send-prism-top`，底部 `#nb-send-prism` 调整为次按钮样式（同动作同禁用态），避免视觉打架。

## 自动化验证结果

全部 5 条核验命令退出码为 `0`（证据文件：`01-run-tests.json`、`01-run-tests.txt`）：
- 构建与签名：`构建/mac-app/实验档案工作站.app`（`2.12.1`，构建号 `12`），`codesign --verify --strict` exit 0；
- `tests/mac_app/run_tests.py`：exit 0，**4,405** 条 Python 断言通过，**71** 个 `previewDataURL` 维度与 PNG 校验通过；
- Node 专项与回归：
  - **MAC-APP-09A**：24 项检查通过（含合成 4:3 亮/暗场自动聚焦与 `dark_bands` 极性、`computeContainRect` 气泡对齐、1×–6× 缩放、均分保底平坦区、加线/拖线算术、顶部 `×`/右键/双击/`Delete` 三种删除、输入框守卫、`resetSplits`、`resetCrop`、`autoCrop`）；
  - **MAC-APP-09**：19 项通过；**MAC-APP-08**：23 项通过；**MAC-APP-07**：23 项通过；
  - Prism：105 Node / 45 数值 / 38 XML 通过；2.8.1：54 项通过；2.7.1：58 项通过；
- 只读环境变量注入实图回归：8 峰、8 正 AUC、±0.5° 扫描 `[8, 8]`、ImageJ1 2D 净积分比值 `[0.9995, 0.9995, 1.0008, 0.9995, 1.0008, 0.9999, 0.9998, 1.0006]`、原图哈希一致；
- 两张脱敏只读全视野样本（仅在临时隔离副本中验证，不含路径/文件名/蛋白名/哈希/像素）：均自动聚焦裁切放大、极性判定为 `dark_bands`、自动检出 5 个显著主峰、`equalSplitCount=6` 均精准输出 6 道，原图 SHA-256 零变化；
- 架构与文档：`tools/arch/check_deps.py` exit 0（0 违规）；`docs/workstation/check.py` exit 0；`node --check`（`app.js` / `prism.js` / `node_ui_harness.js`）exit 0；
- 受保护基线：362 个文件 `changed=0, missing=0`；无残留后台测试进程。

## 未验证项（如实登记）

- 未启动可见 `.app` 窗口或浏览器：真实 WKWebView 中的滚动观感、大画布滚轮缩放与 `Shift+拖拽` 平移手感、虚线落点预览与气泡像素级贴合度、物理触控板右键菜单及硬件中文输入法组合行为需主人实机双击复核。
- 实测全视野样本在自动模式下检出 5 个强主峰（极弱第 6 道需用户一键均分或点击空白补 1 条分割线调整）。
- 未做出版级打印预览与外部商业 Prism 交叉比对。
