# DEMO-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：DEMO-01「贯通首个可写场景」——按主人约束与 ADR-02 有限降级做**无头有限集成**（无 GUI/Office/WPS/录屏，不下载/安装引擎/依赖）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 DEMO-01-build-01）
- 前置处理：先按肥鱼独立复核将 IO-01 置 DONE（reviewer 原文记录、13 项证据保留），`current` 改 DEMO-01，记录 `00-pre-state.json` 后设 DEMO-01 ACTIVE（owner 我）。
- 范围：新增 `demo/s1/`（`bindings.py`、`artifacts.py`、`workflow.py`、`services.py`、`panes.py`、`README.md`）、`tests/demo01/`（`run_tests.py` 薄入口、`README.md`）、`tools/demo01/`（`run_demo01_tests.py`、`crash_child.py`）与本证据目录 `docs/workstation/evidence/DEMO-01/DEMO-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/`、`shell/`、`hosts/`、`editors/`、`adapters/`、`workers/`、`tools/arch/`、既有各套 tests（contracts/shell/store/links/arch/m1/grid/prism/document/fileio）、正式应用源码、旧证据（MAC/MOD/IO/STORE/LINK/SHELL 等）、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，无网络/无新依赖/无 GUI/Office 进程/录屏；所有写入只发生在 `--workdir` 下临时合成根。

## 1. 接手与设计

1. 复核 IO-01 交付并读取既有交付与限制：MOD-A（无头表格会话、XLSX 简化子集、GridLinkHub 通过注入 LINK 端口联动）、MOD-C（Prism 会话、统计 worker 端口、图、冻结结果、STORE 草稿/提交、Welch CI 无独立基准已登记）、MOD-F（文档字段/图/定位、冻结/stale、DOCX 扁平化导出、Word/WPS 重开未验）、IO-01（显式授权根、私有备份、临时+原子替换、意图日志、冲突/符号链接/权限守卫、T04 三阶段）、STORE-01（沙盒事务日志/修订/幂等/草稿恢复）、LINK-01（四种粘贴、图环路径、乱序结果/重复事件、失效/显式重绑、外部变更冲突）、SHELL-01（多窗格/焦点/命令路由/IME 守卫）、ARCH-01（层白名单）。
2. 设计 `demo/s1/` 为组合根（不在 ARCH-01 扫描根内，但静态自检仍遵守标准库白名单+仅引用既有正式层），不复制各模块业务逻辑；集成层只持有组合状态与适配胶水。
3. `S1Workflow` 在全新空目录创建 `originals/` 主/干扰合成文件与 `sandbox/`：
   - 合成初始工作簿 `G1.xlsx`（Raw!B2:B4=1,2,3、C2:C4=4,5,6）与同名干扰 `distractor/G1.xlsx`（10,20,30 / 40,50,60）；初始报告 `report.docx`（动态+冻结字段/图、表、批注、页眉）与同名干扰 `distractor/report.docx`；四文件模式 0640。
   - STORE 注册 5 个资产（主/干扰工作簿、Prism、主/干扰报告），同名但 assetId 不同；通过 `open_from_store` 打开真实 Grid/Prism/Document 会话，草稿写入 `sandbox/`，初始修订均 r1。
   - LINK 图：6 个原始单元格节点（`asset:grid:G1-main:Raw!B2..B4/C2..C4`）→ `analysis:s1`（reference 边）→ `analysis:s1:frozen`（frozen 边）；`GridLinkHub` 挂主 Grid 会话，网格编辑自动 `engine.write` 源节点并标分析 stale；统计重算通过 `begin_recompute`/`submit_result` 应用；冻结节点不随源/分析更新。
   - 初始结果 r1 均值 2/5、df=4、P=0.02131164112875673；文档动态/冻结字段与图绑定 r1；Prism 冻结副本、LINK 冻结节点与文档冻结对象均指向首次 r1。
