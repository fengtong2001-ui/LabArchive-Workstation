# EXT-F06-build-01 施工记录（WORKLOG）

工单：EXT-F06「Word 引文、图注、目录与交叉引用（F06 扩展）」（phase EXT，role 文档，depends MOD-F/MOD-J/EXT-F04/EXT-F05/GAP-01；scope「editors/document、引用与目录模型（从 GAP-01 子卡 GAP-EXT-word-F06-macos-arm64 立卡）」；accept「F06 通过：插引文、图注、目录及交叉引用；移动段落后编号和参考文献可同步更新」；resume「在 editors/document 增量实现引文/参考文献、图注表注、自动目录与交叉引用及段落移动后同步更新（保持 tests/document 47/0、demo01 35/0、ext_f04 26/0、ext_f05 27/0 与旧快照/DOCX 兼容）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-F06 卡（开工时 TODO，owner/evidence 空，current=EXT-F06；44 任务/DONE 39/TODO 5）、GAP-01 子卡 `GAP-EXT-word-F06-macos-arm64`（P1，weight 3，catalogId F06，profile Word，capability 引用与目录，operation「插引文、图注、目录及交叉引用」，passCondition「移动段落后编号和参考文献可同步更新」）、`catalog.tsv` F06 行、`PLAN.md` F06 行、`contracts/` 1.0.0、`editors/document/{README,session,sections,review,layout,envelope,imaging,__init__}.py`（F04 节感知分页/节码页眉页脚、F05 审阅锚点/修订/快照、现有题注/书签/字段/DOCX）、`tests/document` 47/0（Q06 图注/表注/书签/DOCX 断言）、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`demo/s2` 引文段落用法、`editors/references/README.md`、`adapters/doc_formats` 只读了解无 Word 引文/TOC 域支持、GAP 卡片 JSON。
2. 边界决定：新增 `editors/document/outline.py`；最小修改既有允许文件 `editors/document/{session.py,README.md}`（2 个）；不改 `layout.py`/`sections.py`/`review.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器、`workers/`、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据、任何守卫 runner、旧测试断言；无第三方库/下载/安装/联网/GUI/Word/WPS/LibreOffice/打印机/外部桌面软件/真实文档访问；不提交/推送。
3. 修改任何代码/测试前捕获 `00-pre-state.json`（先建证据目录）：
   - `protectedTreeFileCount=1612`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-F06`、2 个允许修改的既有文档文件 `editors/document/{README.md,session.py}`；不排除任何守卫 runner；包含全部 25 个 tools 守卫 runner、旧 tests/tools、adapters/doc_formats、旧证据、catalog、fixtures）。
   - `allowedScopeOriginalHashes` 2 文件原散列；`authorizedRegressionGuardOriginalHashes={}`；`contractsFrozenCheck={compared:56,diff:[]}`；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` F06；`tasksState` EXT-F06 TODO/current=EXT-F06/44/DONE 39/TODO 5；新路径 `editors/document/outline.py`/`tools/ext_f06`/`tests/ext_f06` existenceBefore=false。
   - 01 capture 后未改 `00-pre-state.json`；旧 prestate/旧证据未改。
4. 置 EXT-F06 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F06-build-01，2026-12-17）），current 保持 EXT-F06；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 44 tasks, 104 cases, current EXT-F06；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/document/outline.py`（新增，仅标准库 `copy`/`re`）**：
   - 常量/错误：`REFS_SCHEMA=doc.refs.v1`、长度上限（key 64/author 80/title 300/journal 200/TOC title 200，items 500/citations 1000/keys 32）、固定记录键集合；`OutlineError(reason/message/details/code)` 与 `_safe_detail` JSON 安全详情。
   - 条目/引文/交叉引用校验与格式化：`normalize_item_key`/`normalize_citation_item`/`normalize_citation_items`（`key`/`id`、`authors`、`year`、`title`、`journal`/`container` 别名，冲突/类型/边界/重复拒绝）、`normalize_citation_keys`/`normalize_citation_style`（numeric/author-year）、`normalize_crossref_kind`（number/text/page/full）、`normalize_toc_levels`（默认 [1,2,3]，子集非空 int 1..3）、`normalize_title`（允许空，上限）；`surname`/`citation_author_label`/`format_citation`/`author_sort_key`/`format_bibliography_entry`/`render_bibliography_text`/`render_toc_text`/`heading_number_label`；`resolve_target_block`（按块 ID 或书签解析图/表/Heading1-3 段落）。
   - 快照校验：`validate_refs_snapshot(refs, blocks)` 检查 6 键容器/schema、items 规范化唯一、citations 字段/唯一 ID/keys 条目存在/style/锚点块存在且非字段/偏移与 displayText 切片一致、crossRefs 字段/唯一 ID/target 非空/broken 布尔且 target 缺失/无效类型↔broken 一致/锚点切片一致、同段全部 citation+crossRef 区间不重叠、TOC 字段/唯一 ID/levels/title/entries 层级与 heading 一致/page 非负/显示文本=块文本=`render_toc_text`、文献表字段/唯一 ID/style/entries key 与 number 规则(numeric 正整数/author-year null)/显示文本=块文本=`render_bibliography_text`；非法抛 `ValueError`。
   - 能力：`F06_PROFILE`/`f06_profile_info`、`F06_CAPABILITIES`（9 项：supported 5/limited_degradation 1/unsupported 1/unverified_external 2）、`f06_capability_report`、`F06_UNVERIFIED_EXTERNAL`/`f06_unverified_external_report`（`verified=false`，8 features 全 false、未下载/安装/启动声明）。
