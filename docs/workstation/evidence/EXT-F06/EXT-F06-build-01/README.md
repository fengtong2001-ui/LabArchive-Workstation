# EXT-F06-build-01 证据入口（Word 引文、图注、目录与交叉引用 / F06 扩展）

工单：EXT-F06「Word 引文、图注、目录与交叉引用（F06 扩展）」（phase EXT，role 文档，depends MOD-F/MOD-J/EXT-F04/EXT-F05/GAP-01；scope“editors/document、引用与目录模型（从 GAP-01 子卡 GAP-EXT-word-F06-macos-arm64 立卡）”；accept“F06 通过：插引文、图注、目录及交叉引用；移动段落后编号和参考文献可同步更新”；resume“在 editors/document 增量实现引文/参考文献、图注表注、自动目录与交叉引用及段落移动后同步更新（保持 tests/document 47/0、demo01 35/0、ext_f04 26/0、ext_f05 27/0 与旧快照/DOCX 兼容）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-F06-build-01）。

路线：在既有 `editors/document/` 增量实现内部无头 F06 范围：新增 `editors/document/outline.py`（纯标准库引用/目录模型：引文条目规范与校验、numeric/author-year 引文格式化、参考文献条目排序/格式化、交叉引用目标解析/类型校验、TOC 条目/显示文本与标题编号、严格 `documentRefs` 快照校验、F06 能力 profile 与外部未验报告）；最小修改 `editors/document/session.py`（`move_block`、引文/参考文献/交叉引用/TOC APIs、`_sync_f06_state` 自动同步、文本锚点调整与 F05/F04/字段共存、可选 `documentRefs` 快照/重开/撤销/重做、旧路径保持）与 `editors/document/README.md`。既有 `layout.py`/`sections.py`/`review.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、旧测试断言、25 个守卫 runner 均未改（预期 `authorizedRegressionGuardOriginalHashes` 为空）。新增 `tests/ext_f06`/`tools/ext_f06` 与 16 项证据。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/Word/WPS/LibreOffice/打印机/外部桌面软件/真实文档/配置访问；所有测试只在全新临时 `--workdir`/`--out-dir`。设计与规则见 [ADR-24-document-citations-toc.md](ADR-24-document-citations-toc.md)；施工/失败自测与修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f06/run_tests.py --workdir "$TMP/w-f06" --out-dir "$TMP/o-f06"     # 27/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"   # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"       # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f04/run_tests.py --workdir "$TMP/w-f04" --out-dir "$TMP/o-f04"    # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f05/run_tests.py --workdir "$TMP/w-f05" --out-dir "$TMP/o-f05"    # 27/0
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

前置：`构建/imagej/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。F06 未下载/安装依赖、未联网、未启动任何 GUI/Word/WPS/LibreOffice/Office/打印机/外部桌面软件、未读写真实用户文档/配置；合成数据与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/document/outline.py`（新增）；`editors/document/session.py`、`editors/document/README.md`（最小修改，2 个允许文件）；`layout.py`/`sections.py`/`review.py`/`envelope.py`/`imaging.py`/`__init__.py` 与 `adapters/doc_formats` 未改。
- 测试：`tests/ext_f06/run_tests.py`（仅标准库薄入口）+ `tests/ext_f06/README.md`；`tools/ext_f06/run_ext_f06_tests.py`（27 断言：B01–B05、M01–M03、C01–C04、X01–X04、T01–T03、S01–S04、U01–U02、A01–A02）+ `tools/ext_f06/README.md`。
- 守卫透明同步：**无需修改任何守卫 runner**。20 个既有 F04 守卫的 `ext_f04_scope` 仍允许 `editors/document/{README.md,session.py}` 实际变更且其余 prestate 旧文件 0 差异；25 个 tools 守卫 runner 全部在 prestate 保护散列内未改；`authorizedRegressionGuardOriginalHashes={}`。
- 交接：`tasks.json` EXT-F06 置 REVIEW（owner 我、evidence 16 项、reviewer/blocker 空、current 保持 EXT-F06；44 任务，DONE 39、REVIEW 1、TODO 4；其余 43 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 块移动 API、顺序/边界/自移动/节符拒绝、跨节归属、移动图/表/标题后编号/书签/引用同步、保留块 ID/字段/批注/修订/书签 | `move_block` after/before/index 序列 `[p1,p3,p2]`/`[p3,p1,p2]`/`[p1,p2,p3]`、同位置 `noChange=true`；未知块/未知目标、after/before 自移动、多目标/无目标、负/越界/float/bool index 全部稳定 ErrorResponse 且快照/版本/undo 不变；移动 `section_break` → `section_break_move_unsupported`；导致开头节符 → `section_break_at_start` 原子；移动图片/表格后 ID 不变、自动书签 `fig_1`/`tbl_1` 随顺序更新、显式 `my_fig`/`my_tbl` 保留、图/表编号 1/2 与题注更新；字段 `paragraphId`、旧批注 `targetBlockId`、段落书签保持；跨节移动块后 F04 sections blockIds 由 `[[a],[b]]`→`[[a,b],[]]`、页面方向与页码计划重算，undo/redo 恢复 | `03-f06-block-move-numbering.json`、M01–M03 |
| 2. 引文条目注册/修改/别名/Unicode/非法原子；numeric 首次出现编号与重复共享；文内多偏移/删除重编号；author-year 规则、同作者多年份、参考文献 numeric/author-year 排序/仅被引条目/修改条目同步；多个文献表/锚点编辑冲突 | 5 条条目注册（`key`/`id`、`journal`/`container` 别名、中文）；修改/删除未引用/新增条目；23 类非法条目（非列表、未知字段、重复/空/空白/超长 key、authors/year/title/journal 类型/边界/冲突）全部原子拒绝；numeric `[1]`/`[1,2]`/`[2,3]` 重复 `[1]`，删除第二条后文本恢复 `ghijkl`、编号压缩 `[1]`/`[2,3]`/`[1]`、参考文献重排 a,c,b；移除被引 key → `citation_key_in_use` 原子；author-year `(Smith, 2024)`、`(Wang & Li, 2023; Smith, 2024)`、`(Zhao et al., 2022; Smith, 2020)`、`(Smith, 2024; Smith, 2020)`；numeric 文献 `[1]`..`[4]` 按首次出现 a,b,c,d；author-year 文献按作者姓/年排序 d(2020),a(2024),b(2023),c(2022) 且 number=null、无编号前缀；修改条目年份/标题后引文/两份文献表同步；多个不同风格文献表并存；27 类引文/文献表错误（未知 key、keys 类型/空/非串/重复、style、偏移、未知/非段落/字段块、锚点内插入、重复/空 ID、标题/ID 校验、管理块、未知查询）原子；在锚点前插入 `X` 平移锚点 `[0,3]→[1,4]`，内部插入与 `split_paragraph` 拒绝 `reference_anchor_conflict` | `04-f06-citations-bibliography.json`、C01–C04、B05 |
| 3. 图/表/标题交叉引用 number/text/full/page、按 blockId/书签目标解析、移动图/表/标题后标签/书签/引用同步、F04 节页码、目标删除/样式变化 broken 与恢复、非法操作/删除引用/编辑偏移 | 9 种交叉引用显示 `表 1`、`表 2 自定义表`、`数据表`、`第 1 章`、`第 1 章 第一章 标题`、`第 1.1 节`、`图 1`、`图 2 显式图`、page=`第 1 页`显示页码；锚点切片与 displayText 全一致且不重叠；移动图2 到图1 前：显式 `my_fig` 图2→图1、自动图1→图2 `fig_2`，xref1/2 同步；换表后 `表 2`/`表 1 自定义表`/`数据表` 同步；换标题后 `第 2 章`/`第 2 章 第一章 标题`/`第 1.1 节` 同步；F04 两节文档 second section restart 5 时 h2 page 显示 `5`，改 restart 9 后 crossref page/TOC 页变 `9`；删除目标 heading 后两条引用 `broken=true`/`[失效交叉引用: ch2]` 且另引用保持，undo 恢复并 redo 再失效；Heading1→Normal 后目标引用 broken `[失效交叉引用: ch1]`，改回 Heading1 恢复 `第 1 章`；20 类非法目标/类型/偏移/字段段落/自引用/重复 ID/冲突/编辑锚点/删除测试原子；delete_cross_reference 移除显示并平移其他锚点，文本前插 `前` 后锚点偏移 +1 | `05-f06-cross-references.json`、X01–X04、B05 |
| 4. 自动 TOC：多级 Heading1/2/3、levels 过滤、空标题、空文档、多个 TOC、ID/排序、移动/编辑/样式/删除/新增标题与页码同步、F04 分节/横向/restart 页码同步且不递归 | 5 标题含空 Heading1 TOC entries 按文档顺序 levels 1/2/3、空标题条目、bookmark 保留、page 与 `page_plan` 显示页码一致、`displayText` 行格式 `目录`+缩进+` .... page`、块文本等于 display；第二 TOC levels=[1]、空 title 仅 level1；空文档 TOC entries=[]/display `空目录` 与空串；窄页文档 TOC 插入在前（自身占页影响页码）entries 页与 `page_plan` 一致；移动 h3 到首、改 h1 文本（`标题甲改`）、h2 改 Heading3、h3 改 Normal 移除/恢复、删除 h1 移除/undo 恢复、新增 Heading1 加入；`update_fields` 返回摘要；F04 两节（landscape + restart 5）且标题 h2 含引文 `[1,2]`：TOC 2 条含渲染文本、页 h1/h2 与节感知显示页码一致（h2=5），restart 9 后 TOC 页与 crossref 页均变 9，TOC/文献表块不出现在自身 entries，重开快照相等 | `06-f06-toc-page-numbers.json`、T01–T03 |
| 5. 快照可选 `documentRefs` 键/旧形状/重开一致/继续操作/严格校验/导出/撤销重做 | 旧文档快照精确 14 键无 `documentRefs`；含 F04+F05 文档键=14+sections+review 无 `documentRefs`；首次 F06 后追加 `documentRefs` schema `doc.refs.v1` 固定 6 键；export 始终无 `documentRefs`；首次 F06 undo 移除 documentRefs、redo 恢复；富文档（F04 两节 landscape/restart 5 + F05 旧批注/范围批注/回复 + 引文 numeric/author-year + 图片/表格 + 3 交叉引用 + numeric/author-year 文献表 + TOC）重开 `to_snapshot`、`page_plan` pages/sections/planDigest、list_citations/cross_refs/tocs/bibs、comments/thread、段落文本全一致；重开后继续新引文 `cit3`、新交叉引用 `xref4`、新文献表 `bn2`、新 TOC `toc2`、删除 c2、移动 h2 后 TOC 页/条目/快照校验一致；64 类畸形 `documentRefs` 快照（容器/字段/条目/引文/交叉引用/TOC/文献表/锚点/显示文本/缺失块/字段段落/重复 ID 等）全部 ValueError 拒绝且输入不变；8 步操作（条目→引文→交叉引用→TOC→文献表→移动标题→移动表）逐步 undo 精确回退至无 documentRefs 原始状态并 redo 精确恢复，非法操作原子 | `07-f06-snapshot-undo-errors.json`、S01–S04 |
| 6. Unicode/emoji/中文、长度边界、编辑锚点/字段/F04/F05 共存、错误语料 PACT Schema | emoji 码点偏移选中/插入正确（`📊` 1 码点后 `[1]` 起点1），中文/日文作者引文 `(李四 & 王五, 2023; 赵六 et al., 2022)`、`(张三, 2024; 张三, 2020)`、中文标题 TOC、中文文献表、交叉引用 `第 1 章 第一章 🧪 中文标题`；边界：key 64、author 80、title 300、journal 200、TOC title 200 接受；81/301/201/201 拒绝且原子；F05 track insert 在 F06 引文前 `修正文[1]` 后引文锚点 `[3,6]` 平移，pending 修订与 TOC/交叉引用/F04 分节/横向/restart/字段 stale `P = [待刷新：绑定 r1，源 r2]`→refresh `P = 0.50000000000` 共存，重开后快照/planDigest 一致；错误语料 112 条全部 PACT ErrorResponse Schema 合法（2 code/40 reason，invalid=[]，allCleanJson=true），10 类额外错误审计均状态/版本/planDigest/undo 栈不变 | `08-f06-unicode-boundary-static.json`、U01–U02、B05 |
| 7. 能力差异/外部未验/旧 DOCX 扁平导出 | `f06_capability_report()` profile `word-citations-toc-crossrefs-f06-headless`、task EXT-F06/catalogId F06/gapCardId F06、9 项（supported 5=块移动/引文文献/交叉引用/TOC/快照撤销；limited 1=纯文本格式/管理块覆盖/字段段落限制/节符不可移/无循环解析/DOCX 忽略；unsupported 1=原生 Word/WPS 域与 GUI；unverified_external 2=真实重开更新域对拍、GUI/视觉验收），copy 变更隔离；外部报告 `verified=false`、8 features 全 false、未下载/安装/启动声明齐全；F04+F05+F06 富文档 export 无 documentRefs/review/sections、DOCX 导出 ZIP 含 document/styles/header1/comments，document.xml 含渲染后引文 `[1]`/目录标题/文献条目纯文本，无 `w:instrText`/`w:fldSimple`/`w:sdt` 域标记与 `w:ins`/`w:del` 修订标记，header1 旧式页眉，comments.xml 旧批注 | `09-f06-capabilities-external.json`、A01–A02 |
| 8. 守卫/边界/全量回归 | prestate 1612 个受保护旧文件 0 差异（含 25 个 tools 守卫 runner 未改）；允许 2 文档文件实际变更；auth guard 空；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全部既有套件/m1/arch/check 结果见 `11-final-check.txt` | `00-pre-state.json`、`10-boundary-guard.json`、`11-final-check.txt` |

## 证据文件（16 个）

`00-pre-state.json`（改代码前捕获：protectedTree 1612 个受保护旧文件（排除任务文档、新证据、2 允许文档文件；不排除任何守卫）、allowedScopeOriginalHashes 2 文件原散列、authorizedRegressionGuardOriginalHashes 空、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、F06 子卡、44 任务/DONE 39/TODO 5/current=EXT-F06、新路径 existenceBefore false）；`01-env-and-files.txt`；`02-ext-f06-tests.json` + `.txt`；`03-f06-block-move-numbering.json`；`04-f06-citations-bibliography.json`；`05-f06-cross-references.json`；`06-f06-toc-page-numbers.json`；`07-f06-snapshot-undo-errors.json`；`08-f06-unicode-boundary-static.json`；`09-f06-capabilities-external.json`；`10-boundary-guard.json`；`11-final-check.txt`（A/B、全部套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-24-document-citations-toc.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Word/WPS/LibreOffice 桌面引文域/目录域/交叉引用 REF/PAGEREF/SEQ 域重开与自动更新、Word/WPS 引文样式与参考文献版式对拍、原生 DOCX citation/TOC/cross-reference/SEQ 部件写盘、参考文献库/管理器集成、真实 GUI/目录/引文版面/目视验收；未下载/安装/启动任何桌面软件/GUI/打印机驱动，未读写真实用户文档/配置；能力报告标 `limited_degradation`/`unsupported`/`unverified_external`，外部报告 `verified=false` 全 false。
- 限制：仅内部无头纯文本确定性格式（无 CSL 样式、脚注/尾注、图表目录、富格式/超链接）；TOC/文献表块为自动生成普通段落，手工编辑会被同步覆盖；单段码点内联锚点，字段段落及管理块不可插入；同段锚点不重叠，编辑严格落入锚点或覆盖锚点拒绝 `reference_anchor_conflict`；`move_block` 不可移动节符且移动后不得以节符开头；交叉引用目标限图/表/Heading1-3 段落，自引用拒绝、循环交叉引用不解析；TOC 页码迭代最多 5 轮；DOCX 适配器未改，仅导出渲染后扁平文本，无 Word 域/自动更新/`documentRefs`。
- 交接/独立复核：`tasks.json` EXT-F06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F06-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current=EXT-F06；44 任务，DONE 39、REVIEW 1、TODO 4）。复核请按上方命令全新临时目录串行复跑 `tests/ext_f06`（27/0、A/B 与证据一致）、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0 及全部既有套件/m1/arch/check 三模式；抽查 02–11、ADR-24、README/WORKLOG，重点核对块移动/跨节归属/图注表注书签同步、引文 numeric/author-year/参考文献排序与被引集合、交叉引用移动/删除/页码/失效、多级 TOC 与节感知显示页码、64 类快照严格校验、112 条错误 PACT Schema/原子性、F04/F05/字段共存、能力报告/外部未验与旧快照/DOCX 扁平导出兼容；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/document/outline.py`、`tests/ext_f06/`、`tools/ext_f06/`、`docs/workstation/evidence/EXT-F06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/43 项任务未改，守卫未改无需回退。
