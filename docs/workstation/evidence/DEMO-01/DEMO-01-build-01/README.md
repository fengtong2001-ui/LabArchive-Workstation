# DEMO-01-build-01 证据入口

工单：DEMO-01「贯通首个可写场景」无头有限集成（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
范围说明：按主人约束与 ADR-02 有限降级，本轮只交付**无头有限集成**（轻量 OOXML 适配器、无真实 Office 引擎、无 GUI/录屏/下载/安装依赖），不启动任何 GUI/Office/WPS/Excel/录屏；外部真实软件重开与完整引擎验收如实标未验。

交付位置：

- `demo/s1/`：组合根/集成层（`bindings.py`、`artifacts.py`、`workflow.py`、`services.py`、`panes.py`、`README.md`）
- `tests/demo01/`：薄入口 `run_tests.py` + `README.md`
- `tools/demo01/`：套件实现 `run_demo01_tests.py` + T04 崩溃子进程 `crash_child.py`
- 本证据目录 `docs/workstation/evidence/DEMO-01/DEMO-01-build-01/`（13 个文件）
- 任务文档：`docs/workstation/tasks.json`（DEMO-01 REVIEW，owner/evidence/resume）、`HANDOFF.md`（顶部 DEMO-01 REVIEW 条目与 IO-01 DONE 关闭条目）、`STATUS.md`（`check.py --sync` 重建）

复验命令（仓库根，全新空临时目录；仅 Python 3.9 标准库，无网络、无 GUI、无第三方依赖；写入只在 `--workdir` 下临时合成根）：

