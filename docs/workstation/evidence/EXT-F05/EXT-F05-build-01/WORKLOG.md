# EXT-F05-build-01 施工记录（WORKLOG）

工单：EXT-F05「Word 批注回复、作者范围与修订接受拒绝（F05 扩展）」（phase EXT，role 文档，depends MOD-F/EXT-F04/GAP-01；scope「editors/document、审阅模型（从 GAP-01 子卡 GAP-EXT-word-F05-macos-arm64 立卡）」；accept「F05 通过：添加批注，开启修订，接受再撤销；作者、范围、回复与修订不串段」；resume「在 editors/document 增量实现精确范围批注/作者/回复线程与修订追踪/接受拒绝/撤销重做（保持 tests/document 47/0、demo01 35/0、ext_f04 26/0 与旧批注/快照/DOCX 兼容）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-F05 卡（开工时 TODO，owner/evidence 空，current=EXT-F05；43 任务/DONE 38/TODO 5）、GAP-01 子卡 `GAP-EXT-word-F05-macos-arm64`（P1，weight 3，catalogId F05，profile Word，capability 审阅，operation「添加批注，开启修订，接受再撤销」，passCondition「作者、范围、回复与修订不串段」）、`catalog.tsv` F05 行、`PLAN.md` F05 行、`contracts/` 1.0.0、`editors/document/{README,session,sections,layout,envelope,imaging,__init__}.py`、F04 现状与 `tests/ext_f04`、`tests/document` 47/0（Q06/F01 批注与 DOCX 断言）、`tools/document`（静态/WPS/Q06/DOCX）、`tests/demo01` 35/0、`adapters/doc_formats` 只读了解 DOCX comments.xml/无修订部件限制、GAP 卡 evidence 文件。
2. 边界决定：新增 `editors/document/review.py`；最小修改既有允许文件 `editors/document/{session.py,README.md}`（2 个）；不改 `layout.py`/`sections.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器、`workers/`、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据、任何守卫 runner、旧测试断言；无第三方库/下载/安装/联网/GUI/Word/WPS/LibreOffice/打印机/外部桌面软件/真实文档访问；不提交/推送。
3. 修改任何代码/测试前捕获 `00-pre-state.json`（先建证据目录）：
   - `protectedTreeFileCount=1591`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-F05`、2 个允许修改的既有文档文件 `editors/document/{README.md,session.py}`；**不排除任何守卫 runner**，因预期不改守卫；包含全部 20 个 F04 守卫、其他旧 tests/tools、adapters/doc_formats、旧证据、catalog、fixtures）。
   - `allowedScopeOriginalHashes` 2 文件原散列；`authorizedRegressionGuardOriginalHashes={}`；`contractsFrozenCheck={compared:56,diff:[]}`；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` F05；`tasksState` EXT-F05 TODO/current=EXT-F05/43/DONE 38/TODO 5；新路径 `editors/document/review.py`/`tools/ext_f05`/`tests/ext_f05` existenceBefore=false。
   - 01 capture 后未改 `00-pre-state.json`；旧 prestate/旧证据未改。
4. 置 EXT-F05 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F05-build-01，2026-12-17）），current 保持 EXT-F05；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 43 tasks, 104 cases, current EXT-F05；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/document/review.py`（新增，仅标准库 `copy`/`re`）**：
   - 常量/错误：`REVIEW_SCHEMA=doc.review.v1`、`MAX_AUTHOR_LENGTH=80`、`MAX_INITIALS_LENGTH=16`、`MAX_COMMENT_TEXT_LENGTH=2000`、`MAX_REPLY_TEXT_LENGTH=2000`、`MAX_REVISION_TEXT_LENGTH=4000`、记录字段键集合；`ReviewError(reason/message/details/code)` 与 `_safe_detail` JSON 安全详情。
   - 校验/构造：`normalize_author/initials/comment_text/reply_text/revision_text/offsets/comment_id/revision_id`；`make_range_comment`（记录 `commentId,blockId,start,end,text,author,initials,selectedText,status="open"`）、`make_reply`（`replyId,rootCommentId,parentCommentId,author,initials,text`）、`make_revision`（`revisionId,author,type,blockId,start,end,text,status="pending"`，`end-start == len(text)`）。
   - 状态/偏移：`ensure_review_state`（初次创建从旧 `comments` 初始化 `commentOrder`）；`check_pending_overlap`（范围有交集或零长插入严格落在 pending 内部 → `revision_overlap`；边界允许）；`adjust_pending_revisions`（同段编辑后偏移确定性平移：`re<=start` 不变、`rs>=end` 平移 `new_len-(end-start)`、异常重叠拒绝）。
   - 查询：`find_root_comment`（根/回复解析到根与 parent）、`find_comment_record`、`replies_for_root`（顺序 `sequence` 1 起）、`comment_view`（旧批注 block anchor 与范围批注 `range/currentText/stale/orphaned` 视图）、`list_comment_views`（`commentOrder` 合并旧/新批注，可按 block 过滤）。
   - 严格快照：`validate_review_snapshot(review, blocks, legacy_comments)` 校验固定键/schema/trackChanges/reviewAuthor/范围批注字段与唯一 ID（不与旧批注冲突）/回复结构、root-parent 一致与唯一 ID/修订字段、ID 唯一、长度与范围一致/pending 块存在且文本切片匹配且同块不重叠/`commentOrder` 集合与唯一性；错误统一 `ValueError`。
   - 能力：`F05_PROFILE`/`f05_profile_info`、`F05_CAPABILITIES`（9 项：supported 5/limited_degradation 1/unsupported 1/unverified_external 2）、`f05_capability_report`、`F05_UNVERIFIED_EXTERNAL`/`f05_unverified_external_report`（`verified=false`，8 features 全 false、未下载/安装/启动声明）。
