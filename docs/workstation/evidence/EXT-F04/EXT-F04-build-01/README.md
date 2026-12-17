# EXT-F04-build-01 证据入口（Word 分节、页眉页脚、页码与横向页面 / F04 扩展）

工单：EXT-F04「Word 分节、页眉页脚、页码与横向页面（F04 扩展）」（phase EXT，role 文档，depends MOD-F/GAP-01；scope“editors/document、文档布局模型（从 GAP-01 子卡 GAP-EXT-word-F04-macos-arm64 立卡）”；accept“F04 通过：分节、页眉页脚、页码及横向页面；重开后页序与节设置一致”；resume“在 editors/document 增量实现分节、分节页眉/页脚、页码与横向页面及节感知分页顺序模型与快照重开一致（保持 tests/document 47/0、demo01 35/0 与既有回归；守卫透明同步）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-F04-build-01）。

路线：在既有 `editors/document/` 增量实现内部无头 F04 范围：新增 `editors/document/sections.py`（纯模型：分节记录/节符、页眉页脚模板与占位符、页码 restart/continue、横向逻辑容量、节感知分页计划与摘要、严格快照校验、F04 能力 profile 与外部未验报告）；最小修改 `editors/document/session.py`（API/状态/撤销/重做/快照可选 `sections` 键/旧 `set_header` 兼容/`export_snapshot` 向未改 DOCX 适配器映射节符为分页并保持单一 header）与 `editors/document/README.md`。既有 `layout.py`、`envelope.py`、`imaging.py`、`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、既有测试断言/计数均未改（新增 `tests/ext_f04`/`tools/ext_f04` 与 20 个既有守卫 runner 的 B03 透明豁免段 `ext_f04_scope`）。设计、语义、备选方案/限制与回退见 [ADR-22-document-sections-page-setup.md](ADR-22-document-sections-page-setup.md)；施工/失败自测与修正见 [WORKLOG.md](WORKLOG.md)。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/Word/WPS/LibreOffice/打印机/外部桌面软件/真实文档/配置访问；所有测试只在全新临时 `--workdir`/`--out-dir`。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f04/run_tests.py --workdir "$TMP/w-f04" --out-dir "$TMP/o-f04"     # 26/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"   # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"       # 35/0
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

前置：`构建/imagej/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。F04 未下载/安装依赖、未联网、未启动任何 GUI/Word/WPS/LibreOffice/Office/打印机/外部桌面软件、未读写真实用户文档/配置；合成数据与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/document/sections.py`（新增）；`editors/document/session.py`、`editors/document/README.md`（最小修改，2 个允许文件）；`layout.py`/`envelope.py`/`imaging.py`/`__init__.py` 未改。
- 测试：`tests/ext_f04/run_tests.py`（仅标准库薄入口）+ `tests/ext_f04/README.md`；`tools/ext_f04/run_ext_f04_tests.py`（26 断言：B01–B05、S01–S04、H01–H03、N01–N03、L01–L03、R01–R03、U01–U03、A01–A02）+ `tools/ext_f04/README.md`。
- 守卫透明同步：20 个既有守卫 runner（`demo01,demo02,demo03,events,ext_a04,ext_a05,ext_a06,ext_c04,ext_c05,ext_c06,fileio,gap,image,migrate,plots,references,slides,statistics,vector,wps`）仅 B03 守卫豁免段新增 `ext_f04_scope`；原散列在 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes`（20 个），新散列/实际变更在 `09-boundary-guard.json`、`10-final-check.txt`、`01-env-and-files.txt`；不改原断言 ID/计数/既有 scope 逻辑；旧 prestate/旧证据未改。
- 交接：`tasks.json` EXT-F04 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-F04；42 任务，DONE 37、REVIEW 1、TODO 4；其余 41 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 有序分节、节符位置/分区、空节/连续节符、稳定 ID、删除合并/撤销重做、非法位置原子 | 默认单节 section-0001 portrait/默认四边 72 margins/restart 1 decimal/空 header/footer/name；`after_block_id`、`before_block_id`、无参末尾追加均正确插入 `section_break` 并重建节 blockIds（如 S01 最终 4 节 `[[p1],[p2],[p3],[]]` pageCount 4）；连续节符 `after sb1` 得到 `[section-0001[p1], section-0003[], section-0002[p2,p3]]` 且 3 页空节页；删除节符合并并返回 `removedSectionId`（删 sb1 移除 section-0003 保留 section-0002；删 sb2 合并至 1 节），undo 恢复块/节与 planDigest、redo 重放；首块且下一块为节符删除被拒 atomic；含节符 `copy_range` 返回 `unsupported_operation/copy_complex_block` state 不变；空文档/位置/坏块 ID 全部 PACT 错误 | `03-f04-sections-blocks.json`、S01–S02、S04 |
| 2. 每节方向/margins/页眉页脚/页码/name|title 设置、别名、无变化 noChange、查询视图与非法字段原子 | update_section 一次设置 6 字段 changedFields 排序完整、margins 部分更新合并；title 别名=name；set_section_header_footer/orientation/margins/page numbering/section_page_numbering 可用；同值调用 noChange=True changedFields=[] 且快照不变；get_section/list_sections/section_layout 一致；非法 orientation、margins 负/超界/未知/ bool/NaN/Inf、header/footer 非字符串/超长/坏占位符、页码 format/mode/start=0/bool/float/continue+start/continue=False、name 超长/title 冲突、未知字段/未知节/冲突节符参数全部返回 PACT ErrorResponse 且快照、planDigest、版本、undo/redo 栈原子不变 | `03-f04-sections-blocks.json`、S03–S04、U02、B05 |
| 3. 页眉页脚模板/占位符/转义/空清除/长度与类型/不计入正文 | 每节中文/Unicode 模板按页渲染：sec1 两页 header `实验档案·第一章 1/2（总 1/3）`/`2/2（总 2/3）`、footer `页脚：第 1/2 页`；sec2 首页 `第二章 页眉`/空 footer；清除 footer 返回 changedFields `["footerText"]` 且页脚为空、header 不变；`{{page}}`/`}}` 输出字面量 `{page}`/`}`，`{{ {page} }}`→`{ 1 }`，`F {{x}} {sectionPage}`→`F {x} 1`；256 字符接受、257 拒绝；未知/孤立/未闭合占位符、非字符串拒绝 atomic；页眉页脚不入 `blocks`/`paragraph_order`/正文统计（bodyBlockCount=3，blocks 仅 3 段+1 节符） | `04-f04-headers-footers-page-numbers.json`、H01–H02 |
| 4. 旧 `set_header`/`doc.header`/首节同步/DOCX 单一 header 兼容 | 无 F04 旧文档 `set_header` 保持 `{"text":raw,"style":"Header"}` 与无 `sections` 旧快照；`第 {page} 页` 在 `page_plan()` 渲染 `第 1 页`，快照/导出 header 保持原模板；不良 style/占位符拒绝 atomic；加入节后首节继承旧 header 模板，再 `set_header("统一页眉")` 仅镜像首节，第二节页眉页脚独立渲染且 `doc.header`/export header 仍为统一页眉 | `04-f04-headers-footers-page-numbers.json`、H03、R01 |
| 5. 页码 restart/continue、空节、十进制显示、渲染占位符语义与摘要 | 3 节（页数 2/1/2）默认 `[[1,2],[3],[4,5]]`；sec2 restart 20 → `[[1,2],[20],[21,22]]`；sec1 restart 7 → `[[7,8],[20],[21,22]]`；sec2 continue → `[[7,8],[9],[10,11]]`；首节 continue 也 `[[1,2],[3],[4,5]]`；S01 样例 restart5 → `[[5,6],[7],[8,9]]` display `["5","6","7","8","9"]`；restart10 后 header 占位符 `{page}` 随新页码、`{pages}` 恒为总页 5、`{sectionPage}/{sectionPages}` 为节内；逐页 `pageDigest` 与顶层 `planDigest` 独立重算一致，读取 page_plan 不改快照/版本，编辑后摘要更新；空节页/首末页标志/blockIds 正确 | `04-f04-headers-footers-page-numbers.json`、N01–N03、R02 |
| 6. 混合 portrait/landscape 分页顺序、容量规则、块区间与表格跨页全局偏移；旧 `layout`/`page_count` 不变 | portrait(24,8)/landscape(48,4) 混合 4 页：blockIds `[[p1],[p2],[p3],[p4]]`、layout 方向容量交替、行数 5/5/3/3、pageNumber 1–4、sections pageNumbers `[[1,2],[3,4]]`、blockSpans 全局/local 页与 lines 正确、4 个 pageDigest 唯一；表格跨节：10 行表在 portrait 切 2 页（行 0–6/7–9）并在下页重复表头，6 行表在 landscape cap4 切 2 页（行 0–2/3–5），两表 `tableSplits` startPage/endPage/pageRows.page 全局偏移（1–2、3–4）且 localPage/localStart/End 保留，blockSpans 与书签 `tbl_long/tbl_wide` 正确；空/普通/长文档旧 `layout()==compute_layout(...)` 且 `layout.pageCount==page_count()==page_plan.pageCount`、无 sections 键；插入/撤销/重做/header/landscape/numbering 编辑均确定性重算且无变化 noChange | `05-f04-landscape-section-pagination.json`、L01–L03 |
| 7. 可选 `sections` 快照键/旧精确形状/重开逐页一致/严格校验/导出映射 | 旧文档 `to_snapshot` 精确 14 键无 sections，snapshot_json 往返相等；首次 `update_section` 显式 F04 键=旧 14+sections、undo 回到无键旧形状；add_section_break 后键含 2 节与 section_break 块；3 节富文档（portrait/landscape/portrait、自定义 margins、name、header/footer 占位符、restart/continue、表格、批注、书签）重开：`list_sections`/`get_section`/`section_layout`/`page_plan` pages/sections/blockSpans/tableSplits/planDigest 与重开前逐字段相等，快照逐字段相等，所有页字段齐全且摘要可重算；重开 6 页 numbering `[1,2,5,6,7,8]` 与 sec3 continue=8；25 类畸形快照（schema/冗键/空表/重复/非法 ID/方向/margins/占位符/超长/非串/页码/少多节/开头节符/无 sections 有节符/blocks 非列表/块缺 id/重复块 id）全部 ValueError 拒绝且输入对象不变；`export_snapshot` 无 sections、section_break→page_break、单一 header | `06-f04-snapshot-reopen-compat.json`、R01–R03、H03 |
| 8. Unicode/边界、错误语料 PACT Schema/JSON clean/原子性、既有字段/书签/批注兼容 | 中文/§/emoji/日文/阿拉伯文/№① 页眉页脚、节名 80 Unicode 字符接受、margins 0/1000 及 1.5 小数接受、页码 start 999999；同操作两个独立 session 的 pagePlanDigest/pages 完全相同；Unicode 256 字符 header 接受；错误语料 53 条全 PACT 1.0.0 `ErrorResponse` Schema 合法（invalid=[]、allCleanJson=true、4 code/16 reason，含 NaN/Inf details 安全化），每类错误后快照/版本/planDigest/undo-redo 栈不变；动态字段 r1→publish r2 stale（显示 `P = [待刷新：绑定 r1，源 r2]`，value None）→refresh 更新 `P = 0.50000000000`（r2），冻结字段恒为 `P = 0.02131164113（冻结副本，来源 r1）`；删节符/undo 后字段/sources/批注/书签/块保持正确，重开后字段显示/批注/书签/表格 `表 1 编号表` 保持 | `07-f04-unicode-boundary-errors.json`、U01–U03、B05 |
| 9. 能力差异/外部未验/DOCX 适配器忽略 F04 | `f04_capability_report()` profile `word-sections-page-setup-f04-headless`、task EXT-F04/catalogId F04/gapCardId `GAP-EXT-word-F04-macos-arm64`、9 项（supported 5=分节/页眉页脚/页码/横向分页/快照兼容；limited 1=逻辑分页/仅十进制/DOCX 忽略）；unsupported 1=原生 Word/WPS 分节/页脚/页码域/GUI；unverified_external 2=真实 Word/WPS 重开对拍、真实 GUI/标尺/打印预览/目视，返回深拷贝可隔离；`f04_unverified_external_report()` verified=false、8 features 全 false、未下载/安装/启动声明齐全；F04 文档 `export_snapshot` 把节符转 `page_break`、无 sections、单一旧式页眉，未改 DOCX `serialize_docx` 可导出 ZIP（含 `word/header1.xml`、无 footer 部件、单 `<w:sectPr>`、固定纵向 `w:pgSz w=11906 h=16838`、含分页 break、header1 含旧式页眉且不含第二节页眉/页脚） | `08-f04-capabilities-external.json`、A01–A02 |
| 10. 守卫/边界/全量回归 | prestate 1551 个其余受保护旧文件 0 差异；2 个允许文档文件实际变更；20 个授权守卫 runner 原/新散列实际不同且均含 `EXT-F04`/`ext_f04_scope`，其余旧文件 0 差异；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全部 20 守卫套件与所有既有套件/m1/arch/check 结果见 `10-final-check.txt` | `00-pre-state.json`、`09-boundary-guard.json`、`10-final-check.txt` |

