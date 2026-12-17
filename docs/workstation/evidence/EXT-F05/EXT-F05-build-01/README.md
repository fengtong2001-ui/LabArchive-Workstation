# EXT-F05-build-01 证据入口（Word 批注回复、作者范围与修订接受拒绝 / F05 扩展）

工单：EXT-F05「Word 批注回复、作者范围与修订接受拒绝（F05 扩展）」（phase EXT，role 文档，depends MOD-F/EXT-F04/GAP-01；scope“editors/document、审阅模型（从 GAP-01 子卡 GAP-EXT-word-F05-macos-arm64 立卡）”；accept“F05 通过：添加批注，开启修订，接受再撤销；作者、范围、回复与修订不串段”；resume“在 editors/document 增量实现精确范围批注/作者/回复线程与修订追踪/接受拒绝/撤销重做（保持 tests/document 47/0、demo01 35/0、ext_f04 26/0 与旧批注/快照/DOCX 兼容）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-F05-build-01）。

路线：在既有 `editors/document/` 增量实现内部无头 F05 范围：新增 `editors/document/review.py`（纯标准库审阅模型：可选 `review` 状态、单段码点范围批注/作者/Unicode 校验、扁平回复线程与隔离、修订记录/偏移重叠校验、严格审阅快照校验、F05 能力 profile 与外部未验报告）；最小修改 `editors/document/session.py`（保留旧 `add_comment`/`doc.comments`/快照/DOCX/撤销语义，新增 range comment/reply/query/track changes/text edit/revision accept-reject-alt APIs 与可选 `review` 快照键）与 `editors/document/README.md`。既有 `layout.py`/`sections.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、既有测试断言/计数、20 个守卫 runner 均未改（预期 `authorizedRegressionGuardOriginalHashes` 为空）。新增 `tests/ext_f05`/`tools/ext_f05` 与 16 项证据。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/Word/WPS/LibreOffice/打印机/外部桌面软件/真实文档/配置访问；所有测试只在全新临时 `--workdir`/`--out-dir`。设计与规则见 [ADR-23-document-review-revisions.md](ADR-23-document-review-revisions.md)；施工/失败自测与修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f05/run_tests.py --workdir "$TMP/w-f05" --out-dir "$TMP/o-f05"     # 27/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"   # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"       # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f04/run_tests.py --workdir "$TMP/w-f04" --out-dir "$TMP/o-f04"    # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"     # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea4" --out-dir "$TMP/o-ea4"    # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a05/run_tests.py --workdir "$TMP/w-ea5" --out-dir "$TMP/o-ea5"    # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-ea6" --out-dir "$TMP/o-ea6"    # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-pri" --out-dir "$TMP/o-pri"      # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-ec4" --out-dir "$TMP/o-ec4"    # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py --workdir "$TMP/w-ec5" --out-dir "$TMP/o-ec5"    # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-ec6" --out-dir "$TMP/o-ec6"    # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-con"                          # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-lnk"                              # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-sh" --out-dir "$TMP/o-sh"        # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"        # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"       # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"      # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"        # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref" # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-pl" --out-dir "$TMP/o-pl"        # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"       # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-sta" --out-dir "$TMP/o-sta" # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"     # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"       # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"       # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"    # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"        # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fio" --out-dir "$TMP/o-fio"     # 31/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"              # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                    # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。F05 未下载/安装依赖、未联网、未启动任何 GUI/Word/WPS/LibreOffice/Office/打印机/外部桌面软件、未读写真实用户文档/配置；合成数据与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/document/review.py`（新增）；`editors/document/session.py`、`editors/document/README.md`（最小修改，2 个允许文件）；`layout.py`/`sections.py`/`envelope.py`/`imaging.py`/`__init__.py` 与 `adapters/doc_formats` 未改。
- 测试：`tests/ext_f05/run_tests.py`（仅标准库薄入口）+ `tests/ext_f05/README.md`；`tools/ext_f05/run_ext_f05_tests.py`（27 断言：B01–B05、C01–C04、R01–R03、T01–T04、A01–A03、S01–S03、U01–U03、K01–K02）+ `tools/ext_f05/README.md`。
- 守卫透明同步：**无需修改任何守卫 runner**。20 个既有 F04 守卫的 `ext_f04_scope` 仍允许 `editors/document/{README.md,session.py}` 实际变更且其余 prestate 旧文件 0 差异；`00-pre-state.json` `authorizedRegressionGuardOriginalHashes={}`。
- 交接：`tasks.json` EXT-F05 置 REVIEW（owner 我、evidence 16 项、reviewer/blocker 空、current 保持 EXT-F05；43 任务，DONE 38、REVIEW 1、TODO 4；其余 42 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 保留旧 add_comment/doc.comments/DOCX 兼容；精确单段范围批注/作者/Unicode；多批注顺序/同偏移不同段不串；编辑 stale/删除块 orphan；非法参数原子 | 旧 `add_comment` 结果恰 `{commentId,targetBlockId}`、`doc.comments` 4 键旧形状、区块 commentRefs 仅旧批注、无 review 键、旧快照精确 14 键、export 旧 comments 不变；`add_comment_range` 精确选中中文 `丙丁戊`，关键字 `add_comment(block_id=,start=,end=)` 选中 `bcd`；`commentOrder [c1,c2,c3]`；两段同偏移 `[0,3]` 批注各自选中 ABC/abc 不串，`list_comments(block_id)` 过滤正确；编辑另一段/同段后 `selectedText` 不变、`currentText` 重切、`stale` 按规则 true/false；删除锚定块旧批注按 F01 移除而范围批注保留 `orphaned=true/currentText=""` 不改挂，undo 恢复非 orphan；23 类非法范围/作者/缩写/空文本/长文本/重复/非段落/坏参数全部 PACT ErrorResponse 且快照/版本/undo 不变 | `03-f05-comments-ranges-authors.json`、C01–C04、B05 |
| 2. 批注回复线程：根/回复再回复展平、root/parent/顺序、旧批注线程、多线程隔离、查询、非法原子 | 旧批注 c1 与范围批注 c2/c3 均可回复；对 `rp2` 再回复生成 `rp3` 展平到 c2 根、`parentCommentId=rp2`、序列 1/2/3；`comment_thread("rp2")` 解析根 c2 与 thread 一致；多根线程各自回复列表隔离（rp1/rp4/rp5 属 c1，rp2 属 c2，rp3 属 c3），`list_comments(block_id)` 过滤根但保留完整回复与 replyCount；`get_comment`/`list_comments`/`comment_thread` 纯 JSON；14 类未知 comment/坏 reply_id/重复 ID 冲突/空超长文本/作者/缩写错误全部原子且快照不变 | `04-f05-replies-threads.json`、R01–R03 |
| 3. 修订追踪开关/作者/插入删除替换记录/可见语义/多作者多段隔离/关闭追踪/旧 insert_text/结构操作/非法原子 | 默认 trackChanges=false reviewUsed=false，禁用无操作 noChange 不建 review；开启作者审稿甲后：`insert_text_at` 立即显示并生成 rev1 insert [2,4] XY；`delete_text` 保留可见文本并生成 rev2 delete [5,7] cd；`replace_text` 生成 rev3 delete a+rev4 insert Z，可见 `ZaXYbcdef`、旧待决修订偏移精确平移；关闭追踪后 `insert_text_at` 不建修订但平移既有 4 条偏移（+1），最终 `QZaXYbcdef`；多作者（甲/乙/丙/丁）分属 p1/p2 修订独立，p1 `ZWaXbcdef` 3 条、p2 `Y123456` 2 条，相邻边界插入合法；旧光标 `insert_text` 在追踪开启时生成 rev1/rev2（`Hihel!lo`），关闭后旧 `insert_text` 不建修订且平移偏移，`insert_paragraph`/`split_paragraph` 不建修订；23 类重叠/越界/非段落/字段段落/空串/非字符串/非法追踪标志/作者/删除块/split 待决冲突全部 revision_overlap 等稳定错误且原子 | `05-f05-tracked-revisions.json`、T01–T04、T04/B05 |
| 4. 接受/拒绝单项与全部、“接受再撤销”/重做、重复/未知/损坏修订拒绝 | accept insert 保留文本标 accepted；reject insert 移除插入串；accept delete 移除范围文本；reject delete 保持/恢复原文；混合 5 修订场景 accept rev3 后文本 `("IaJc","1K23")`，undo 精确回到接受前快照（blocks/review/comments 相等），redo 再应用；accept_all 处理 4 pending（rev1/rev2/rev4/rev5）后文本 `("IaJc","K23")`、pending 0、全 accepted，undo 恢复 4 pending；reject_all 4 修订后 `("abc","123")`、全 rejected，undo 恢复 `("Iabc","1J23")` 全 pending，redo 再应用；重复 accept/reject → `revision_already_resolved`；未知/非法 ID → `revision_not_found`/`invalid_revision_id`；损坏 delete/accept_all → `revision_corrupt` 整操作原子（状态/pending 不变）；无 pending accept_all/reject_all noChange 且不创建 review | `06-f05-accept-reject-undo.json`、A01–A03、B05 |
| 5. 快照可选 review 键/旧形状/重开一致/继续操作/严格校验/旧 DOCX 兼容 | 旧无 F05 文档快照精确 14 键无 review/sections；首次范围批注后键=旧 14+review（固定 7 键、schema doc.review.v1）；富文档（旧批注 c1 + 范围 c2/c3、3 条回复、追踪开启、4 条修订含 accepted）重开 `to_snapshot`/`list_comments`/`comment_thread`/`get_track_changes`/`list_revisions`/段落/`page_plan.planDigest` 全一致；重开后继续 accept rev2 得 `Zadef`、新范围批注 c4、新回复 rp4、新修订 rev5 ID 不冲突，undo 可用；49 类畸形 review 快照（容器/字段/类型/重复 ID/旧批注冲突/范围/reply 根父/commentOrder/修订类型状态作者范围长度/缺失块/文本不匹配/同块 pending 重叠）全部 ValueError 拒绝且输入不变；export 无 review、仅旧批注 c1；未改 DOCX 适配器导出成功、comments.xml 仅 1 条旧批注、无范围/回复/修订标记 `w:ins/w:del` | `07-f05-snapshot-reopen-compat-errors.json`、S01–S03 |
| 6. Unicode/码点边界/长度上限/F04 分节与字段共存/错误语料 | 文本 `实验📊数据abc` 范围 [2,4] 精确选中 `📊数`（码点语义）；中文/日文/阿拉伯/希腊/emoji 作者/回复/修订文本保持；作者 80/缩写 16/批注 2000/回复 2000/修订 4000 接受，81/17/2001/2001/4001 稳定拒绝且原子；F04 两节 portrait/landscape+页眉页脚+restart 5 的 `page_plan` 在批注/回复前后 planDigest/pages/sections 完全不变，追踪插入后摘要变化且 pageCount 不变、accept 后摘要不变，字段 stale `P = [待刷新：绑定 r1，源 r2]`→refresh `P = 0.50000000000`，冻结字段保持，删除带 pending 修订块 revision_conflict 原子；错误语料 85 条全部 PACT ErrorResponse Schema 合法（2 code/35 reason，invalid=[]，allCleanJson=true），审计操作状态/版本/planDigest/undo 栈全不变 | `08-f05-unicode-boundary-static.json`、U01–U03、B05 |
| 7. 能力差异/外部未验/DOCX 忽略 F05 | `f05_capability_report()` profile `word-review-comments-track-changes-f05-headless`、task EXT-F05/catalogId F05/gapCardId F05、9 项（supported 5=范围批注/回复/追踪修订/接受撤销/快照兼容；limited 1=单段纯文本/无解决生命周期/无删除线/结构级不追踪/DOCX 忽略；unsupported 1=原生 Word/WPS 审阅部件/GUI；unverified_external 2=真实 Word/WPS 重开对拍、审阅窗格/视觉验收），深拷贝可隔离；外部报告 `verified=false`、8 features 全 false、未下载/安装/启动声明齐全；F04+F05 富文档 export 无 review/sections、comments 仅旧 c1、DOCX 单 `comments.xml` 旧批注且无 `w:ins/w:del`、single header1 旧页眉 | `09-f05-capabilities-external.json`、K01–K02 |
| 8. 守卫/边界/全量回归 | prestate 1591 个其余受保护旧文件 0 差异；2 个允许文档文件实际变更；无授权/修改守卫（auth guard 空）；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全部既有套件/m1/arch/check 结果见 `11-final-check.txt` | `00-pre-state.json`、`10-boundary-guard.json`、`11-final-check.txt` |