- `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 35 PASS / 0 FAIL，exit 0）
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（既有 6 步回归，6/6、215 断言）
- `python3 tools/arch/check_deps.py`（0 违规）
- `python3 docs/workstation/check.py --sync` / `python3 docs/workstation/check.py` / `python3 docs/workstation/check.py --baseline`

## 验收映射（无头有限范围）

| 要求 | 交付/行为 | 证据 |
|---|---|---|
| **S1 合成场景：同名干扰工作簿/报告** | 全新合成根 `originals/G1.xlsx`、`originals/report.docx` 与同名 `originals/distractor/G1.xlsx`、`originals/distractor/report.docx` 分目录、分摘要、分 STORE assetId（标题仍同为 `G1.xlsx`/`report.docx`），全部模式 0640。干扰样本全程字节不变；所有写入只针对显式合成根。 | `00-pre-state.json`、`01`、`03` 的 `S1_01`、`S1_04`/`S1_06`/`S1_07`/`S1_08`/`S1_09`；`03-s1-main-flow.json` |
| **初始分析与冻结副本** | MOD-A 表格 Raw B2:B4=1,2,3、C2:C4=4,5,6 → MOD-C `PrismSession`+`StatsEngine` 独立双样本双侧等方差 t 检验 r1：均值 2/5、df=4、t=-3.6742346141747673、P=0.02131164112875673（显示 0.02131164113），`RunResult` Schema 0 错误。MOD-F 文档插入动态/冻结 P 字段、动态/冻结图、表/批注/页眉；动态/冻结对象均绑定 r1；LINK-01 `analysis:s1` 经 6 个单元格节点→分析节点 reference 图并用 `paste(...,"frozen")` 冻结；STORE 初始修订均 r1。 | `03-s1-main-flow.json`（初始状态、frozenInitial、S1_02/S1_03） |
| **改数 3→6、图表/正文 P 值草稿同步** | `edit_b4(6)`：MOD-A 编辑 B4→`GridLinkHub` 自动写 LINK 源节点并标 `analysis:s1` stale；`begin_recompute`/`submit_result` 应用 r2 结果，Prism 均值 3/5、df=4、P=0.2878641347266906（0.28786413473）；文档 `publish_source` 后动态字段显示 `P = [待刷新：绑定 r1，源 r2]` 且值 None、图 stale 占位，`refresh_dynamic` 同批更新字段与图到 r2（字段显示 0.28786413473、图均值 3/5、PNG 变化）；冻结字段/图/LINK 冻结节点/Prism 冻结副本保持 r1 原值/原图；STORE 草稿草稿修订+1；确认前主原件字节仍等于初始散列。 | `S1_04`/`S1_05`；`03-s1-main-flow.json`（editB4） |
| **撤销/重做与影响范围** | 撤销：B4 回 3、Prism r3 恢复均值 2/5 与 P=0.02131164113、动态字段/图刷新到 r3，冻结/干扰样本/原件不变。重做：B4 回 6、Prism r4 恢复均值 3/5 与新 P，文档动态字段/图 r4；`impact_plan` 仅列 `originals/G1.xlsx`、`originals/report.docx` 两目标（含 base/current/new 指纹、新摘要），显式排除两个同名干扰文件、`sandbox/` 与冻结副本；列动态字段/图/LINK/Prism 版本与冻结 r1 版本。 | `S1_06`/`S1_07`；`03`（undo/redo/impactPlan） |
| **确认写入（仅临时合成副本，IO-01 备份/事务/冲突拒绝）** | `confirm_write` 以初始 base 指纹为 `expected_fingerprint`，调用 IO-01 `FileTransactionManager.commit_batch` 写两目标：协调钩子被两项替换各调用一次；回执两项 `replaced`、新指纹/模式 0640；`originals/.labarchive_backups/` 两个备份逐字节等于旧原件且模式 0640；`.labarchive_txn/journal.jsonl` 校验链 `intent,item,item,confirm`；干扰样本不变。同键同 payload 回放返回 `idempotentReplay=true` 同 tx-1 同回执，不新增日志/备份/写入。独立冲突场景：外部改写 `originals/report.docx` 后旧指纹确认被 `fingerprint_mismatch`（recoverable=true、actions `compare/reload/saveAs`）整批拒绝；主 G1 与外部报告字节/摘要均保持、无备份/日志/状态目录，恢复提示给出 compare/reload/saveAs。 | `S1_08`/`S1_09`/`S1_12`；`04-s1-confirm-io.json` |
| **关闭重开、字段定位与无悬空关系** | STORE 提交最终修订：grid/prism/doc 均 r1→r2，重复键 `idempotentReplay=true` 同修订；dispose 后旧会话草稿操作返回 `session_disposed`（actions `["reconnect"]`）；新 `ProjectStore` 重开：Grid B4=6 且快照与确认前一致，Prism 重算 P=0.2878641347266906/r4，文档动态字段 `P = 0.28786413473` 绑定 r4、非 stale，冻结字段 `P = 0.02131164113（冻结副本，来源 r1）` 绑定 r1；动态摘要=重开 Prism `input_digest`=字段摘要；冻结摘要=STORE Prism r1 重建摘要并匹配 LINK 冻结节点值；`locate_field` 返回 `sourceRefs=["Raw!B2:B4","Raw!C2:C4"]`、`inputVersion=r4`/冻结 r1、method `ttest_independent_two_sample`、参数 equal_variance=true/two-sided/alpha=0.05；全部定位逐个在重开 Grid 中解析到真实单元格；`sourceId` 在 `doc.sources` 注册；动态/冻结图版本 r4/r1、均值 3/5 与 2/5、PNG 散列不同；STORE 与文件写入门控保持关闭。 | `S1_11`；`06-s1-reopen-locate.json` |
| **导出 XLSX/DOCX 并做结构/部件级核实** | 读取确认后的磁盘 `originals/G1.xlsx` 与 `originals/report.docx`：XLSX ZIP 2 个必须部件齐、无损坏，`xl/workbook.xml` 含 `Raw`，`xl/worksheets/sheet1.xml` 含 `sheetData`，adapter 重读 Raw 单元格 B2/B3/B4=1/2/6、C2/C3/C4=4/5/6 全匹配，摘要 `cdb762d8…`；DOCX ZIP 必须在部件齐、`word/comments.xml`、`word/header1.xml`、2 张 PNG（散列与文档动态/冻结图一致）、2 个 `<w:drawing>`、4 行表、页眉/批注/中文标题/动态新 P/冻结旧 P/图注/表注均匹配，adapter 重读 2 图 1 表含冻结文本，`capabilities.externalWordReopen` 标 `unverified`，摘要 `3680de60…`。仅做结构/部件/XML/适配器重读核实。 | `S1_10`；`05-s1-export-verify.json` |
| **T01 同名四窗（无头集成子集）** | 真实 `GridSession`×2（同名 `G1.xlsx`）经 `GridPaneEditor` 接入 `WorkbenchShell`/`HeadlessHost` 四窗格；12 轮 `Alt+1..4` 焦点轮换（全部可见）、输入、`Mod+S` 3 次（仅焦点会话 store draftRev 增/另一会话不变/磁盘原件不变）、`Mod+Z` 4 次/`Mod+Shift+Z` 2 次：零串写、零丢字、零撤销错误；两视图读同一权威内容；`Mod+W` 关窗补位 `[pB1,pA2,pB2]`、订阅 2→1、余留窗继续编辑，`Mod+T` 重开最右 `pane-1` 读取当前草稿、订阅回 2。既有 `tests/shell` 完整 T01 50 轮未改并由 M1 运行。 | `T01_01–03`；`07-t01-t02.json` |
| **T02 连改/乱序/重复** | B4 连续改 20 次（末值 6），每步 LINK `begin_recompute` 生成 job 并记录当时 Prism 结果；20 个结果乱序提交：19 个过期结果 `stale/applied=false/historyOnly=true`，仅最新 job applied=true（Prism r21、均值 3/5、P=0.28786413473）；重复提交最新/过期结果均 `duplicateIgnored=true/applied=false`，节点版本与事件数不变；`EventReplayer` 重放 5 条重复事件按 eventId 去重、无 seq 缺口；文档在 20 次编辑期间快照未变，之后仅一次 publish+refresh 显示最新合法 P/图；冻结 r1、无关 LINK 节点 computeCount=0/版本未变、干扰样本与原件未变。 | `T02_01–03`；`07-t01-t02.json` |
| **T03 环/删列/外部改名或更改** | 跨工作簿公式环（dst D2 `SUM([cycle-src.xlsx]Raw!B2:B4)`，src B3 引用 dst D2）经 `GridLinkHub`/LINK 返回具体路径 `asset:t03:dst:Raw!D2 -> asset:t03:src:Raw!B3 -> asset:t03:dst:Raw!D2`，`cycle_detected`，链接数/事件数/两工作簿快照原子回滚。删列失效：`invalidate(...,"column_deleted")` 传播到 `analysis:s1`、`field:pValue`，`resolve`/`begin_recompute` 返回 `ref_invalidated`（recoverable=true，actions compare/reload/reselect），迟到结果 stale 仅进历史，冻结节点保留且 `upgrade_frozen` 被拒，需显式 `rebind_node`（audit seq 1）才恢复下游 stale 重算。外部变更：`report_external_change` 返回冲突新旧指纹/`locator=originals/G1-renamed.xlsx`/`overwritten=false`，非冻结链失效而冻结值/非 stale 保留。文件级外部修改冲突在 `S1_12` 验证。 | `T03_01–03`；`08-t03-to-t06.json` |
| **T04 三处故障注入（S1 确认写入）** | 对 S1 双目标确认事务，在 `prepare`/`replace`/`log_confirm` 各 10 次真实子进程 `os._exit(17)`：prepare 两目标旧、无状态/备份、恢复无待处理、重试成功；replace 第一目标新/第二旧、恢复从备份回滚第一目标使两目标旧、备份含旧字节、重试成功（最终日志 `intent,item,rollback,intent,item,item,confirm`）；log_confirm 两目标新、确认已持久化、恢复无待处理/冲突、同键重试 `idempotentReplay=true` 同 `tx-1`、不新增备份/日志。额外不安全恢复：replace 崩溃后外部改写 G1 目标，`recover_pending` 报 `external_modified_after_crash` 保留外部字节与旧备份、报告目标仍旧，journal 追加 `conflict`。STORE-01 自身 T04 崩溃由既有 `tests/store`/M1 回归覆盖。 | `T04_01–04`；`08-t03-to-t06.json` |
| **T05 引擎异常/只读/缺依赖** | 统计 worker 注入异常/缺依赖由集成层 `ResilientStatsEngine` 在端口边界捕获为 PACT `ErrorResponse`（code `internal_error`、recoverable=true、actions `["retry"]`、reason `engine_exception`/`missing_dependency`、缺依赖 details.dependency=`stats-backend`，Schema 合法）；Prism 返回 `analysisStatus=failed`/`analysisError`，结果不冒充成功；同时真实 Grid 会话改 B4、Document 会话插入中文文本均成功；清除故障后 `run_analysis` 成功并通过 publish/refresh 更新动态字段、保留草稿文本。只读文件 0444 与只读目录 0500 经 IO-01 返回 `permission_denied`（`target_not_writable`/`directory_not_writable`）且不写盘/无状态目录，其他 Grid/Document 仍可编辑，恢复提示含另存为建议。 | `T05_01–03`；`08` |
| **T06 键盘/IME 无头子集** | `WorkbenchShell`/`HeadlessHost` 接真实 Document/Grid 适配器：`Alt+1/2`、`Ctrl+Tab`/`Ctrl+Shift+Tab` 焦点可见；IME 组合“zhongwen”期间 `Mod+S`/`Ctrl+Tab`/`Mod+W`/`Alt+2`/`Mod+Z` 全部 suppressed=true/reason=ime_composing，无保存/焦点/窗格/内容变化；提交“中文”仅插入一次、焦点可见；真实 Document 撤销/重做恢复；IME 取消无痕；`Mod+S` 仅保存焦点会话；对话框层 `Mod+S` 被抑制、Esc 关闭后焦点返回 owner 窗格可见。无真实窗口/系统输入法框架/录屏。 | `T06_01–03`；`08` |
| **边界与复用** | 新增 `demo/s1` 静态导入仅标准库白名单+既有正式层，`tests/demo01/run_tests.py` 仅标准库，无 GUI/网络/Office SDK token；未修改既有 contracts/core/shell/hosts/editors/adapters/workers 行为/断言、未修改既有各套 tests（contracts/shell/store/links/arch/m1/grid/prism/document/fileio）与旧证据；冻结 contracts 56 文件 0 差异，DEMO-01 前 1062 个受保护既有文件散列 0 变化；M1 回归 6/6、215 断言；ARCH 149 文件/73 py/1 JS-TS、337 imports、92 解析边、0 违规（layers hosts=10、tests=33 等）；`check.py --sync`/无参/`--baseline` 均 0（OK 33 tasks、104 cases、current DEMO-01；BASELINE MATCH 122）。 | `B01–B05`、`09-final-check.txt` |

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时时间/平台、git 状态/HEAD/分支、check.py、任务状态（IO-01 REVIEW、DEMO-01 TODO）、冻结 contracts 56 文件核对、1062 个受保护既有文件散列、新旧目录存在性、fixtures 散列、工具路径 |
| `01-env-and-files.txt` | 平台/Python、`demo/`、`tests/demo01/`、`tools/demo01/` 全部交付文件 SHA-256/字节 |
| `02-demo01-tests.txt` / `.json` | 全新 workdir/out-dir 运行 `tests/demo01/run_tests.py` 的完整输出与脱敏结构化结果（**35 PASS / 0 FAIL**） |
| `03-s1-main-flow.json` | S1 初始 r1、改数 3→6、LINK stale/重算、文档 stale/同批刷新、草稿、撤销/重做、影响清单、冻结与干扰样本不变 |
| `04-s1-confirm-io.json` | 确认计划、IO-01 回执/备份/日志/协调调用/幂等回放、外部修改冲突拒绝 |
| `05-s1-export-verify.json` | 确认后的 XLSX/DOCX ZIP 部件、XML 文本、媒体散列、adapter 重读与外部重开未验 |
| `06-s1-reopen-locate.json` | STORE 最终修订/幂等、关闭重开、字段定位、输入版本/摘要、定位解析、冻结/动态图与无悬空关系 |
| `07-t01-t02.json` | T01 同名四窗 12 轮集成子集与关窗重开；T02 20 次连改/乱序/重复/无关节点 |
| `08-t03-to-t06.json` | T03 环/删列/外部变更；T04 三阶段各 10 次崩溃 + 不安全恢复；T05 引擎/依赖/只读容错；T06 键盘+IME 子集 |
| `09-final-check.txt` | 收尾校验：A/B 复跑与确定性、M1 回归、ARCH、check.py 三模式、git 状态/索引、冻结契约/受保护散列、01 哈希一致、证据散列、脱敏/`__pycache__`/残留扫描、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（含自测失败与修正、既有模块缺陷候选最小复现） |

## 关键结果（2026-12-16 实测）

- `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY DEMO-01 pass=35 fail=0 contractVersion=1.0.0`。
- S1 主流程：初始 P=0.02131164113（r1，均值 2/5、df=4）；改数 3→6 后 P=0.28786413473（r2，均值 3/5、df=4）；撤销恢复初始值（r3）、重做恢复新值（r4）；动态字段/图同批刷新，冻结副本、干扰样本、确认前原件字节均不变；确认写入两副本经 IO-01 备份/事务/回执/校验链日志并幂等回放；外部修改时整批拒绝且不覆盖；关闭重开后字段定位 `Raw!B2:B4`/`Raw!C2:C4`、输入版本 r4/r1、摘要与定位解析全部通过；XLSX/DOCX ZIP 部件/XML/媒体/结构核实通过。
- T01–T06 无头子集全部通过：T01 四窗 12 轮零串写/零丢字/零错误撤销；T02 20 次编辑仅最新合法结果应用、重复事件/结果去重、无关节点 computeCount=0；T03 环具体路径原子回滚、删列失效/迟到结果阻止/显式重绑、外部变更冲突不覆盖；T04 三阶段各 10/10 子进程崩溃通过 + 不安全恢复保留外部字节/备份；T05 引擎异常/缺依赖/只读结构化错误 + 其他窗格可编辑 + 重试/另存恢复提示；T06 键盘焦点/IME 抑制/中文提交/撤销重做/仅焦点保存/对话框 Esc 通过。
- 回归：M1 6/6、215 断言 exit 0；ARCH 0 违规（149 文件/73 py/1 JS-TS、337 imports、92 解析边、无环；layers hosts=10、tests=33 等）；check.py 三模式 0；冻结 contracts 56 与 1062 受保护既有文件散列 0 变化；A/B 复跑 02–08 语义/字节一致（仅 `ranAt` 不同，证据已说明）。

## 既有模块缺陷候选（未修改，最小复现）

- **观察**：`editors/document/session.py` 的 `DocumentSession.from_snapshot` 没有恢复 `version_counter`（重开后为 1），但保留快照里的 `document_version`（如 `r15`）；随后调用 `publish_source`/`refresh_dynamic` 时 `version_counter` 自增为 2/3，文档自身版本号回退（`r15`→`r2`→`r3`）。该现象在 T02 记录（`docVersionBeforePublish=r15`、`docVersionAfterPublish=r3`），不影响 Prism `resultVersion`、字段/图绑定版本（r21）、定位与数据正确性；未修改既有模块行为与断言。
- **最小复现**（纯内存，无写盘）：
  ```python
  from editors.document import DocumentSession
  d = DocumentSession("demo")
  for t in ("a", "b", "c"):
      d.insert_paragraph(t)
  # before: document_version == "r4", version_counter == 4
  r = DocumentSession.from_snapshot(d.to_snapshot())
  # after reopen: document_version == "r4", version_counter == 1
  r.publish_source({"sourceId": "s1", "resultVersion": "r1", "inputDigest": "sha256:x"})
  # after publish_source: document_version == "r2"（非单调回退）
  ```
- **建议**：按工单“不修改既有模块行为与断言、发现真实缺陷先报告”的要求，本卡不代修；请另开修复卡在 `from_snapshot` 恢复/推高 `version_counter` 并补回归断言（重开后版本号单调递增）。

## 未验与边界

- **无 GUI/Office/录屏**：未启动任何 GUI/Office/WPS/Excel 窗口、系统输入法框架或录屏；T06 为无头键盘/IME 事件回放，不证明真实窗口焦点/输入法候选窗/渲染/可访问性/录屏。
- **无真实 Office 引擎/外部重开**：XLSX/DOCX 为轻量 OOXML 子集适配器；仅做 ZIP 部件/XML/adapter 重读核实，**外部 Microsoft Excel/Word/WPS 重开未验**；DOCX 动态字段/图导出为可见文本/静态 PNG（不在 DOCX 中保存动态域/外部链接），动态/冻结行为仅内部快照/STORE 重开保持；未验证真实排版、样式保真、批注/修订/合并等。
- **并发/极端故障**：无跨进程并发写者锁/租约；未做真实磁盘满、断电硬件、跨文件系统、大文件性能测试、PLAN 第 27 节性能门槛；T04 用真实子进程 `os._exit(17)` 模拟进程终止，未验证平台协调器/iCloud/Windows 协调 API。
- **范围限制**：LINK-01 仍为纯内存图（未持久化到 STORE），关闭重开后的“无悬空关系”通过字段源注册/定位/摘要与 STORE r1/r2 修订重建校验，不声称关系图跨进程持久化；集成层为无头组合根，不进入正式 app/GUI 工程；未修改既有 contracts/core/shell/hosts/editors/adapters/workers 代码、既有各套 tests、旧证据、正式应用源码、分支/索引；未提交/推送/发布；未下载/安装依赖。

## 交接与下一步

- `tasks.json`：DEMO-01 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 DEMO-01-build-01，evidence 13 项，reviewer 空），`current` 保持 DEMO-01；不置 DONE。
- 复核建议：全新临时目录运行 `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 35 PASS / 0 FAIL、exit 0）、`python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言、exit 0）、`python3 tools/arch/check_deps.py`（0 违规）与 `check.py`/`--baseline`；抽查 03–09 证据与 `demo/s1/README.md`、`tests/demo01/README.md`；通过后置 DONE，并决定是否为 `DocumentSession.from_snapshot` 版本计数问题另开修复卡；`STAB-01` 留 backlog。
- 回退：删除新增 `demo/`、`tests/demo01/`、`tools/demo01/` 与 `docs/workstation/evidence/DEMO-01/DEMO-01-build-01/`；把 DEMO-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`（“用同名干扰文件执行第 04 节场景”），删除 HANDOFF 顶部 DEMO-01 条目并运行 `python3 docs/workstation/check.py --sync`；既有契约/核心/网格/统计/文档/文件事务/旧证据未改，回退后 M1 既有 6 步仍可运行。