2. **`editors/document/session.py`**：
   - 导入 review 符号；实例新增 `self.review=None`；`_state`/`_restore` 纳入 `review`；`_perform_change` 优先捕获 `ReviewError` 返回 PACT `ErrorResponse` 并整态回滚。
   - 旧路径保持：旧 `add_comment` 合法调用仍返回 `{commentId,targetBlockId}` 结果、写 4 键 `self.comments`、区块 `commentRefs`、不创建 `review`；`insert_text` 在 `review is None` 时保留原代码路径/结果；旧快照/DOCX/撤销语义保持。
   - 新 API：`add_comment_range`/扩展 `add_comment(block_id,start,end)`、`reply_to_comment`、`get_comment`/`comment_thread`/`list_comments`、`enable_track_changes`/`set_review_author`/`get_track_changes`、`insert_text_at`/`delete_text`/`replace_text`、`accept_revision`/`reject_revision`/`accept_all_revisions`/`reject_all_revisions`/`list_revisions`；辅助 `_text_block_map`/`_tracking_enabled`/`_pending_revision_count`/`_review_author`/`_ensure_review`/`_validate_text_target`/`_apply_text_edit`/`_add_revision`/`_check_no_pending_revisions`/`_detach_legacy_comments`/`_resolve_pending_revision`/`_resolve_revision`/`_resolve_all_revisions`。
   - 修订行为：追踪开启：插入立即显示并记 `insert`；删除保留可见文本并记 `delete`（接受才移除，拒绝保留/恢复）；替换=旧范围 `delete` + 旧范围前 `insert`（可见 `前缀+新+旧+后缀`；双接受=新文本、双拒绝=原文）；既有 `insert_text` 光标路径在 review 存在且追踪开启时记 insert 并平移既有 pending；关闭追踪后编辑不建修订但仍平移 pending 偏移并拒绝重叠；`split_paragraph`/`delete_block` 遇块有 pending 修订 → `revision_conflict`；`delete_block` 保留范围批注为 orphan（不迁移）、旧批注按 F01 移除并清 `commentRefs`/commentOrder/replies，撤销可恢复。
   - 快照：`to_snapshot` 仅 `review is not None` 追加 `review`；`from_snapshot` 含 `review` 时 `validate_review_snapshot` 严格校验，不含时 `review=None` 兼容旧快照；`_seed_counters_from_blocks` 扫描范围批注/回复/修订 ID 继续生成；`export_snapshot` 不输出 `review`，只保留旧 `comments`（范围批注/回复/修订不进 DOCX）。