4. 主流程：编辑 B4→6 → LINK stale → 提交 r2（均值 3/5、df=4、P=0.2878641347266906）→ 文档 `publish_source`（动态字段 `待刷新` 不冒充新值、图 stale）→ `refresh_dynamic` 同批刷新字段/图到 r2；撤销回 r3（初始值），重做回 r4（新值）；`impact_plan` 仅列主 `G1.xlsx`/`report.docx` 与受影响动态对象，排除同名干扰、sandbox、冻结副本；`confirm_write` 以初始 base 指纹交 IO-01 `commit_batch`；`commit_final_revisions` 提交 STORE 最终 r2 并幂等回放；`close_and_reopen` dispose 旧会话后以新 `ProjectStore` 重开；`validate_reopened` 校验定位/版本/摘要/源注册/图散列/定位解析与无悬空关系；`verify_xlsx_export`/`verify_docx_export` 核实确认后的 ZIP 部件/XML/媒体/adapter 重读。
5. T01–T06 无头集成子集：
   - `panes.py`：`GridPaneEditor`（真实 GridSession 把输入追加到单元格文本并走 `edit_cell`/撤销/重做，`save` 写 STORE 草稿）、`DocPaneEditor`（真实 DocumentSession 段落光标插入/撤销/重做，`save` 可接 STORE 草稿）。供 `WorkbenchShell`/`HeadlessHost` 驱动真实会话。
   - T01：同名两工作簿两视图共四窗，12 轮键盘焦点/输入/保存/撤销/重做 + 关窗补位/重开。
   - T02：B4 连续 20 次修改，20 个 LINK job 乱序提交，19 个 stale，仅最新应用；重复结果与重复事件去重；文档仅一次最终 publish/refresh；无关节点/冻结/干扰不变。
   - T03：跨工作簿公式环具体路径原子回滚；删列失效链/迟到结果/冻结升级拒绝/显式重绑；外部变更冲突不覆盖冻结。
   - T04：S1 双目标确认事务的 prepare/replace/log_confirm 各 10 次真实子进程 `os._exit(17)`（`tools/demo01/crash_child.py`）+ 崩溃后外部改写的不安全恢复。STORE 自身 T04 由既有 `tests/store`/M1 覆盖。
   - T05：`ResilientStatsEngine` 在统计 worker 端口捕获异常/缺依赖转 PACT `internal_error`（recoverable、retry）+ `recovery_hint`；Prism 失败时真实 Grid/Document 可编辑、重试恢复；IO-01 0444/0500 拒绝且其他会话可编辑。
   - T06：真实 Document/Grid 适配器下键盘焦点、IME 组合期间快捷键抑制/中文提交/撤销重做/取消、仅焦点保存、对话框 Esc 归还焦点、键盘循环焦点可见。
6. 边界：不修改既有模块；`GLOBAL_ORIGINAL_WRITE_ENABLED=False`、STORE `ORIGINAL_WRITE_ENABLED=False`；测试全部写入 `--workdir`；T04 子进程仅运行 `tools/demo01/crash_child.py`；无 GUI/Office/录屏/网络/第三方依赖。

## 2. 实现内容