## 证据文件（15 个）

`00-pre-state.json`（改代码/守卫前捕获：protectedTree 1551 个旧文件散列（排除任务文档、新证据、2 个允许文档文件、20 个授权守卫 runner）、allowedScopeOriginalHashes 2 文件原散列、authorizedRegressionGuardOriginalHashes 20 守卫原散列、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、F04 子卡、42 任务/DONE 37/TODO 5/current=EXT-F04、新路径 existenceBefore false）；`01-env-and-files.txt`；`02-ext-f04-tests.json` + `.txt`；`03-f04-sections-blocks.json`；`04-f04-headers-footers-page-numbers.json`；`05-f04-landscape-section-pagination.json`；`06-f04-snapshot-reopen-compat.json`；`07-f04-unicode-boundary-errors.json`；`08-f04-capabilities-external.json`；`09-boundary-guard.json`；`10-final-check.txt`（A/B、27 个套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-22-document-sections-page-setup.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Microsoft Word/WPS/LibreOffice 桌面重开页序、节属性、multiple headers/footers、page-number fields、横向分节与真实排版对拍；真实字体度量/页边距几何/重排/打印输出/打印预览/标尺/GUI/输入法/目视验收；原生 DOCX 多节/页脚/页码域写盘。未下载/安装/启动任何桌面软件/GUI/打印机驱动，未读写真实用户文档/配置；能力报告标为 `limited_degradation`/`unsupported`/`unverified_external`，外部报告 `verified=false` 全 false。
- 限制：仅内部无头逻辑模型；分页按节复用既有行数估算（landscape 行宽 ×2、行容量减半且 ≥1，纯约定）；页码仅十进制；页眉页脚纯文本模板 4 占位符（无格式/多部件/奇偶首页不同）；分节仅下一页分节；DOCX 适配器未改，忽略节/页脚/横向/页码并只导出单一旧 `header`（占位符不渲染），节符降级为普通分页；旧无节文档 `layout()`/`page_count()` 行为与快照形状保持。
- 交接/独立复核：`tasks.json` EXT-F04 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F04-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-F04；42 任务，DONE 37、REVIEW 1、TODO 4）。复核请按上方命令在全新临时目录串行复跑 `tests/ext_f04`（26/0、A/B 与证据一致）、`tests/document` 47/0、`tests/demo01` 35/0 与全部既有套件、m1、arch、check 三模式；抽查 02–10、ADR-22、README/WORKLOG，重点核对分节块归属/连续节符/删除合并/稳定 ID、页眉页脚占位符与转义/长度/类型、restart/continue 跨空节页码与 `{pages}` 语义、横向容量/页序/表格切分全局偏移与 blockSpans、快照可选键/旧 14 键形状/重开逐页一致/25 类严格校验/导出映射、PACT ErrorResponse 53 条与原子性、20 守卫仅 `ext_f04_scope` 与 prestate 1551/夹具 7/contracts 56/catalog 0 变化；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/document/sections.py`、`tests/ext_f04/`、`tools/ext_f04/`、`docs/workstation/evidence/EXT-F04/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 20 个守卫 runner；恢复 `tasks.json` EXT-F04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""` 与原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/41 项任务未改。