3. **`editors/document/README.md`**：模块表新增 `review.py` 行、扩展 `session.py` 行；新增 EXT-F05 章节（兼容/快照键、范围批注/作者/锚点 stale/orphan 规则、回复线程、追踪可见语义/偏移/重叠/结构限制、接受拒绝/undo/redo、快照严格校验/DOCX 忽略、能力 5/1/1/2 与外部 `verified=false`）；修正边界限制描述。
4. **测试/证据**：`tests/ext_f05/run_tests.py` 薄入口 + `tests/ext_f05/README.md`；`tools/ext_f05/run_ext_f05_tests.py` 27 断言（B01–B05、C01–C04、R01–R03、T01–T04、A01–A03、S01–S03、U01–U03、K01–K02）+ `tools/ext_f05/README.md`；输出 02 与场景 03–10；ADR-23/README/WORKLOG/最终证据（16 文件）。

## 3. 自测失败与修正（保留记录）

1. **旧路径/新方法初稿补丁遗漏 `insert_text` 追踪集成**：初稿在 session.py 替换 `insert_text` 锚点时只是把新辅助方法追加在旧 `insert_text` 后面，未替换旧函数体；首轮 ext_f05 T03 实测 `revisionsTracked=[]`（旧光标 insert_text 不生成修订）即暴露。随后将 `insert_text` 改为双路径：`review is None` 保留原实现精确兼容，`review is not None` 时执行 pending 重叠检查、偏移平移、可见文本编辑、追踪时 `_add_revision("insert")`，并保留旧结果字段/游标语义；修正后 T03 生成 rev1/rev2 且关闭追踪后旧 insert_text 不建修订但平移偏移，27/0。
2. **响应顶层便利字段遗漏 `tracked`**：首轮 T01 失败，原因是 `insert_text_at`/`delete_text`/`replace_text` 的 `_perform_change` 嵌套 result 已有 `tracked`，但顶层 enrich 未复制；补上顶层 `tracked`（以及已有 blockId/paragraphText/revisionId/revision 等）后 T01 通过；未改业务断言。
3. **测试期望值与实际全局 ID/偏移不符**：
   - R02 首轮期望 thread1 replyId 为 `rp1,rp2,rp3`，实际跨线程全局生成顺序应为 thread1 `rp1,rp4,rp5`（rp2 属 thread2，rp3 属 thread3）；修正测试期望为真实隔离线程 ID 并保留每线程文本/回复数/过滤验证，非放宽隔离断言。
   - T02 期望删除文本手写 `"12"`，实际 `Y123456` 的 [2,4] 切片为 `"23"`；修正期望文本 `"23"`，偏移仍严格按实现规则验证。
   - A02 `undo` accept_all 后期望状态顺序写反；按操作顺序实际为 `[/pending/,/pending/,accepted,/pending/,/pending/]`（仅 rev3 先被接受）；修正测试期望并保留 undo 前后 pending 数量/文本精确核对。
   - S02/README 严格畸形快照数实际为 49 类（初稿说明写 51），以测试实跑 `invalidSnapshots` 长度 49 为准记录证据/README。
4. **U01 重开比较快照时机错误**：首轮 U01 失败因 `reopened` 在追加 `a80` 长批注前捕获，断言却拿它与追加后的 `d.to_snapshot()` 比较；改为与捕获时的 `snap_before_a80` 比较，仍保留 Unicode 选中/回复/4000 修订文本/重开完全一致与边界错误原子断言。
5. **U03 错误审计用例设计不命中重叠**：首轮 U03 的 `insert_text_at(p1,0,"x")` 落在 pending 修订起始边界（规则允许边界插入），未触发 `revision_overlap`，导致状态变化被审计判失败；改为在 p2 pending 删除范围 `[2,4]` 内部 offset 3 插入，稳定触发 `revision_overlap`，并保留状态/版本/planDigest/undo 栈全不变审计。修正后记录错误 85 条、35 种 reason、2 种 code，全部 PACT ErrorResponse Schema 合法、allCleanJson=true。
6. **其余首轮失败均为未更新 README/快照占位**：B03/B04 首轮失败因 `editors/document/README.md` 尚未写 F05 内容（allowedScopeChanged 仅 session.py、readmeOk=false）；补齐 README 后 B03 protected 1591/允许 2 文件 changed、B04 static/wrapper/readme 全通过。首轮 ext_f05 最终 20 PASS / 7 FAIL，经上述修正后 27 PASS / 0 FAIL；未放宽任何错误 schema/原子/不串段/旧兼容断言。
7. **既有套件回归确认**：`tests/document` 47/0、`tests/ext_f04` 26/0、`tests/demo01` 35/0、`tests/grid` 56/0 在改动后复跑通过；20 个 F04 守卫 runner 未改且其 `ext_f04_scope` 仍覆盖 README/session 变更（最终全量见 11-final-check.txt）。

