# MOD-A-build-01 证据入口

工单：MOD-A Excel 表格（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：
- `editors/grid/`：表格编辑器无头模型/会话（选区、编辑、粘贴矩形、填充、公式与缓存、撤销/重做、跨文件引用、STORE-01 端口、无头文本/公式/类型模型）
- `adapters/grid_formats/`：纯标准库表格格式适配器（简化 OOXML xlsx 子集、CSV/TSV 文本；显式 `unsupported_format`/`unsupported_capability` 降级）
- `tests/grid/`：薄测试入口与说明；套件实现 `tools/grid/run_grid_tests.py`
- 本证据目录 `docs/workstation/evidence/MOD-A/MOD-A-build-01/`（13 个文件）

复验命令（仓库根，全新临时目录；仅 Python 3.9 标准库，无网络、无 GUI、无第三方依赖）：
- `python3 tests/grid/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（回归 QA-01 M1 入口）
- `python3 tools/arch/check_deps.py`

## 验收映射

| 验收项 | 交付/行为 | 验证证据 |
|---|---|---|
| **A01 选区/编辑/粘贴矩形/撤销/0007** | `GridSession.select_cell/select_range/extend_selection_to`（Shift 扩选）；`begin_edit/update_edit/commit_edit/cancel_edit` 双击编辑会话（提交前不改模型）；`copy_selection/paste_clipboard` 粘贴矩形仅改目标区域、保留类型、公式平移；文本编号 `0007` 保持 `valueType=text`，在公式运算中也不转数字（返回 `#VALUE!` 缓存错误、文本单元格不变）；空源单元格清理目标矩形内对应格；`undo/redo` 单步恢复。 | 02/03 的 A01_01–A01_12；`03-a01-selection-edit.json` |
| **A02 公式/填充/缓存值** | `formula.py` 子集（数字/字符串/布尔、单元格/范围、`$` 相对/混合/绝对引用、`+ - * / ^ &`/比较、SUM/AVERAGE/MIN/MAX/COUNT/IF/ABS/ROUND/AND/OR/NOT，无 `eval`）；`fill_range` 向下/向上/向右/向左按偏移平移相对维并锁定 `$` 维；公式文本与 `cachedValue/cachedType` 分别保存并在输入变更后重算；非法语法/未知函数原子拒绝；本地环（含范围依赖）返回具体路径 `Sheet!A1 -> ...` 且不改状态；越界平移拒绝无部分写入。 | 02/04 的 A02_01–A02_11；`04-a02-formula-fill.json` |
| **A03 跨窗/跨文件引用** | 编辑器只通过注入的 LINK-01 兼容端口 `GridLinkHub`（无需导入 `core.links`）管理 `source cell -> target formula cell` reference 边；`pick_external_reference` 从另一窗格选区生成 `=[alias]Sheet!A1`；`=SUM([src.xlsx]Raw!B2:B4)` 初始缓存 8；修改源 B4 5→6 后目标 D2 缓存 8→9 且只更新一次（`external_update_count` +1、`RunCompleted` 1 次），重复 refresh 无操作；撤销源后恢复 B4=5、D2=8（+1 更新）；反向引用经 LINK-01 报 `cycle_detected` 并回滚具体路径 `asset:dst:Raw!D2 -> asset:src:Raw!B3 -> asset:dst:Raw!D2`，边数/事件/两侧工作簿均不变；未知别名 `invalid_ref`。 | 02/05 的 A03_01–A03_08；`05-a03-crossfile.json` |
| **Q05 同名工作簿与摘要隔离** | 在临时目录 `dirA/G1.xlsx`、`dirB/G1.xlsx` 写入同名工作簿（不同散列）；两侧保留文本 `0007`、日期 `2026-12-16`、公式 `=B2*2` 及缓存 6/10、空单元格 D5；将 A 的 B2 3→6 后 A 摘要变化、B 摘要（sha256/单元格/公式缓存）完全不变；更新后的 A 经 xlsx 往返仍保留全部类型/公式/缓存/空单元格；原临时文件散列不变。 | 02/06 的 Q05_01–Q05_05；`06-q05-samenames.json` |
| **未支持格式显式降级** | 适配器 `open_bytes`/`serialize_snapshot`：`docx/xls/ods/pdf` → `unsupported_format`；损坏 xlsx → `invalid_request`；含宏 zip → `unsupported_capability(macros)`；真实复杂夹具 `fixtures/复制预览.xlsx` → `unsupported_capability` 且不返回快照、夹具散列不变；CSV/TSV 文本往返保留 `0007`；含类型/公式的工作簿导出 CSV → `unsupported_capability`（不静默丢类型）；错误信封通过 PACT `ErrorResponse` 校验。 | Q05_06–Q05_10；`07-format-adapter.txt` |
| **STORE-01 草稿/事务与原件只读** | `GridSession.open_from_store/resume_from_store/persist_draft/commit_to_store` 仅通过注入的 `ProjectStore` 沙盒文本快照（`grid.workbook.v1` JSON）落盘：注册资产（Asset/Revision 校验）、编辑后 `persist_draft` 写 `draft.edit` 日志、新 store 实例 `resume_from_store` 恢复已确认草稿、`commit_to_store` 发布 r2 且同幂等键 replay 不新增修订、`attempt_original_write` 返回 `read_only/original_write_disabled`、`ORIGINAL_WRITE_ENABLED=false`；原件临时文件散列不变，日志前缀顺序正确，目录仅 `original/`、`sandbox/`。 | ST01–ST07；`08-store-draft-commit.json` |
| **边界与契约** | `editors/grid` 仅标准库 + 同目录，`adapters/grid_formats` 仅标准库 + 同目录；均无 os/pathlib/tempfile/shutil 直接文件访问、无 UI/网络/Office SDK 导入或启动 token；不改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 tests、`tools/arch/`、正式应用、旧证据、分支/索引；`tools/arch/check_deps.py` 0 违规（113 文件，adapters=6、editors=9、tests=24、workers=0；227 imports、61 解析边、无环）；冻结 `contracts/` 56 文件与 MOD-A 前 416 个受保护文件散列 0 变化。 | B01–B08；`09-final-check.txt` |

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时 git 状态/HEAD/分支、check.py 输出、QA-01 DONE / MOD-A TODO、冻结 `contracts/` 56 文件核对、416 个受保护既有文件散列、fixtures 三件套散列、`editors/`/`adapters/`/`tests/grid/` 起始不存在、工具环境 |
| `01-env-and-files.txt` | 平台/Python、`editors/`、`adapters/`、`tests/grid/`、`tools/grid/` 交付文件 SHA-256/字节 |
| `02-grid-tests.txt` / `02-grid-tests.json` | 全新 workdir/out-dir 运行 `tests/grid/run_tests.py` 的完整输出与脱敏结构化结果（**56 PASS / 0 FAIL**） |
| `03-a01-selection-edit.json` | A01 选区/双击编辑/Shift 扩选/粘贴矩形/撤销/文本 0007 结果摘要 |
| `04-a02-formula-fill.json` | A02 填充后公式文本与缓存值、混合引用、范围环路径、函数缓存 |
| `05-a03-crossfile.json` | A03 初始公式/链接数、源修改后目标、撤销恢复、跨文件环路径与回滚后边数、刷新日志、选取公式 |
| `06-q05-samenames.json` | Q05 同名工作簿散列/摘要前后、文本/日期/公式/空单元格、显式格式降级结果 |
| `07-format-adapter.txt` | 适配器能力声明、显式降级/不支持/复杂夹具拒绝断言摘录、夹具散列 |
| `08-store-draft-commit.json` | STORE-01 日志类型、提交修订、幂等回放、原件写入关闭、原件散列未变 |
| `09-final-check.txt` | 收尾校验：tests/grid 复跑与确定性、M1 回归、arch 检查、check.py 同步/无参/基线、git 状态与索引、冻结契约/受保护散列、文件散列、脱敏、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（含自测失败与修正） |