2. **`editors/document/session.py`**：
   - 导入 outline 符号；实例新增 `self.f06=None`；`_state`/`_restore` 纳入 `f06`；`_perform_change` 优先捕获 `OutlineError` 返回 PACT `ErrorResponse` 并整态回滚，且在每次成功 mutate 后自动调用 `_sync_f06_state()`（无 f06 时立即返回，旧路径零改变）；`to_snapshot` 仅 `f06 is not None` 追加 `documentRefs`；`from_snapshot` 含 `documentRefs` 走 `validate_refs_snapshot`；`_seed_counters_from_blocks` 扫描 `cit/xref/toc/bib` ID；`publish_source`/`refresh_dynamic` 在 F06 存在时触发同步。
   - F06 同步核心 `_sync_f06_state()`：清理已删除锚点块/管理块记录；最多 5 轮迭代：`_renumber_captions` + `_refresh_texts` → 需要时计算 F04 节感知页码映射 `_f06_page_map`（由 `page_plan().blockSpans.startPage` 映射到 `pages[].pageNumber` 显示页码）→ 按块顺序/段内 `start` 确定引文 key 首现编号，格式化 numeric/author-year → 维护 Heading1/2/3 计数器与标题标签 → 重算 crossRefs 显示/`broken`（目标删除或非目标类型→`[失效交叉引用: targetRef]`）→ 重算参考文献 entries/display（仅被引条目；numeric 首现顺序/author-year 排序）→ 重算 TOC entries/display（排除 TOC/文献表管理块）→ 按每段锚点升序重建文本并更新锚点 start/end/displayText（旧文本与目标文本差异重写段落 text run，同时对同段 F05 pending 修订检查重叠并平移偏移 `_adjust_f05_revisions_for_f06_edit`）→ 更新 TOC/文献表段落文本；文本变化则下一轮重算页码，稳定退出后 `_refresh_texts`。
   - 文本锚点保护与共存：`_adjust_f06_anchors_for_edit` 挂接 `_apply_text_edit` 与旧 `insert_text` 路径（编辑在锚点前平移偏移、之后不变、严格落入锚点或重叠拒绝 `reference_anchor_conflict`；管理块禁止插入 `reference_managed_block`，字段段落拒绝 `field_paragraph_not_editable`）；`split_paragraph` 遇 F06 锚点拒绝 `reference_anchor_conflict`；删除块由同步清理/标记。
   - API：`move_block`（after/before/index 互斥、自移动/节符移动/开头节符/越界与类型校验，保持块 ID/字段/批注/修订/书签稳定，同步题注/编号/F06）；`set_citation_items`/`list_citation_items`；`insert_citation`/`delete_citation`/`set_citation_style`/`list_citations`/`get_citation`；`insert_bibliography`/`list_bibliographies`/`get_bibliography`/`delete_bibliography`；`insert_cross_reference`/`delete_cross_reference`/`list_cross_references`/`get_cross_reference`；`insert_toc`/`list_tocs`/`get_toc`/`delete_toc`；`update_fields`/`update_citations`/`update_toc`；所有写操作经 `_perform_change` 入 undo/redo，所有错误稳定 `OutlineError`→PACT ErrorResponse 原子回滚。