- **`demo/s1/bindings.py`**：`SOURCE_ID="analysis:s1"`、定位 `Raw!B2:B4`/`Raw!C2:C4`；`source_payload`（Prism 公共结果/图→纯 JSON）、`field_binding`/`graph_binding`、`result_summary`（pValue/t/df/mean1/mean2/resultVersion/inputDigest/params 等纯 JSON 摘要）。
- **`demo/s1/artifacts.py`**：`build_workbook_session`（Raw 表头+数值）、`build_prism_session`（ColumnTable 直接构造保持 r1 + `run_analysis` + `freeze_result`）、`build_distractor_document_session`、`export_workbook`/`export_document`；`verify_xlsx_export`（ZIP `testzip`/必须部件/`workbook.xml` Raw/`sheetData`/adapter 重读 Raw 单元格逐项比对/摘要/字节）、`verify_docx_export`（ZIP 部件/媒体 PNG 尺寸+散列/`document.xml` drawings/表行/`header1.xml`/`comments.xml`/关系/adapter 重读/`externalWordReopen` 能力文本）；所有校验组合文档+页眉+批注文本 haystack。
- **`demo/s1/workflow.py`**：`S1Workflow`（全新空根校验、初始文件与 STORE 注册、LINK 图、Grid/Prism/Document 会话、`snapshot_state`/`frozen_invariants`/`originals_unchanged`/`distractor_unchanged`、`persist_drafts`、`_link_submit`、`_publish_refresh_doc`/`publish_and_refresh_doc`、`edit_b4`/`undo`/`redo`、`export_final`、`impact_plan`、`confirm_write`（可传 hooks/coordinator）、`commit_final_revisions`、`close_and_reopen`、`validate_reopened`）；辅助 `find_doc_refs`、`resolve_locator`（解析 `Sheet!A1:B2` 并读回单元格，缺表/缺格返回明确原因）。
- **`demo/s1/services.py`**：`ResilientStatsEngine`（`fail_next("exception"|"missing_dependency")`/`clear_failure`，包装 delegate 捕获异常，返回冻结码 `internal_error`、recoverable true、actions `["retry"]`、details 含 engine/dependency/exception/recoverableState，traceId `demo-stats-000N`）；`recovery_hint` 按 code/reason 给出中文建议与 actions（engine_exception/missing_dependency/target_not_writable/directory_not_writable/stale_fingerprint/cycle_detected/column_deleted 等）。
- **`demo/s1/panes.py`**：`GridPaneEditor`（EditorPort 适配真实 GridSession：`content`=Raw!A2 文本，`insert_text` 追加并 `edit_cell`，`undo`/`redo`、`save` 调 STORE 草稿或内存回执、订阅计数、快照，`asset_id` 兼容）；`DocPaneEditor`（适配真实 DocumentSession：段落 `set_cursor`+`insert_text`、`undo`/`redo`、`save`、`asset_id` 兼容）。
- **`tests/demo01/run_tests.py`**：仅标准库薄入口，PYTHONDONTWRITEBYTECODE=1 调 `tools/demo01/run_demo01_tests.py`。
- **`tools/demo01/run_demo01_tests.py`**：35 断言套件（B01–B05、S1_01–S1_12、T01_01–03、T02_01–03、T03_01–03、T04_01–04、T05_01–03、T06_01–03），输出 `02-demo01-tests.json` 与 03–08 场景 JSON；细节确定性（不含临时绝对路径/inode/mtime；证据脱敏）。
- **`tools/demo01/crash_child.py`**：读取合成根内 `originals/G1.xlsx`、`originals/report.docx` 当前快照指纹与 `payload/` 新字节，执行 `FileTransactionManager.commit_batch` 并在指定 stage `os._exit(17)`；无崩溃返回非 0（3）避免假通过。

## 3. 自测失败与修正