## 关键结果（2026-12-16 实测）

- `python3 tests/grid/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY MOD-A pass=56 fail=0 contractVersion=1.0.0`；A01_01–A01_12、A02_01–A02_11、A03_01–A03_08、Q05_01–Q05_10、ST01–ST07、B01–B08 全部 PASS；无 schema 校验错误。
- `python3 tests/m1/run_m1.py ...` 退出 0：`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（MOD-A 后既有 M1 全绿；未修改 tests/m1 配置/计数）。
- `python3 tools/arch/check_deps.py` 退出 0：`RESULT: ARCH CHECK PASS`，0 违规；新层 `editors=9`、`adapters=6`、`tests=24`，`workers=0`（absentRoots: workers）；旧代码例外 4 项仍列举。
- 归档证据脱敏：证据及交付源码无个人绝对路径/临时路径 token；无 `__pycache__` 残留。

## 未验与边界

- 无 GUI/窗口/系统剪贴板/输入法/渲染实现：A01–A03 是内部可用的无头表格模型/命令/协议层，不构成真实 WYSIWYG 应用或 Office 保真声明。
- 公式仅支持 README 所列子集，不支持数组公式/本地跨表引用/样式/合并/筛选/排序/图表/透视/宏/外部连接/真实公式引擎；文本编号不参与数值转换（算术返回 `#VALUE!`）。
- xlsx 仅为简化 OOXML 子集读写（无样式/图片/批注/合并/公式缓存回写之外的保真）；复杂真实夹具显式拒绝；CSV/TSV 仅文本型；未在 Microsoft Excel/WPS 中打开验证本适配器输出。
- `STORE-01` 持久化的是 `grid.workbook.v1` JSON 文本快照（沙盒 blobs/事务日志），原件写入仍关闭；未接入 IO-01 二进制候选写入或跨进程并发。
- 跨文件引用为一层源→目标同步刷新（内存 LINK-01 端口），无后台队列/取消/多级链式刷新；目标缓存更新不计入目标本地撤销栈；未跑 PLAN 第 27 节性能门槛。

## 交接与下一步

- `tasks.json`：MOD-A 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，evidence 13 项，reviewer 空）；`current` 保持 MOD-A；未置 DONE。
- 独立复核建议：全新临时目录运行 `python3 tests/grid/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 56 PASS / 0 FAIL，exit 0）与 `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言、exit 0）、`python3 tools/arch/check_deps.py`（0 违规）、`check.py` 与 `--baseline`；抽查 02–08 证据与 09-final-check、冻结契约/受保护文件未变。通过后置 DONE，再排下一张前置已满足卡（IO-01/MOD-C/MOD-F 可推进，STAB-01 留 backlog）。
- 回退：删除新增 `editors/`、`adapters/`、`tests/grid/`、`tools/grid/` 与 `docs/workstation/evidence/MOD-A/MOD-A-build-01/`；把 MOD-A 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 MOD-A 条目并运行 `python3 docs/workstation/check.py --sync`；既有应用/契约/核心/测试/旧证据未改，回退后 M1 既有 6 步仍可运行。