3. **`editors/document/README.md`**：模块表新增 `outline.py` 行、扩展 `session.py` 行；新增 EXT-F06 章节（块移动/同步、引文条目/numeric/author-year/参考文献、交叉引用/页码/broken、自动 TOC/迭代页码、锚点编辑/审阅/分节/字段共存、可选 documentRefs/严格校验/DOCX 扁平导出、能力 5/1/1/2 与外部 verified=false、限制）；更新边界描述。
4. **测试/证据**：`tests/ext_f06/run_tests.py` 薄入口 + `tests/ext_f06/README.md`；`tools/ext_f06/run_ext_f06_tests.py` 27 断言（B01–B05、M01–M03、C01–C04、X01–X04、T01–T03、S01–S04、U01–U02、A01–A02）+ `tools/ext_f06/README.md`；输出 02 与场景 03–10；ADR-24/README/WORKLOG/最终证据（16 文件）。

## 3. 自测失败与修正（保留记录）

1. **迭代前设计补强（防御性修正）**：
   - `_f06_page_map` 初稿直接返回 `blockSpans.startPage`（全局页序号）；F04 节可 `restart`/`continue` 显示页码，为使目录/交叉引用 `page` 与节感知显示页码一致，改为将 `startPage` 映射到 `pages[].pageNumber` 后再供 TOC 与 crossref 使用（T03/X03 实测 restart 5→9 后 TOC/crossref 页同步从 5 变 9）。
   - `validate_refs_snapshot` 初稿禁止 `broken=true` 时目标块仍存在；但标题样式从 Heading1 改为 Normal 后目标块仍存在却类型无效，同步会标记 broken。改为 broken 时允许目标缺失或存在但已非合法目标类型，仍禁止合法目标 broken；并补充 TOC/文献表 `displayText` 必须等于渲染结果（`render_toc_text`/`render_bibliography_text`）检查；S03 64 类畸形快照全部拒绝。
   - 插入内联引文/交叉引用初稿未阻止写入 TOC/文献表管理块；补充 `reference_managed_block` 拒绝；字段段落继续 `field_paragraph_not_editable`。
2. **首次自测 19 PASS / 8 FAIL（5 项测试期望错误、2 项 README 未补、1 项 undo 基线长度错误）**：
   - B03/B04 首轮失败因 `editors/document/README.md` 尚未写 F06（allowedScopeChanged 仅 session.py、readmeOk=false）；补全 README 后 allowedScope 2 文件实际变更、静态扫描/薄入口/README 全通过。
   - X02 期望图/表显式/自动书签反转：`make_xref_doc` 中 img2/t2 是显式书签（`my_fig`/`custom_tbl`），img1/t1 是自动书签；移动 img2 到前应为 img2 number1 保留 `my_fig`，img1 变 number2 自动 `fig_2`；t2 保留 `custom_tbl` number1，t1 自动 `tbl_2` number2。修正断言（未改实现/显示规则）。
   - X03 style 变更测试初稿以块 ID `h1` 而非书签 `ch1` 插入引用，broken 文案按 targetRef 应为 `[失效交叉引用: p1]`；改为显式用书签 `"ch1"` 插入，验证 `[失效交叉引用: ch1]` 与恢复 `第 1 章`。
   - X04 删除引用后期望文本顺序写反：原段落 `abc`，xref1 插入 offset 0 为 `第 1 章abc`，xref2 插入 xref1 末尾得 `第 1 章第 1 章 标题abc`，删 xref1 后应为 `第 1 章 标题abc`（前插 `前` 后 `前第 1 章 标题abc`）；修正测试期望，实际 anchor start/end 同步仍严格验证。
   - S04 `baseRestored=false` 因测试把创建段落/标题/表格已入栈的 4 条历史误当 0；改为记录 `initial_undo_len` 并断言 undo 后栈长度回到初始值、f06 None 且快照回到 base；不改实现。
   - U01 期望 author-year 文献表仅 3 条且 `zhang2024` 排第一错误：实际 4 条被引条目（zhang2024、li2023、zhao2022、zhang2020），author-year 排序同姓按年份升序先 zhang2020 再 zhang2024；改为核对 4 条、按 key/文本匹配并保留 number=None 断言。
   - U02 期望 F05 在引文前插入 `修` 后引文锚点 [4,7] 错误，实际偏移应为 [3,6]（`正文[1]` 插入首字符后 `[1]` 从 2..5 移到 3..6）；修正期望并保持文本/修订/TOC/crossref/字段重开一致验证。
3. **第二次自测 26 PASS / 1 FAIL**：S04 最终文本断言 `startswith("第 2 章")` 与实际 `"[1]第 2 章正文"` 不符（引文 `[1]` 在段首），改为精确相等 `"[1]第 2 章正文"` 后 27/0；未放宽任何同步/撤销/原子断言。
4. **既有套件回归确认**：F06 改动后 `tests/document` 47/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`tests/demo01` 35/0、`tests/grid` 56/0 逐一复跑通过；25 个守卫 runner 全部未改且在 prestate 受保护散列内 0 差异。

