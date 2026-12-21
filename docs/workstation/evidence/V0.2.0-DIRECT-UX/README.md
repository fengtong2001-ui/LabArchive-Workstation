# V0.2.0-DIRECT-UX 离线验证证据（`0.2.0`，构建号 `26`）

本轮围绕「零闪旋转、波峰主图大方框、组别原地改名、真·图内无缝编辑、Excel 单元格裂框根治与美颜、Prism 图上直操」完成 6 项升级，并在构建号 `26`（`V0.2.0-P1-POLISH`）一次性修齐终审全部 5 项 P1 边界问题与公开证据脱敏；保留全部既有 `v0.1.0–v0.1.2` 修复、ImageJ1 1.54p 等宽框 `diff = (0.0, 0.0)` 核心公式、362 项受保护基线与 42 项严格响应时限门禁。

## 1. 交付变更范围

- `runtime/user_presets.py`：新增 `rename_wb_group(old_name, new_name)`，支持重命名自定义与内置 WB 分组并保留原色与排序，内置组通过 `builtinKey` 跨重启持久化且不再复活旧内置名；拦截空名、超长与重名冲突。
- `runtime/mac_bridge.py`：在 `presets.wb_group` 接入 `action="rename"`。
- `runtime/prism_svg.py`：`STYLE` 新增可选字段 `plotWidth`（`240–760`）、`plotHeight`（`160–540`）、`sigOffsetY`（`-120–120`）与 `validate()` 边界校验；默认值保持旧项目几何完全一致。输出语义化 `data-role="x-axis" / "y-axis" / "group-label" / "y-tick-max"` 及 `data-group-id / data-group-name / data-group-index / data-palette-index`，导出 SVG 零 `data-direct-handle` 手柄。
  - **P1-5（多层显著性括号整体限幅）**：有显著性括号时基于最高层距顶边距统一计算 `eff_sig_off = max(sig_off, 24.0 - (top - 14 - max_level * 22))`，确保 `sigOffsetY = -120` 时多层括号依然保持 `22px` 清晰层距、零压扁重叠。
- `hosts/mac/web/app.js`：
  - `nbUpdateStrip()` 改用离屏 `new Image()` + `decode()` 预解码，再在同一 `requestAnimationFrame` 内原子切换 `img.src` 并清空 `img.style.transform`，消除旋转 1 帧回弹闪烁。
  - **P1-1（旋转并发竞态与解码失败恢复）**：在 `decode()` 后与 `requestAnimationFrame` 内二次复核递增 `reqSeq`，过期响应直接丢弃不写状态、不删回滚快照、不触发保存；把图像切换、状态提交、回滚基准清理与 `nbScheduleSave()` 合并到同一提交时机；解码/请求失败时保留最后一次成功渲染图像并清除脏 `transform`、提示错误。
  - `profile_peak` 主卡片新增绿色虚线「波峰测区大方框」（8 个拖动手柄、内部透传不影响分割线增删拖），主图右键菜单新增「重画波峰大方框」与「复位波峰测区为全图」（零新增工具栏按钮）。
  - **P1-2（波峰重画坐标与手柄外扩）**：`nbPatchStripCard()` 按目标 `nextCardImg` 实际 `src` 判断是否复用旧 `<img>`（切入重画模式立即显示完整源图 `fullPreviewDataURL`），`peakDraw` 依据真实渲染 `<img>` `src` 锁定源图/裁切坐标系；resize 手柄按完整源图边界 `[0, srcW] × [0, srcH]` 钳位，支持向内缩也支持向外扩回全图。
  - WB 组别胶囊改为单击原地切换 `.is-active`（修复整页重绘吞双击的问题），支持双击或右键菜单「重命名分组」/「删除分组」（自定义组可删），并同步更新所有胶块泳道、活动画笔、旧列表与用户预设。
  - **P1-3（对照组改名迁移、新胶默认与失败回滚）**：重命名 `nb.controlGroup` 或内置对照组时同步迁移 `nb.controlGroup`（`nbDefaultControl` 优先读取 `builtinKey === '对照组'` 当前名，避免与 `Ctrl` 混淆）；默认泳道初始化改为从 `userPresets` 读取重命名后的内置对照/实验组名；`presets.wb_group` RPC 失败时完整回滚全部泳道/画笔/对照/旧列表/`userPresets` 状态、提示错误并返回 `false`。
