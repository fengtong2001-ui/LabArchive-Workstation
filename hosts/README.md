# hosts/ — 宿主适配层（SHELL-01 无头模拟宿主）

本目录只包含 SHELL-01 的无头模拟宿主与模拟编辑器，用于在**不启动任何 GUI 窗口、不依赖平台窗口 API**的前提下注入键盘/文本/中文输入法组合/焦点/对话框/拖动事件并回放外壳命令路由。它不是正式 macOS/Windows 宿主，也不替代后续 `hosts/mac`、`hosts/win` 实机实现。

## 内容

- `headless/editors.py` — `MockDocumentEditor`：模拟编辑器/会话测试替身。持有内存草稿、已保存内容、草稿/已保存修订号、每会话撤销/重做栈、视图订阅集合；`insert_text`/`undo`/`redo` 只改本会话草稿；`save()` 仅把本会话内容以 UTF-8 写到自己显式绑定的夹具副本（同目录临时文件 + `fsync` + 原子 `os.replace`），并返回契约形状回执（`contractVersion` 1.0.0、`sessionId`、`transactionId`、`sha256`、`revision`、`savedRevision` 等），不触碰其他会话文件。读只读会话时返回 `read_only` 错误；空撤销栈返回 `empty_undo_stack`。
- `headless/host.py` — `HeadlessHost`：把合成输入注入 `shell.WorkbenchShell` 并记录每次输入的焦点/结果摘要：`press_key`、`type_text`、`ime_start/update/commit/cancel`、`click_pane`、`drag_pane_title`、`menu_command`、`page_command`。没有真实 window/keyWindow/剪贴板/输入法框架调用。

## 边界与说明

- 只导入 Python 标准库（`os`/`tempfile`/`pathlib`/`hashlib`）与 `shell`，不导入 GUI、网络或办公引擎 SDK（测试 `B04/B05` 静态核对）。
- 模拟编辑器的保存不是正式 STORE-01/IO-01 事务（无跨文件事务、崩溃恢复、备份策略）；只用于验证 SHELL-01 的“保存仅作用于当前会话”。
- 所有测试都在临时目录中的夹具副本上操作；仓库内 `tests/shell/fixtures/` 两个同名夹具只读，运行后散列不变。
- 未验证真实平台窗口/系统输入法/焦点环绘制/录屏。