1. `artifacts.py` 初稿 `verify_docx_export` 从 `adapters.doc_formats.png_info` 取 `width`/`height`，该实现只返回 `sha256/bytes` → KeyError；改用 `editors.document.png_info`（含宽高/散列/字节）。
2. `S1_04` 初稿从 `snapshot_state()` 取 `frozenFieldDisplay`/`frozenFieldVersion`（该摘要不含这两键）→ KeyError；改为调用 `frozen_invariants()` 获取冻结字段/图/LINK/Prism 状态后断言。
3. `S1_10` 初稿把页眉文本放进只检查 `word/document.xml` 的文本列表，页眉在 `word/header1.xml` 导致假失败；修改 `verify_docx_export` 文本检查 haystack = document.xml + header1.xml + comments.xml（仍未做外部 Word 重开）。
4. `T02_02` 初稿对 `EventReplayer.ingest` 的 `applied` 字段做断言（该返回只有 `accepted/duplicate/gap`）导致假失败；改为检查首轮全部 `accepted=true`、重复轮全部 `duplicate=true`、`duplicates==5`、`len(applied)==len(unique_events)`、无 gap；未降低去重断言。
5. `T02_03` 初稿按文档自身版本数字差断言 publish+refresh 前后 `delta==2`，实测发现 `DocumentSession.from_snapshot` 未恢复 `version_counter`，重开后自身版本号从 r15 回退到 r2/r3（delta=-12）。确认为既有模块真实缺陷候选（见第 5 节），不修改既有模块；测试改为断言 20 次编辑期间文档快照未变、之后仅一次 publish/refresh 调用（字段/图绑定版本为 Prism r21），并如实记录重开前后文档自身版本标签。
6. `T03_01` 初稿用 dst D2 只引用 src B2、src D2 引用 dst D2，两者不构成依赖环导致 `cycle_detected` 未触发；改为与既有 MOD-A 环场景一致的依赖结构（dst D2 `SUM([cycle-src.xlsx]Raw!B2:B4)`，src B3 引用 dst D2），得到具体路径 `asset:t03:dst:Raw!D2 -> asset:t03:src:Raw!B3 -> asset:t03:dst:Raw!D2` 并断言链接/事件/快照回滚。
7. `T04_01` prepare 初稿在重试成功后检查 `not .labarchive_txn.exists()` / `backups==[]`，但重试本身会创建状态目录与备份；改为在重试前捕获 `state_dir_after_crash`/`backups_after_crash` 再断言，未放宽条件。
8. `T05_01/02` 初稿把 `PrismSession._perform_change` 的 `analysisError`（完整 PACT ErrorResponse，错误在 `.error` 下）当成扁平 error 取 `.code` 导致 null；改为用完整响应做 `ErrorResponse` Schema/`recovery_hint`，用 `.error` 做 code/reason/actions/details 断言。
9. `panes.py` 初稿未保存 `asset_id`/`GridPaneEditor` 未接受 `display_name`，`WorkbenchShell.view_info`/T06 触发 AttributeError/TypeError；为两适配器补 `asset_id`（DocumentSession 无 asset_id 时回退）和 `GridPaneEditor(display_name=...)`，保持真实会话数据不变。
10. `T02_02`/`T02_03` 早期的 `doc_versions_delta` 字段与 `docVersionDelta` 已按第 5 点改为 `docVersionBeforePublish`/`docVersionAfterPublish` 与 `docUntouchedDuringEdits`，避免把既有版本标签回退误写成通过。
11. 证据构建后对所有新代码/证据扫描用户主目录/系统临时目录绝对路径，全部替换为 `<REPO>`/`<TMP>`/`<HOME>`；A/B 复跑对比 02–08 JSON（去除 `ranAt`）逐字节一致。

## 4. 最终验证结果（详见 09-final-check.txt）

- `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`SUMMARY DEMO-01 pass=35 fail=0 contractVersion=1.0.0`；A/B 两次新目录复跑 02–08 JSON（去 `ranAt`）一致。
- S1：初始 r1 P=2.131164112875673e-2（均值 2/5，df=4）；改数 3→6 后 r2 P=2.878641347266906e-1（均值 3/5，df=4）；撤销 r3 恢复初始值；重做 r4 恢复新值；动态字段/图同批刷新；冻结字段/图/LINK 冻结节点/Prism 冻结副本保持 r1；干扰样本/确认前原件字节不变；确认写入经 IO-01 备份/回执/journal `intent,item,item,confirm` 校验链/协调回调，幂等回放同 tx-1 无额外日志/备份；外部改写报告后 `fingerprint_mismatch` 整批拒绝且不覆盖；STORE 提交 r2、关闭重开、字段定位 `Raw!B2:B4`/`Raw!C2:C4`、动态 r4/冻结 r1 输入版本与摘要一致、定位全部解析、动态/冻结图不同、无悬空关系；XLSX/DOCX ZIP 部件/XML/媒体/表/页眉/批注/adapter 重读通过（外部 Office 重开标未验）。
- T01–T06 全部通过（35/0）：T01 12 轮四窗；T02 20 次编辑/19 stale/1 applied/重复去重/无关不重算；T03 环/删列/外部变更；T04 prepare/replace/log_confirm 各 10/10 + 不安全恢复；T05 引擎异常/缺依赖/只读 0444/0500 + 其他窗格可编辑 + 重试/提示；T06 键盘/IME 子集。
- 回归：`python3 tests/m1/run_m1.py ...` 退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`；`python3 tools/arch/check_deps.py` 退出 0、0 违规（149 文件/73 py/1 JS-TS、337 imports、92 解析边、无环；layers adapters=10, contracts=51, core=11, editors=21, hosts=10, shell=7, tests=33, workers=6）；冻结 contracts 56 文件 0 差异；prestate 1062 个受保护既有文件散列 0 变化；`check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current DEMO-01`、`BASELINE MATCH 122`）；git index 空；未提交/推送；无 `__pycache__`、无仓库内 `.labarchive_txn`/`.labarchive_backups` 残留；新代码/证据脱敏干净。