## 4. 验证结果

- `tests/ext_f05`：**27 PASS / 0 FAIL** exit 0（`SUMMARY EXT-F05 pass=27 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 exit 0，02 去 `ranAt` 逐字段一致，03–10 场景 JSON A/B 逐字节一致且无绝对临时路径/无 `/Users/`/`/private/var/folders`/`/private/tmp` 命中；85 条记录错误全部 PACT 1.0.0 `ErrorResponse` Schema 合法（2 code、35 reason，invalid=[]、allCleanJson=true）；49 类畸形 review 快照全部 ValueError 拒绝且输入不变。
- 全部既有套件（最终检查逐项复跑）：`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a05` 23/0、`tests/ext_a06` 23/0、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c05` 24/0、`tests/ext_c06` 23/0、`tests/contracts` 97/0、`tests/links` 25/0、`tests/shell` 46/0、`tests/store` 27/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 43 tasks, 104 cases, current EXT-F05；BASELINE MATCH 122）。（具体完整输出以 `11-final-check.txt` 为准。）
- 边界：F05 `00-pre-state.json` protectedTree 1591 个受保护旧文件 0 差异（无任何守卫被改；`authorizedRegressionGuardOriginalHashes={}`）；2 个允许文档文件实际变更；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；其他 42 项任务未改；无 `__pycache__`/仓库残留；git index 空、未提交/推送；无残留测试启动 GUI/Word/WPS/Office/外部桌面/打印进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 16 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-f05-tests.json/.txt`、`03-f05-comments-ranges-authors.json`、`04-f05-replies-threads.json`、`05-f05-tracked-revisions.json`、`06-f05-accept-reject-undo.json`、`07-f05-snapshot-reopen-compat-errors.json`、`08-f05-unicode-boundary-static.json`、`09-f05-capabilities-external.json`、`10-boundary-guard.json`、`11-final-check.txt`、`ADR-23-document-review-revisions.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Word/WPS/LibreOffice 或任何 GUI/外部桌面软件/打印机驱动，不读写真实用户文档/配置；真实 Word/WPS 重开批注范围/作者/回复线程/修订显示/接受拒绝对拍、原生 DOCX 评论回复部件与 `w:ins`/`w:del`/作者元数据写盘、真实审阅窗格/批注气泡/GUI/输入法/目视验收均未验/未实现。
- 仅内部无头单段纯文本码点范围批注（无跨块/表格/富格式范围、无批注解决/删除生命周期、无嵌套线程树仅扁平顺序）；修订仅文本级 insert/delete/replace（无格式/移动修订，无删除线视觉标记，追踪删除保持可见至接受）；`split_paragraph`/`delete_block` 遇 pending 修订拒绝 `revision_conflict`，`insert_paragraph` 等结构级操作不追踪；批注锚点不可变偏移，编辑后可能 stale、删除块后 orphan；旧 DOCX 适配器未改，仅导出旧平面 `comments.xml`（范围批注/回复/修订不写入，无 `w:ins/w:del`）；能力差异/外部报告如实登记（supported 5/limited 1/unsupported 1/unverified_external 2，外部 `verified=false`）。
- 未来若再改其他既有文档文件或守卫 runner，须按先例在改前记录原散列/更新 prestate 与透明豁免段。

## 6. 交接与回退

- `tasks.json`：EXT-F05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F05-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current 保持 EXT-F05），不置 DONE；其余 42 项任务定义/依赖/状态未改（43 任务，DONE 38、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-F05 条目；`STATUS.md` 由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_f05` 27/0 与 A/B 一致、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0 及全部既有套件/m1/arch/check；抽查 02–11/ADR-23/README/WORKLOG，核对范围批注偏移/作者/多段不串/锚点 stale-or-orphan、旧批注/DOCX 兼容、回复 root/parent/顺序隔离、修订插入删除替换可见语义与偏移平移/重叠拒绝、接受拒绝/全部/接受再撤销/损坏修订原子、快照可选 review 键/旧形状/49 类严格校验/重开继续操作、F04 分节/字段共存、85 条错误 PACT Schema 与原子性、无守卫修改/prestate 1591/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/document/review.py`、`tests/ext_f05/`、`tools/ext_f05/`、`docs/workstation/evidence/EXT-F05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/42 项任务未改，守卫未改无需回退。
