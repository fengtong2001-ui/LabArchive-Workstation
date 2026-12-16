# SHELL-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：SHELL-01 多窗格和命令焦点（依赖 PACT-01 已 DONE；接手时 `current=SHELL-01`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `shell/`、`hosts/headless/`、`tests/shell/` 与本证据目录 `docs/workstation/evidence/SHELL-01/SHELL-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未改正式应用源码、旧证据、夹具、校验器、冻结的 `contracts/`、分支与索引；未提交/推送/发布；未安装依赖（仅 Python 3.9 标准库）；未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. PACT-01 已由肥鱼复核置 DONE（reviewer「肥鱼独立复跑 tests/contracts/run_tests.py：新 out-dir exit 0，97 PASS / 0 FAIL」；12 项证据保留）；`current` 先切到 SHELL-01，再置 SHELL-01 ACTIVE（owner 我，工单 SHELL-01-build-01），`check.py --sync` 退出 0。
2. 读任务卡（scope `shell/`、`hosts/`；accept「模拟器完成 T01、T06 的焦点与撤销子集，保存仅作用于当前会话」；resume「先用两份同名夹具和两个模拟编辑器，另见第 33 节关窗补位与换序」）、PLAN 第 08/10/11/12/27（T01/T06）/29/30/33/34 节、PACT-01 `contracts/` 1.0.0 与 ADR-01/02 结论。
3. 设计无头模拟：`shell/` 只持有布局、焦点、快捷键、层栈、命令路由与 IME 守卫状态，不导入 OS/文件系统/UI/引擎（符合规划 06/10/11/12）；`hosts/headless/` 提供无头事件注入与模拟编辑器测试替身（仅内存模型与自身文件原子保存，不冒充 STORE-01）；`tests/shell/` 用两份同名 `记录.md`（甲/乙）夹具与两个模拟编辑器实例，组成四窗格（每文件两个视图）回放 T01/T06 子集与第 33 节布局。

## 2. 实现内容

- `shell/layout.py`：`Pane`/`PaneLayout`，新增默认追加右侧，关闭时移除并保持余窗顺序收敛（补位），`move_pane`/`move_pane_by_step` 换序，`rects` 支持 horizontal/vertical/grid（2×2 等）返回非负不重叠槽位矩形。
- `shell/keymap.py`：修饰键/按键归一化（`Mod` 抽象 Cmd/Ctrl）、16 条默认绑定（保存/撤销/重做/关窗/重开/焦点轮换/槽位 1–4/窗格左右移/对话框/面板/Esc）、重复组合冲突检测。
- `shell/focus.py`：焦点跟踪、焦点历史、可见标记、层栈（panel/dialog/drag/edit）与焦点目标（pane/dialog）。
- `shell/errors.py`：`ok_response` / `error_response`，复用 PACT-01 1.0.0 错误码与统一错误结构（scope/recoverable/actions/traceId），路由原因放 `reason`/`scope.reason`/`details.reason`（如 `no_focus`、`ime_composing`、`dialog_modal`、`drag_active`、`empty_undo_stack`）。
- `shell/workbench.py`：`EditorPort` 协议与 `WorkbenchShell`：
  - `register_session`、`open_pane`（默认居右、订阅视图）、`close_pane`（退订视图、补位焦点、会话保留、记录最近关闭）、`focus_pane`/`cycle_focus`、`reorder_pane`/`move_focused_pane`、标题拖动 `begin_title_drag`/`drop_title_drag`、`panel_toggle`、`open_dialog`、`handle_escape` 分层退出。
  - `handle_key`（归一化查找绑定；组合期抑制；dialog/drag 模态期间除 Esc 外抑制）、`dispatch_command`（菜单/快捷键/页面统一路由；撤销/重做/保存/关闭只针对当前焦点窗格会话；`pane.reopen` 以新窗格读取当前会话版本）、`type_text`、`ime_start/update/commit/cancel`（组合更新不写入文档，提交一次性插入并只生成一条撤销；组合期间所有按键/菜单命令被抑制并记 `command.suppressed reason=ime_composing`）、`view_info`/`summary`/事件日志。
- `hosts/headless/editors.py`：`MockDocumentEditor`（打开夹具副本，草稿/已保存文本、草稿/已保存修订、每会话 undo/redo 栈、订阅集合；`save()` 用同目录临时文件 + fsync + 原子替换只写自己的文件并返回契约形状回执；只读会话返回 `read_only`；空栈返回 `empty_undo_stack`）。
- `hosts/headless/host.py`：`HeadlessHost`（`press_key`、`type_text`、`ime_*`、`click_pane`、`drag_pane_title`、`menu_command`、`page_command`，记录输入/结果/焦点摘要；无真实窗口/输入法框架）。
- `tests/shell/fixtures/dirA/记录.md` 与 `dirB/记录.md`：同名不同目录不同内容合成夹具；`tests/shell/run_tests.py` 实现 B0x 边界、T01 50 轮、T06 键盘+IME 子集、L01 第 33 节布局/补位/换序/重开；`--out-dir` 输出四份 JSON 证据。

## 3. 自测失败与修正（保留记录）

