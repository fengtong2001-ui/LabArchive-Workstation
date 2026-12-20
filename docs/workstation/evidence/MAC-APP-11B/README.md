# MAC-APP-11B（v2.14.2，构建号 16）验证与变更说明

## 1. 本轮范围与根治结论

针对主人在实机试用 `v2.14.1` 后反馈的 2 项硬伤（无其他无关功能），保持 `prism-workbench.css`、`prism-ux-v2.9.css` 原设计源文件字节级不可变，并保持既有 15 条 `prism.*` RPC 契约不变：

### A. 根治 Prism 科研图表「主标题 / X 轴 / Y 轴双击编辑框飞出白纸漂移并截断」
- **根因**：旧实现把 `<input id="p-canvas-edit">` 用写死的 `{x:180, y:18}` 挂载在带滚动/居中布局的 `.prism-svg-stage` 内部，导致完全脱离原 SVG `<text>` 位置并被截断。
- **修复（`hosts/mac/web/prism.js` + `hosts/mac/web/app.css`）**：
  - 新增顶层固定定位 portal `#p-canvas-edit-host`（直接挂载于 `document.body`，`position: fixed; z-index: 9000`），通过 `syncCanvasEditorPortal()` / `removeCanvasEditorPortal()` 管理生命周期；
  - 新增 `computeCanvasEditPos(rect, role, vw, vh)`，按被双击 SVG `[data-role]` 的实时 `getBoundingClientRect()` 精确居中锚定：
    - 宽度自适应 `clamp(max(rect.width + 64, 240), 240, min(560, vw - 32))`，长中文标题不截断；
    - Y 轴竖排标题改为水平横排舒适输入框（宽 ≥ 240px），锚定于包围盒中心并自动视口钳位；
  - 额外顺手修复 `closeCanvasEdit(true)`：提交前改为直接读取实时 `$('p-canvas-edit').value`（而非缓存 `ce.value`），避免 IME 上屏或未触发 `input` 直接按 `Enter` 时提交旧值；
  - 支持 `0ms` 实时更新底层 SVG 文字、中文 IME 守卫、`Enter`/失焦提交、`Esc` 取消恢复 `origValue` 并移除 portal，以及 `window` 缩放与滚动（捕获监听）实时重锚。

### B. 彻底修复 Prism 数据表「框选中间格漏白」并重构为正经 Excel 手感
- **根因**：`prism-workbench.css` 中 `.prism-grid tbody tr:nth-child(even) td:not(.prism-rn)` 特异性 `(0, 3, 2)` 高于旧的 `.prism-cell.is-selected` `(0, 2, 0)`，且缺乏真正的矩形选区模型与连续外框。
- **修复（`hosts/mac/web/prism.js` + `hosts/mac/web/app.css` + `hosts/mac/web/app.js`）**：
  1. **连续矩形选区（零漏白、连续蓝色外框）**：维护 `ui.sel = { anchor: {r, c}, focus: {r, c}, editing: boolean }`；以 `(0, 4, 2)` 特异性选择器为矩形内每一格统一施加 `.is-in-range` 浅蓝底色（彻底压过隔行斑马纹），并通过自定义属性叠加 `.sel-top / .sel-bottom / .sel-left / .sel-right` 形成一整圈连续 2px 蓝色外框；多选时活动锚格保留白底 `.is-active-cell`。支持单击选格、左键拖选（`beginDrag` 锁定且拖动中零整表 DOM 重建、零文字蓝选）、`Shift+点击`、`Shift+方向键`、列头/分组头选整列、行号选整行、左上角角标全选整表。
  2. **双态编辑（选中态 vs 编辑态）**：单击进入选中态（`readOnly`、隐藏闪烁光标，直接输入可打印字符立刻清空旧值进入编辑态）；双击 / `F2` 进入编辑态（保留完整原始浮点精度，失焦未改零写回）；`Esc` 恢复原值并退回选中态。
  3. **全键盘导航与批量删除**：方向键移格、`Enter` / `Shift+Enter` 上下移（末行提交自动扩充 1 行）、`Tab` / `Shift+Tab` 左右移并自动换行；选中态按 `Delete` / `Backspace` 单次原子 RPC 批量清空整个选区矩形（`prism.table.exclude { action: 'clear' }`）。
  4. **双向 Excel TSV 剪贴板（自动扩行列）**：选中态支持 `⌘C / ⌘X / ⌘V` 及原生 `copy / cut / paste` 事件（兼容 macOS 编辑菜单），保留原始数值精度；粘贴超出当前行列数时通过 `prism.table.paste` 自动扩展行与组列（保留顶部「粘贴 Excel」弹窗作为备选）。
  5. **表格专属撤销 / 重做（`⌘Z / ⌘⇧Z`）**：选中态直接走既有 `history.undo` / `history.redo`（`{ role: 'prism' }`），`app.js` 新增 `event.defaultPrevented` 守卫防止双触发；编辑态仍保留原生输入框文字撤销。
  6. **右下角填充柄（Fill Handle）**：在选区右下角渲染 `8×8px` 蓝色小方块（`cursor: crosshair`），拖动时虚线预览目标区（零整表重建），松手经 `beginDrag` 的 `finish(completed)` 单次批量提交；支持单值复制、2+ 格等差数值递增（如 `1, 2 → 3, 4, 5`、`2, 10 → 18`）与多值循环填充。
  7. **底栏实时选区统计与完整 Excel 右键菜单**：多格数值选区实时显示 `计数: N · 均值: X · 求和: Y`；右键选区内保留现有选区，弹出含 `剪切 / 复制 / 粘贴 / 清空内容 / 排除或恢复异常值 / 上下插行 / 删行 / 左右插组 / 删列` 的完整菜单。

## 2. 自动化验证结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（版本 `2.14.2` / 构建号 `16`，4,646 条 Python 断言，71 项 MAC-APP-11B Node UI 校验，既有 07/08/09/09A/10/11/11A 全部零回归，ImageJ1 2D 净积分比值 `0.9995–1.0008`，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过 |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js && node --check hosts/mac/web/prism.js && node --check tests/mac_app/node_ui_harness.js` | `0` | 全部前端脚本与 Node 校验脚本语法通过 |

## 3. 未在无头环境中验证的项目（待主人实机确认）

1. 真实 macOS `WKWebView` 下双击长中文主标题 / X 轴 / Y 轴标题时，`#p-canvas-edit-host` 固定浮层与原文字的视觉重叠精度及滚动/缩放重锚手感；
2. 真实鼠标拖选多行多列矩形、拖动右下角填充柄以及 `100%` / Retina 下 2px 连续蓝框与斑马纹覆盖观感；
3. 与真实 Microsoft Excel / Numbers 之间的系统剪贴板 `⌘C / ⌘X / ⌘V` 往返粘贴体验及 macOS 顶部「编辑」菜单响应。

## 4. 备份与隐私说明

- 施工前备份位于 `<local>`（包含 `runtime/`、`hosts_mac/`、`tests_mac_app/`）。
- 仓库代码、测试脚本与本目录证据文件不包含任何真实实验图像路径、文件名、蛋白名、哈希或像素；隐私扫描通过（`PRIVACY_CLEAN`）。
- 未执行可见 `.app` 弹窗启动，未执行 `git commit` / `git push`，未改动 `contracts/` 或 362 项受保护基线文件。