- `hosts/mac/web/prism.js`：
  - 无缝图内编辑扩展至 `chart-title`、`x-axis-title`、`y-axis-title`、`group-label`、`y-tick-max`：打开时将底层 SVG `<text>` 置 `visibility: hidden`（提交/取消后恢复），继承计算字体/字号/字重/颜色并动态扩宽。
  - **P1-4（防重绘重影、`Esc` 零残草稿与未改值失焦）**：输入阶段仅更新编辑框宽度与 `ui.canvasEdit.value`，提交时才写入样式并发 RPC（`Esc` 取消零残留草稿/无 `livePatch` 污染）；SVG 防抖重绘替换后自动对活动编辑器对应 `<text>` 重新套用 `visibility: hidden`；切图/切表/旧视图/`reset` 统一 `closeCanvasEdit(false, { silent: true })`；所有原地编辑（含 `y-tick-max`）值未变化时直接关闭不发 RPC、绝不把自动 Y 轴误锁为手动。
  - 图表直操层改为 SVG 同级 HTML 覆盖层 `#p-direct-overlay`（静止 `opacity: 0`，仅悬停/拖动可见；SVG 与导出文件始终 0 个手柄）：支持拖柱边调 `barWidthPct`（同步右栏滑块）、拖 X/Y 轴端与右上角调 `plotWidth/plotHeight`、拖显著性括号调 `sigOffsetY`，以及右键柱子弹出改色/重命名菜单（空白白纸保持导出菜单）。
  - **P1-5（`livePatch` 合并与拖拽取消回滚）**：`style()` 对同图待发 `liveTimer` 合并既有 `livePatch`/`liveExtra`（异图先 flush），确保改透明度后 180ms 内紧拖轴端/柱边不丢改动；`directDrag` 在取消或未移动时将柱子 `x`/`width`、轴端、括号 `transform` 及右侧 `barWidthPct` 滑块/读数完整恢复至拖拽前快照。
  - 顺带修复真实浏览器中 `paintSelectionClasses()` 对 `fh.dataset = {...}` 只读 getter 赋值抛 `TypeError` 的既有 Bug，改为 `fh.dataset.pfillHandle = '1'`。
- `hosts/mac/web/app.css`：新增波峰测区大方框（含拖拽缩放时 `.is-peak-resizing` 放开溢出）、组别行内改名、透明虚线无缝编辑框、直操手柄/悬浮读数胶囊、柱子右键菜单样式，并以更高优先级选择器覆写 Excel 数据表样式（不改动 `prism-workbench.css` 与 `prism-ux-v2.9.css`），使 `.prism-cell-input` 全满无边框、焦点环唯一落在 `<td>`（`2px #2563EB`）。
- `hosts/mac/web/app.html`、`hosts/mac/build-app.sh`：升级为 `0.2.0` / 构建号 `26` / `V0.2.0-DIRECT-UX`。
- `tests/mac_app/run_tests.py`、`tests/mac_app/node_ui_harness.js`、`tests/mac_app/edge_headless_verify.js`：
  - **P1-6（公开证据脱敏）**：`01-run-tests.json` 与 `01-run-tests.txt` 移除私有外部 WB 样本逐带明细数组 `imagejNetIntDenReconciliation`，仅保留汇总 `imagejNetIntDenReconciliationSummary`（`status` / `bandCount` / `allWithin1Pct` / `maxDeviationPct`）与 `scanPeakCounts`，并在写入前硬断言无逐带数组泄漏。
  - 补充全部 5 项 P1 回归断言（`run_tests.py` 3 层显著性括号 `sigOffsetY=-120` 防重叠；`node_ui_harness.js` 过期旋转 `reqSeq` 丢弃、解码失败保图、内置对照组改名 `NC` 迁移/新胶继承/归 1/RPC 失败回滚；`edge_headless_verify.js` 波峰手柄外扩与全图重画坐标、`y-tick-max` 未改值失焦保 `auto`、`Esc` 零残草稿、重绘防重影、取消拖拽恢复快照、透明度+拖轴合并保留）。

## 2. 自动化验证结果

| 命令 / 维度 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<external sample> python3 tests/mac_app/run_tests.py` | exit `0`（`PASS`，`6,474` 条 Python 断言） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | exit `0` |
| `python3 tools/arch/check_deps.py` | exit `0`（`violations: 0`） |
| `python3 docs/workstation/check.py` | exit `0`（`50 tasks, 104 cases`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | exit `0` |
| 真实无头 Microsoft Edge（`--headless=new`） | `75/75` 全通过，零未捕获异常 / 控制台错误 / RPC 错误 |
| 42 项热态 RPC 延迟中位数 | 全量低于严格阈值（`add=3.06ms / 25ms`、`move=3.05ms / 25ms`、`delete=3.07ms / 25ms`、`graph.update_style=1.97ms / 60ms`） |
| `profile_peak` 几何对齐 | 叠加层偏差 `[0, 0.03125, 0, 0] px`，气泡层偏差 `[0, 0] px` |
| `uniform_box` 对拍 ImageJ1 | `diff = (0.0, 0.0)` |
| 受保护文件与基线 | `362/362` 零改动；`runtime/wb_box_quant.py`、`prism-workbench.css`、`prism-ux-v2.9.css` 与施工前备份逐字节一致 |
| `Info.plist` | `CFBundleShortVersionString = "0.2.0"`，`CFBundleVersion = "26"` |
| 证据文件 | [01-run-tests.json](01-run-tests.json)、[01-run-tests.txt](01-run-tests.txt) |

## 3. 隐私脱敏与未验证项

- 本目录全部证据文件已扫描，不含本机绝对用户路径、用户名、真实样本文件名、图像指纹或私有样本逐带原始定量明细数组。
- **未验证项**：
  - 未启动可见桌面 `.app` 窗口，WKWebView 实机手势、触控板双指捏合惯性与实体中文输入法组合态尚未人工复核。
  - 未写入宿主机剪贴板；Adobe Illustrator / PowerPoint / Word 实际粘贴效果尚未人工复核。
  - 未执行 `git commit` / `git push`。