1. 首轮 `B04_hosts_headless_no_gui_network_engine` 失败：测试把 hosts/headless 允许的文件工具（`os`/`pathlib`/`tempfile`）同时列入全局禁用集合。修正：测试区分“shell 纯状态禁用文件/OS 模块”和“hosts/headless 禁用 GUI/网络/引擎但允许自身文件原子保存工具”，边界断言未放宽（shell 仍严格白名单）。
2. 首轮 `T01_final_drafts_and_disk` 失败：断言误把最终草稿与最后一次保存的磁盘文件要求相等（第 50 轮可能在末次保存之后又编辑/撤销）。修正：测试按 PLAN 09 区分草稿与已保存状态，磁盘应与末次保存快照 `saved_expected` 一致、草稿与模型 `expected` 一致；每轮保存时仍严格断言焦点会话磁盘更新且另一文件散列不变。
3. 首轮脚本 `AttributeError: savedRevision`：测试访问模拟编辑器属性名用了驼峰 `savedRevision`，实现为 `saved_revision`（快照 JSON 中才用 `savedRevision`）。修正测试属性名。
4. 写测试时自查发现 `handle_escape` 的 dialog 分支未带 `layer` 字段（T06 断言需要），已在运行前补 `res["layer"]="dialog"`；其余逻辑首次通过后未改动。
5. 以上均只改本卡自写测试/外壳代码，未改契约、正式源码或既有证据。

## 4. 最终验证结果

命令（仓库根）：`python3 tests/shell/run_tests.py --workdir <fresh> --out-dir <fresh>`，退出 0，**46 PASS / 0 FAIL**。

- B0x（9）：契约版本 1.0.0；夹具同名 `记录.md` 不同目录/内容；`shell/` 导入仅 `__future__/typing/dataclasses/math`+同层模块；`hosts/headless/` 无 GUI/网络/引擎导入；无 GUI 启动标识；错误信封通过冻结 PACT-01 `ErrorResponse` Schema（`code=invalid_command`, `reason=no_focus`, schema errors=0）；默认 16 快捷键无冲突且重复注册被拒（不破坏原绑定）；归一化确定性；仓库夹具运行前后散列不变。
- T01（10 条断言，50 轮）：`edits=50, saves=10, undos=16, redos=8`，A/B 各保存 5 次；`crossWrite=0, lostChars=0, wrongUndo=0`；每轮焦点切换可见、双视图同会话一致、保存只改焦点会话文件、另一会话草稿/磁盘不变；结束后关闭 pA2 后 `order=[pA1,pB1,pB2]`、焦点补位 pB2、A/B 数据不变，剩余 A 视图继续编辑/保存/撤销只动 A；关闭最后 A 视图后会话保留（A 订阅 0、B 订阅 2），`Mod+T` 重开新窗格 `pane-1` 追加右侧、读取当前草稿并可保存。
- T06（17 条断言，36 条宿主输入）：焦点轮换始终可见；IME 组合 `zhong`→`zhongwen` 期间 `Mod+S/Ctrl+Tab/Mod+W/Alt+2/Mod+Z` 全部 `suppressed=true reason=ime_composing`，文档/磁盘/焦点/窗格不变；提交“中文”一次写入且仅一条撤销；取消组合无痕；`Mod+S` 只保存 A（B 散列不变）；`Mod+Z`/`Mod+Shift+Z` 草稿与磁盘分离；B 会话撤销不影响 A、保存 B 不动 A；`Mod+B`+`Mod+Shift+D` 层序 `["panel","dialog"]`，对话框期保存抑制 `dialog_modal`，Esc 关对话框焦点归还 `pane:pA` 可见，再 Esc 关面板，再 Esc 无操作；Esc 取消拖动不换序；`Alt+Left/Right` 键盘换序；`Mod+W` 关窗焦点补位 B、`Mod+T` 重开读取当前内容；快捷键冲突检测与全部 16 绑定唯一解析；36 条输入后焦点均可见。
- L01（10 条断言，10 步快照）：三窗水平 480px→关 strip 后 720px 补位且 table 数据不变→开 prism 默认最右 960px→拖动 prism 到 index1→Esc 取消拖动不改序→拖动 table 到 index1→关闭全部窗格会话仍保留/订阅全 0→重开 table 读取当前版本并只保存自己文件→2×2 网格四窗非负不重叠→关首窗余窗槽位补位。
- 边界复核：`contracts/` 56 个冻结文件对 PACT-01 证据散列 0 差异；仓库夹具未变；全程未启动 GUI/未安装依赖。

## 5. 未验与边界

- 仅无头模拟：未验证真实 macOS/Windows 窗口、系统中文输入法框架、真实焦点环绘制、鼠标拖拽手感/触控板、录屏、三档视口截图、可访问性。
- 不是 STORE-01（正式会话/版本/冲突恢复/布局持久化）、LINK-01、完整 S1（统计/图表/文档联动）或真实办公引擎验收；模拟编辑器保存仅原子写自身文件，无备份/冲突重载策略。
- 模拟核心/编辑器、错误信封与事件日志不是正式遥测/正式 `core/` 实现；`contracts/` 1.0.0 冻结未改。

## 6. 交接与回退

- `tasks.json`：SHELL-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 SHELL-01-build-01，2026-12-16）」），证据登记本目录 11 个新文件并保留原设计输入 `evidence/UI-WB/README.md`；`current` 保持 SHELL-01；未置 DONE。
- 下一步：独立复核按 `tests/shell/README.md` 在全新 `--workdir`/`--out-dir` 复跑 `python3 tests/shell/run_tests.py`（预期 46 PASS / 0 FAIL，exit 0），抽查 `03/04/05/06`，核对原分支/HEAD/索引、冻结 `contracts/` 与旧证据未变；通过后置 DONE 解锁依赖项（STORE-01、ARCH-01 前置 PACT-01 已满足，可直接排期；LINK-01 需 STORE-01）。
- 回退：删除新增 `shell/`、`hosts/`、`tests/shell/` 与 `docs/workstation/evidence/SHELL-01/SHELL-01-build-01/`；把 `tasks.json` 中 SHELL-01 恢复 `state=TODO`、`owner=""`、`evidence` 恢复原 `["evidence/UI-WB/README.md"]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用/旧证据/夹具/契约未改。