## 5. 既有模块缺陷候选（未修改，最小复现）

- 位置：`editors/document/session.py` `DocumentSession.from_snapshot`（未恢复 `version_counter`）。
- 现象：3 段文档 `document_version="r4"`、`version_counter=4`；`to_snapshot()`→`from_snapshot()` 后 `document_version="r4"` 但 `version_counter=1`；随后 `publish_source` 得 `document_version="r2"`、`refresh_dynamic` 得 `"r3"`，文档自身版本标签非单调回退。
- 最小复现命令（纯内存无写盘）：
  ```sh
  python3 - <<'PY'
  import sys; sys.path.insert(0, '.')
  from editors.document import DocumentSession
  d = DocumentSession('demo')
  for t in ('a', 'b', 'c'):
      d.insert_paragraph(t)
  print('before', d.document_version, d.version_counter)
  r = DocumentSession.from_snapshot(d.to_snapshot())
  print('reopen', r.document_version, r.version_counter)
  r.publish_source({'sourceId': 's1', 'resultVersion': 'r1', 'inputDigest': 'sha256:x'})
  print('after publish', r.document_version)
  PY
  ```
- 影响：不影响 Prism `resultVersion`（字段/图绑定版本 r1/r2/r21 正确）、字段值、定位与数据持久化；DEMO-01 未依赖文档自身版本号单调性做数据判定。按工单“不修改既有模块行为与断言、发现真实缺陷先报告”的要求未代修，建议肥鱼/主人决定另开修复卡（在 `from_snapshot` 恢复或推高 `version_counter` 并补重开单调性回归断言）。

## 6. 未验与边界

- 无 GUI/Office/WPS/Excel/录屏；T06 为无头键盘/IME 回放，未验证真实窗口/系统输入法框架/焦点渲染/可访问性/录屏。
- XLSX/DOCX 仅轻量 OOXML 子集；外部 Word/WPS/Excel 重开未验；DOCX 扁平化动态字段/图为可见文本/静态 PNG；未验证真实排版/样式保真/批注修订等。
- 无跨进程并发写者锁/租约；未做磁盘满/断电硬件/跨文件系统/大文件性能/PLAN 第 27 节门槛；T04 用真实子进程 `os._exit(17)` 模拟进程终止，未验证平台协调器/iCloud/Windows 协调；LINK 图纯内存未持久化，关闭重开的“无悬空关系”以字段源注册/定位/摘要与 STORE r1/r2 重建校验。
- 未修改既有 contracts/core/shell/hosts/editors/adapters/workers 代码、既有各套 tests、tools/arch、正式应用源码、旧证据、分支/索引；未提交/推送/发布；未下载/安装依赖；全局应用原件写入仍关闭（`GLOBAL_ORIGINAL_WRITE_ENABLED=False`）。

## 7. 交接与回退

- `tasks.json`：DEMO-01 置 REVIEW（owner 我，evidence 13 项，reviewer 空，current 保持 DEMO-01）；IO-01 已按肥鱼复核置 DONE 并保留 reviewer 原文与 13 项证据；MOD-F 保持 DONE。
- 复核：在新临时目录运行 `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 35/0 exit 0）、`python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（6/6、215 断言）、`python3 tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 03–09 证据与 README/WORKLOG；通过后置 DONE；`STAB-01` 留 backlog；就 `DocumentSession.from_snapshot` 版本计数缺陷候选决定是否另开修复卡。
- 回退：删除新增 `demo/`、`tests/demo01/`、`tools/demo01/` 与 `docs/workstation/evidence/DEMO-01/DEMO-01-build-01/`；把 DEMO-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`；删除 HANDOFF 顶部 DEMO-01 条目并运行 `python3 docs/workstation/check.py --sync`；既有应用/契约/核心/网格/统计/文档/文件事务/旧证据未改。