## 证据文件（16 个）

`00-pre-state.json`（改代码前捕获：protectedTree 1591 个受保护旧文件（排除任务文档、新证据、2 允许文档文件；未排除任何守卫，授权守卫预期为空）、allowedScopeOriginalHashes 2 文件原散列、authorizedRegressionGuardOriginalHashes 空、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、F05 子卡、43 任务/DONE 38/TODO 5/current=EXT-F05、新路径 existenceBefore false）；`01-env-and-files.txt`；`02-ext-f05-tests.json` + `.txt`；`03-f05-comments-ranges-authors.json`；`04-f05-replies-threads.json`；`05-f05-tracked-revisions.json`；`06-f05-accept-reject-undo.json`；`07-f05-snapshot-reopen-compat-errors.json`；`08-f05-unicode-boundary-static.json`；`09-f05-capabilities-external.json`；`10-boundary-guard.json`；`11-final-check.txt`（A/B、全部套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-23-document-review-revisions.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Word/WPS/LibreOffice 桌面审阅窗格重开批注范围/作者/回复线程/修订显示与接受拒绝对拍、原生 DOCX 评论回复部件/`w:ins`/`w:del`/作者元数据写盘、真实 GUI 审阅窗格/批注气泡/输入法/目视验收；未下载/安装/启动任何桌面软件/GUI/打印机驱动，未读写真实用户文档/配置；能力报告标 `limited_degradation`/`unsupported`/`unverified_external`，外部报告 `verified=false` 全 false。
- 限制：仅内部无头单段纯文本码点范围批注（无跨块/表格/富格式）；批注锚点不可变偏移（编辑后可能 stale、删除块后 orphan）；无批注解决/删除生命周期；回复线程扁平化无嵌套树层级；修订仅文本级 insert/delete/replace，无格式/移动修订；追踪删除保持可见文本至接受（无删除线视觉标记）；段落插入/拆分/整块删除不追踪且含 pending 修订的块拒绝 split/delete；DOCX 适配器未改，仅导出旧平面 comments.xml（范围批注/回复/修订不写入，无 w:ins/w:del）。
- 交接/独立复核：`tasks.json` EXT-F05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F05-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current=EXT-F05；43 任务，DONE 38、REVIEW 1、TODO 4）。复核请按上方命令全新临时目录串行复跑 `tests/ext_f05`（27/0、A/B 与证据一致）、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0 及全部既有套件/m1/arch/check 三模式；抽查 02–11、ADR-23、README/WORKLOG，重点核对范围偏移/作者/多段不串、旧批注/DOCX 兼容、回复 root/parent/顺序隔离、追踪插入删除替换可见语义/偏移平移/重叠拒绝、接受拒绝/全部/接受再撤销/损坏修订原子、快照 review 可选键/严格校验/重开继续、F04/字段共存、错误语料与能力报告；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/document/review.py`、`tests/ext_f05/`、`tools/ext_f05/`、`docs/workstation/evidence/EXT-F05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/42 项任务未改，守卫未改无需回退。
