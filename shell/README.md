# shell/ — 无头多窗格、焦点与命令路由（SHELL-01）

本目录是 SHELL-01 的无头工作台外壳层实现；只持有视图/布局/焦点/快捷键/命令路由/分层 Esc/IME 组合守卫状态，不含任何 UI 框架、平台窗口 API、文件系统或办公引擎 SDK（边界测试 `B03/B05` 静态核对）。

## 模块

| 文件 | 职责 |
|---|---|
| `layout.py` | `Pane` 与 `PaneLayout`：有序窗格列表、新增默认居右、关闭后余窗依次补位（列表收敛与槽位矩形左移/前移）、拖动/键盘换序、`horizontal`/`vertical`/`grid` 非负矩形。窗格只存 `pane_id`、`title`、`session_id`、`kind`、短期 `view_state`，不持有文档/会话数据。 |
| `keymap.py` | 快捷键注册与归一化（`Mod` 表示 macOS Cmd / Windows Ctrl 的抽象）、重复绑定冲突检测、默认 16 条无冲突绑定。 |
| `focus.py` | `FocusTracker`：当前 `focused_pane_id`、`focus_visible`、焦点历史、层栈（panel/dialog/drag/edit）；对话框层焦点在 dialog，关闭后返回 owner 窗格并保持可见。 |
| `errors.py` | 契约兼容结果信封：`ok_response` / `error_response`，复用冻结的 `contracts/` 1.0.0 错误码与统一错误字段，外壳路由原因放 `error.reason`/`details.reason`（如 `no_focus`、`ime_composing`、`dialog_modal`、`drag_active`、`empty_undo_stack`），不修改 `contracts/`。 |
| `workbench.py` | `EditorPort` 端口与 `WorkbenchShell`：会话注册、窗格打开/关闭/换序、焦点切换/轮换、命令分发、文字与 IME 组合、Esc 分层退出、事件日志。**保存/撤销/重做只作用于当前焦点窗格所属会话**；无焦点或组合期间拒绝/抑制。关闭窗格只调用 `unsubscribe` 释放视图订阅，不丢弃会话数据；`pane.reopen`（`Mod+T`）以新窗格读取该会话当前草稿/版本。 |

## 默认快捷键（`keymap.py`，全局唯一无冲突）

| 组合 | 命令 | 行为 |
|---|---|---|
| `Mod+S` | `file.save` | 保存当前焦点会话；其他会话/文件不变 |
| `Mod+Z` / `Mod+Shift+Z` | `edit.undo` / `edit.redo` | 撤销/重做当前焦点会话 |
| `Mod+W` | `pane.close` | 关闭当前焦点窗格；焦点移到相邻窗格；会话保留 |
| `Mod+T` | `pane.reopen` | 以新窗格（默认居右）重开最近关闭的会话，读取当前版本 |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | `pane.focusNext` / `pane.focusPrev` | 按布局顺序轮换焦点，焦点可见 |
| `Alt+1..4` | `pane.focus1..4` | 聚焦第 N 个窗格槽位 |
| `Alt+Left` / `Alt+Right` | `pane.moveLeft` / `pane.moveRight` | 焦点窗格左右移动（键盘换序） |
| `Mod+Shift+D` | `dialog.open` | 以焦点窗格为 owner 打开对话框层；焦点转到 dialog；模态期间其它命令被抑制 |
| `Mod+B` | `panel.toggle` | 打开/关闭侧面板层 |
| `Esc` | `app.escape` | 先退出最内层：dialog → 焦点返回 owner 窗格；drag → 取消拖动不换序；panel → 关闭面板；最后为无操作 |

## IME 与焦点规则

- IME 组合期间（`ime_start`→`ime_update`…→`ime_commit/ime_cancel`）：组合更新不修改文档；任何快捷键/文本输入/菜单命令被抑制（事件 `command.suppressed reason=ime_composing`），不保存、不换页、不换焦点、不关闭窗格；提交时一次性插入提交文本并生成一条撤销记录。
- 键盘焦点动作一律 `focus_visible=True`；鼠标点击可 `visible=False`，再次键盘导航恢复可见；对话框关闭后焦点返回原 owner 窗格并可见。
- 关闭焦点窗格时焦点按同索引补位到相邻窗格（越界取末尾）；全部窗格关闭后焦点清空，但会话仍保留在注册表。

## 边界

- 本目录只做无头模拟与端口边界，不是正式 GUI、不是 STORE-01（版本/恢复/正式事务）或 LINK-01 实现；`EditorPort` 的模拟实现位于 `hosts/headless/editors.py`，测试在 `tests/shell/`。
- 事件日志格式为内部回放用结构，不冒充正式遥测协议；跨模块仍以冻结的 `contracts/` 1.0.0 为准。
