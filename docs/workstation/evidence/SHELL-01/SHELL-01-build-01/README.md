# SHELL-01-build-01 证据入口

工单：SHELL-01 多窗格和命令焦点（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`shell/`（纯外壳状态与命令路由）、`hosts/headless/`（无头宿主与模拟编辑器）、`tests/shell/`（测试与同名夹具）、本证据目录。
复验命令：`python3 tests/shell/run_tests.py --workdir <fresh> --out-dir <fresh>`（仅 Python 3.9 标准库，无 GUI、无网络、无第三方依赖）。

## 交付摘要

- `shell/`：`layout.py`（窗格列表/默认居右/关闭补位/拖动换序/水平·垂直·2×2 网格非负矩形）、`keymap.py`（16 条默认绑定、归一化与冲突检测）、`focus.py`（焦点/可见性/层栈 dialog·panel·drag）、`errors.py`（冻结 PACT-01 1.0.0 兼容错误信封）、`workbench.py`（`EditorPort` 与 `WorkbenchShell`：多窗格会话注册、焦点轮换/槽位、命令路由、IME 组合守卫、Esc 分层、保存/撤销只作用于当前焦点会话、关窗释放视图不丢会话、重开读取当前版本）。
- `hosts/headless/`：`editors.py`（`MockDocumentEditor` 模拟编辑器/会话：草稿/已保存修订、每会话 undo/redo、订阅计数、仅原子写自己文件的 `save()`）、`host.py`（`HeadlessHost`：注入键盘/文本/IME/点击/拖动/菜单/页面命令并记录输入与焦点结果；无真实窗口/输入法框架）。
- `tests/shell/`：两份同名夹具 `fixtures/dirA/记录.md`（sha256 `997d794c59b2…`）与 `fixtures/dirB/记录.md`（sha256 `ef0385d14d62…`，文件名同为 `记录.md`、目录/内容不同）；`run_tests.py` 覆盖 T01、T06 子集、第 33 节关窗补位与换序、边界检查，当前 **46 PASS / 0 FAIL，exit 0**。
- 未修改冻结的 `contracts/` 1.0.0（56 个文件对 PACT-01 证据散列 0 差异），未改正式应用源码、旧证据、夹具、校验器、分支与索引；未启动 GUI、未联网安装依赖。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时分支/HEAD、check.py、PACT-01/SHELL-01 任务状态、契约定点 56 文件散列核对、新文件起始散列、同名夹具散列 |
| `01-env-and-files.txt` | 平台/Python、两份同名夹具散列与大小、`shell/`、`hosts/`、`tests/shell/` 全部文件 SHA-256/字节 |
| `02-shell-tests.txt` / `.json` | 完整测试输出（46 PASS / 0 FAIL）与逐条断言结果 |
| `03-t01-50rounds.json` | T01 50 轮逐步记录、计数（50 edit / 10 save / 16 undo / 8 redo，A/B 各 5 次 save）、零串写/零丢字/零错误撤销统计、关窗补位/继续编辑/最后视图关闭/`Mod+T` 重开检查 |
| `04-t06-keyboard-ime.json` | T06 键盘+IME 回放：36 条宿主输入日志、焦点可见性轨迹、IME 抑制/提交/取消、保存仅当前会话、Esc 层序与焦点归还、快捷键冲突检测、关窗重开 |
| `05-layout-reorder-close.json` | 第 33 节布局 10 步快照：关闭补位矩形、默认居右、拖动换序、Esc 取消拖动、全部关闭保留会话、重开读取当前版本、2×2 补位 |
| `06-boundary-check.txt` | 静态边界核对：`shell/` 导入白名单零违规、`hosts/headless/` 无 GUI/网络/引擎导入、GUI 启动标识 0 命中、冻结契约 56 文件 0 差异 |
| `07-final-check.txt` | 收尾校验（`check.py --sync`/无参/`--baseline`、git 状态、证据散列、脱敏与范围确认） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 关键结果

- **T01（50 轮，四窗两同名文件两模拟编辑器）**：4 窗格 = 会话 A（`dirA/记录.md`）的 2 个视图 + 会话 B（`dirB/记录.md`）的 2 个视图，两个模拟编辑器实例同名显示 `记录.md`。50 轮轮换焦点输入（含中文）、每 3 轮撤销（其中每 6 轮重做）、每 5 轮保存：零串写（另一会话草稿/文件/散列始终不变）、零丢字（草稿逐字符等于模型且同会话两视图一致）、零错误撤销（仅还原焦点会话上一条，另一会话与磁盘不变）、保存仅作用于当前焦点会话（另一文件散列不变）。关闭一个窗格后焦点补位且其他窗格可继续编辑/保存/撤销；关闭某会话最后视图后会话草稿/版本保留、订阅降为 0，`Mod+T` 重开新窗格读取当前草稿并可继续保存。
- **T06 子集（仅键盘+中文输入）**：`Alt+1/2`、`Ctrl+Tab`/`Ctrl+Shift+Tab` 焦点轮换全程焦点可见；IME 组合 `zhong`→`zhongwen` 期间按下 `Mod+S`、`Ctrl+Tab`、`Mod+W`、`Alt+2`、`Mod+Z` 全部抑制（`reason=ime_composing`）且无保存/换焦点/关窗/改文档；提交“中文”仅插入一次并生成一条撤销；取消组合无痕；`Mod+S` 只保存当前会话（A 文件含中文，B 散列不变）；`Mod+Z`/`Mod+Shift+Z` 只改草稿不改已保存磁盘；面板+对话框层按 Esc 先关对话框并将焦点归还 owner 窗格、再关面板；对话框模态期间保存被抑制；Esc 取消拖动不换序；`Alt+Left/Right` 键盘换序；`Mod+W` 关窗后 `Mod+T` 重开读取当前内容；16 条默认快捷键无冲突、重复注册被拒；全部 36 条键盘/IME 输入后焦点均可见。
- **第 33 节布局**：3 窗格水平等分 480px；关闭 strip 后 image/table 左移补位为 720px 两列且 table 数据不变；新开 prism 默认最右；拖动 prism 标题到 index1 得 `[image, prism, table]`；Esc 取消拖动不换序；关闭全部窗格后 4 个会话仍保留（订阅全 0），重开 table 新窗格读取当前版本并仅保存自己的文件；2×2 网格 4 窗矩形非负不重叠，关闭首窗后余窗依次补位。
- **边界**：`shell/` 仅导入 `__future__/typing/dataclasses/math` 与同层模块（`B03`）；`hosts/headless/` 仅标准库文件工具与 `shell`（`B04`），无 GUI 启动标识（`B05`）；错误结果通过 PACT-01 冻结 `ErrorResponse` Schema 校验（`B06`）。

## 未验 / 边界

无头状态机模拟，未验证真实平台窗口/系统中文输入法/焦点环绘制/鼠标拖拽手感/录屏或三档视口；不是 STORE-01 正式会话/版本/恢复、LINK-01、完整 S1（统计/图表/文档联动）或真实办公引擎验收；未修改 `contracts/`。