## 4. 验证结果

- `tests/ext_f06`：**27 PASS / 0 FAIL** exit 0（`SUMMARY EXT-F06 pass=27 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 exit 0，02 去 `ranAt` 逐字段一致，03–10 场景 JSON A/B 逐字节一致且无绝对临时路径/无 `/Users/`/`/private/var/folders`/`/private/tmp` 命中；112 条记录错误全部 PACT 1.0.0 `ErrorResponse` Schema 合法（2 code、40 reason，invalid=[]、allCleanJson=true）；64 类畸形 `documentRefs` 快照全部 ValueError 拒绝且输入不变。
- 全部既有套件（最终检查逐项复跑）：`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a05` 23/0、`tests/ext_a06` 23/0、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c05` 24/0、`tests/ext_c06` 23/0、`tests/contracts` 97/0、`tests/links` 25/0、`tests/shell` 46/0、`tests/store` 27/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 44 tasks, 104 cases, current EXT-F06；BASELINE MATCH 122）。（具体完整输出以 `11-final-check.txt` 为准。）
- 边界：F06 `00-pre-state.json` protectedTree 1612 个受保护旧文件 0 差异（25 个 tools 守卫 runner 未改；`authorizedRegressionGuardOriginalHashes={}`）；2 个允许文档文件实际变更；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；其他 43 项任务未改；无 `__pycache__`/仓库残留；git index 空、未提交/推送；无残留测试启动 GUI/Word/WPS/Office/外部桌面/打印进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 16 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-f06-tests.json/.txt`、`03-f06-block-move-numbering.json`、`04-f06-citations-bibliography.json`、`05-f06-cross-references.json`、`06-f06-toc-page-numbers.json`、`07-f06-snapshot-undo-errors.json`、`08-f06-unicode-boundary-static.json`、`09-f06-capabilities-external.json`、`10-boundary-guard.json`、`11-final-check.txt`、`ADR-24-document-citations-toc.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Word/WPS/LibreOffice 或任何 GUI/外部桌面软件/打印机驱动，不读写真实用户文档/配置；真实 Word/WPS 重开/更新引文域、目录域、交叉引用 REF/PAGEREF/SEQ 域、参考文献样式与版式对拍、原生 DOCX 域写盘、参考文献库集成、真实 GUI/目录/引文/交叉引用版面与目视验收均未验/未实现。
- 仅内部无头纯文本确定性格式：无 CSL/脚注/尾注/图表目录/富格式/超链接；TOC/文献表块为自动生成普通段落，手工编辑会被同步覆盖；内联锚点仅单段码点，字段段落/管理块不可插入，同段锚点不重叠且跨锚点编辑或 `split_paragraph` 拒绝；`move_block` 不可移动节符且移动后首块不得为节符；交叉引用目标限图/表/Heading1-3 段落，自引用拒绝/循环交叉引用不解析；TOC 页码迭代最多 5 轮；DOCX 适配器未改，仅导出扁平渲染文本，无 Word 域/自动更新/`documentRefs`；能力报告 `supported 5/limited_degradation 1/unsupported 1/unverified_external 2`、外部 `verified=false`。
- 未来若再改其他既有文档文件或守卫 runner，须按先例在改前记录原散列/更新 prestate 与透明豁免段。

## 6. 交接与回退

- `tasks.json`：EXT-F06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F06-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current 保持 EXT-F06），不置 DONE；其余 43 项任务定义/依赖/状态未改（44 任务，DONE 39、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-F06 条目；`STATUS.md` 由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_f06` 27/0 与 A/B 一致、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0 及全部既有套件/m1/arch/check；抽查 02–11/ADR-24/README/WORKLOG，核对块移动/节符拒绝/跨节归属/题注书签同步、引文 numeric/author-year/参考文献排序/被引集合/删除重编号、交叉引用移动/删除/节页码/失效与恢复、多级 TOC/空标题/空文档/多 TOC/迭代页码、64 类快照校验/112 条错误 PACT Schema 与原子性、F04/F05/字段共存、能力 5/1/1/2、external verified=false、旧形状/DOCX 扁平导出、无守卫修改/prestate 1612/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/document/outline.py`、`tests/ext_f06/`、`tools/ext_f06/`、`docs/workstation/evidence/EXT-F06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/43 项任务未改，守卫未改无需回退。
