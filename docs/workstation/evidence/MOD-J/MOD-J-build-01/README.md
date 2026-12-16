# MOD-J-build-01 证据入口（文献库与引文端口，EndNote/Zotero 参考配置）

工单：MOD-J「EndNote 与 Zotero」第一版内部可用文献库与引用端口（M3，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：**REVIEW，待独立复核；非 DONE。**
路线：新增 `editors/references/`（单一共享 `ReferenceSession` 实现 + 两套参考配置 `endnote`/`zotero`、RIS/BibTeX 批量解析、分组/标签/附件引用、重复合并/撤销/别名重定向、numeric/author-year 引文样式、`CitationPort` 引文端口；纯标准库，无文件系统/网络/GUI/数据库，不导入其他编辑器或 MOD-F 实现）+ `tests/references/` 薄入口 + `tools/references/run_references_tests.py`（46 断言，两配置独立跑 J01–J03）。未启动 GUI/Office/WPS/EndNote/Zotero，未下载/安装依赖，未读取/修改用户真实文献库/附件/配置，未修改既有模块/契约/旧证据/夹具，未提交/推送。详见 `ADR-06-references-citation-port.md`。

## 复验命令（仓库根，全新空临时目录）

```sh
python3 tests/references/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out  # 预期 46 PASS / 0 FAIL，exit 0
python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out            # 既有 6/6、215 断言
python3 tools/arch/check_deps.py                                                    # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖需要准备；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录；合成附件文件只在 workdir 下创建并以相对 `sandbox-ref` 元数据引用，编辑器不读取/不拷贝。

## 交付位置

- `editors/references/`：`session.py`（`ReferenceSession`：条目字段/有序作者/标识符/来源溯源、`import_ris`/`import_bibtex`、collection/tag/attachment、`find_duplicates`/`merge_entries`/undo/redo、snapshot）、`ris.py`、`bibtex.py`、`authors.py`、`styles.py`（numeric/author-year 纯渲染、页码规则、同年 a/b 消歧）、`citation_port.py`（`CitationPort`：引文展示段落插入/重排/移除/样式切换、锚点映射、双向 `locate_citation`/`locate_entry`、snapshot）、`profiles.py`（两配置共享接口/差异/外部未验报告）、`envelope.py`、`__init__.py`、`README.md`。
- `tests/references/run_tests.py`（薄入口，无第一方导入）+ `tests/references/README.md`；`tools/references/run_references_tests.py`（46 断言套件）。
- 本证据目录 `docs/workstation/evidence/MOD-J/MOD-J-build-01/`（14 个文件）。
- `tasks.json`（MOD-J REVIEW/owner/evidence/resume、current=MOD-J，34 tasks）、`HANDOFF.md` 顶部 MOD-J 交付条目、`STATUS.md`（`check.py --sync` 重建）。

## 验收映射（J01–J03 两配置均通过；S4 引文路径可追溯）

| 验收项 | 实测结果（endnote 与 zotero 每配置独立断言） | 证据 |
|---|---|---|
| **J01 批量导入（RIS/BibTeX）** | RIS 4 记录混合（中英文多作者+`World Health Organization,` 机构作者、中国疾控中心中文机构图书、重复 DOI 大小写等价、非法缺作者缺年）：两配置均 imported 2（ref-0001/ref-0002）、duplicates 1（matched ref-0001、matchKeys DOI+title-year-author、action skipped）、invalid 1（missing_authors+invalid_year），作者顺序/literal 标记/年份/题名/期刊卷期页/DOI/PMID/ISBN/URL/关键词/续行摘要均保留；再次导入同 RIS 得 imported 0/duplicates 3/invalid 1 且书库仍 2 条；BibTeX 5 记录混合（`@string` 宏、`#`/花括号/转义/重音 `Caf\'e`→Café/`{\"O}`→Ö/`{\c{c}}`→ç、`{{World Health Organization}}` 机构作者、张三/王小明中文作者、article/inproceedings/book 类型、DOI/ISSN/ISBN/URL、`45--60`→`45-60`）：两配置均 imported 3（ref-0003/ref-0004/ref-0005）、invalid 2（missing_title、badyear invalid_year）；每条 source 带 batchId/format/sourceName/recordIndex/recordKey/recordSha256，批次报告与条目列表可追溯来源。 | `03-j01-batch-import.json`、`J01_01`–`J01_04` × endnote/zotero |
| **J02 正文引用、样式切换与 S4 路径** | 两配置均支持 collections（删除临时分类不删条目）/tags/search/附件引用（metadata 与 sandbox-ref，合成附件散列未变，不拷贝）；默认样式 endnote=`numeric`、zotero=`author-year`；numeric 下按正文顺序插入 4 条带页码引文 c1 `[1, p. 5]`、c2 `[2, p. 12]`、c3 `[3, pp. 5-7]`、c4 `[4, p. 9]`，锚点记录 entryId/page/pageLabel/position/number/blockId/displayText，正文段落不变、undo 栈 +4，书目 4 条按编号排序并含 DOI/URL；`locate_citation(c1)` 返回条目+2 附件+书目项，`locate_entry(ref-0001)` 返回正文锚点 [c1]+附件+tags+collectionIds，`locate_entry(ref-0002)` 返回 [c2]；`move_citation(c4,p_intro)` 重排后编号 1..4、显示更新 `[1, p. 9]`/`[2, p. 5]`/`[3, p. 12]`/`[4, pp. 5-7]`、书目重排 [ref-0004,ref-0001,ref-0002,ref-0003]；切 `author-year` 后显示 `(Lee & 王小明, 2021, p. 9)`、`(Smith et al., 2020b, p. 5)`、`(中国疾病预防控制中心, 2021, p. 12)`、`(Smith et al., 2020a, pp. 5-7)`（同年 Smith 2020 按题名消歧 a=ref-0003、b=ref-0001），书目排序 [ref-0004 2021, ref-0003 2020a, ref-0001 2020b, ref-0002 2021] 且 `yearLabel`/`suffix`/position 正确、number=null；样式切换前后文献库 snapshot 逐字节一致、条目元数据/附件/分类/标签/别名/导入批次不变、文档批注/页眉/正文不变、合成附件文件散列不变、仅 4 个引文展示段落块被替换且文档块数不变；快照重开（library+MOD-F document+port）后 author-year 显示/书目/位置与双向定位保持一致，可再切回 numeric 重排。 | `04-j02-citations-styles.json`、`J02_01`–`J02_08` × endnote/zotero |
| **J03 合并重复与撤销重定向** | 重复夹具：RIS ref-0001 + BibTeX 同 DOI/题名/年/作者 `on_duplicate="import"` 显式导入 ref-0002（重复报告 action imported），`find_duplicates` 得 1 组 [ref-0001,ref-0002]（DOI + title-year-author 键）。合并 ref-0002→ref-0001：`merge_entries` 返回 primaryId/duplicateId/alias，补全 `abstract`/`identifiers.ISBN`/`identifiers.PMID`、主条目保留 DOI/ISSN/作者顺序/题名/年份，tags 合并、两分类成员去重映射主条目；3 个附件全部保留且 ID 集合不变（att-0001 metadata 主条目；att-0002 sandbox-ref + att-0003 metadata 原重复条目转挂主条目并标 `mergedFromEntryId=ref-0002`，元数据/散列/sandboxRef 不变），`attachments_for("ref-0002")` 经别名返回 3 个，`follow_alias=False` 返回 0。旧引文 cB 保留 entryId=ref-0002、resolvedEntryId=ref-0001、redirected=true、aliasChain ["ref-0002"]；numeric 下显示 `[2, p. 15]`→`[1, p. 15]`、书目 2→1；author-year 下 `(Chen & 李娜, 2019b, p. 15)`→`(Chen & 李娜, 2019, p. 15)`（同年消歧后缀消失）；`locate_citation(cB)` 返回主条目+3 附件+书目项，`locate_entry("ref-0002")` resolved ref-0001、citations [cA,cB]、附件 3。`undo` 精确恢复两条条目/空 aliases/主条目缺省字段与空 abstract/重复条目 PMID·ISBN·abstract/tags/att1 归 ref-0001、att2·att3 归 ref-0002/分类成员含两条/merge_log 空，附件 3 个元数据不变；端口刷新后引文显示/书目恢复合并前，重定向解除；`redo` 重新合并并恢复别名重定向/附件合并/引文显示；合成附件文件散列全程不变。 | `05-j03-duplicate-merge.json`、`J03_01`–`J03_05` × endnote/zotero |
| **两配置/能力差异/外部未验** | `endnote`（默认 numeric）与 `zotero`（默认 author-year）共享 entryIdScheme `ref-NNNN`、附件引用 schema（metadata/sandbox-ref）、citationRenderInterface、styles、importFormats、同一 `ReferenceSession`/`CitationPort` 实现；11 条能力差异：supported=7、limited_degradation=1（CitationPort 因 MOD-F 缺口托管文档引文锚点）、unsupported=2（PDF 批注 J05；原生库迁移/Word 引文域）、unverified_external=1（真实桌面软件重开/插件/云同步），全部 `bothProfiles=true`；`normalize_page_locator` 9 组规则通过，同年消歧仅同第一作者+年份按题名/entryId 加 a/b，不同作者/不同年不加；LaTeX 重音解码正确。`unverified_external_report()` 两配置 `verified=false`，策略不启动 EndNote/Zotero/Office/WPS/GUI、不读写用户文献库/附件/配置、无网络；原生格式 `.enl/.enlp/.sqlite` 与 `zotero.sqlite`/storage、Word 插件域、云同步、PDF 批注均登记未验；未读取/调用任何真实文献库/桌面软件。 | `06-profiles-capability-diff.json`、`07-external-unverified.json`、`C01`–`C03` |
| **ADR-06、既有模块缺口与边界/回归** | `ADR-06-references-citation-port.md` 记录共享模型/两配置、J01 导入溯源、J02 引文端口与 MOD-F 缺口有限降级、J03 合并/撤销、外部未验与回退。**MOD-F 真实缺口（已报告，未修改 MOD-F）**：`DocumentSession` 无原生引文域/引文锚点模型与段落内文本范围替换 API；`CitationPort` 仅用公开 `insert_paragraph`/`delete_block`/`paragraph_order` 插入可撤销引文展示段落并托管锚点映射，重排/改样式只替换引文展示段落，正文/批注/页眉不变，锚点映射不是原生文档字段（已登记）。边界：`editors/references` 纯标准库/无文件系统/无 SQLite/无 GUI/无 peer editor 导入/无私有 doc·library 访问；冻结 contracts 56 文件 0 差异；MOD-J prestate 1191 个受保护旧文件 0 变化；参考夹具 6 文件 0 变化；git index 空；未提交/推送；`tests/references` 46/0 exit 0（A/B 去 `ranAt` 一致）；`tests/m1` 6/6、215 断言；既有回归 `tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/wps` 44/0 均 exit 0；`tools/arch/check_deps.py` 0 违规（195 文件/107 py/1 JS-TS、477 imports、132 解析边；layers adapters=28, contracts=51, core=11, editors=41, hosts=10, shell=7, tests=41, workers=6）；`check.py` 三模式 0（OK 34 tasks, 104 cases, current MOD-J；BASELINE MATCH 122）。 | `ADR-06-references-citation-port.md`、`08-boundary-static.json`、`09-final-check.txt`、`B01`–`B09` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/任务状态（MOD-B DONE、MOD-J TODO、current MOD-J、34 tasks）、冻结 contracts 56 核对、1191 个受保护既有文件散列、6 个参考夹具/REF 散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增代码与 README 的 SHA-256/大小、无下载/无新依赖/无 GUI/Office/文献软件启动说明 |
| `02-references-tests.txt` / `.json` | `tests/references/run_tests.py` 全新 workdir/out-dir 完整输出与结果（**46 PASS / 0 FAIL**） |
| `03-j01-batch-import.json` | 两配置 RIS/BibTeX 导入明细、重复/非法报告、来源批次/记录溯源 |
| `04-j02-citations-styles.json` | 两配置 collections/tags/附件、numeric 引文锚点/双向定位、重排编号、author-year 消歧/排序/页码、样式切换隔离、快照重开 S4 路径 |
| `05-j03-duplicate-merge.json` | 两配置重复夹具、合并/别名重定向、附件/分类/标签合并、numeric/author-year 引文变化、undo/redo 精确恢复 |
| `06-profiles-capability-diff.json` | 两配置声明、共享接口、能力差异 11 条、样式规格、外部未验引用 |
| `07-external-unverified.json` | 两配置外部桌面软件/原生库/Word 插件域/云同步/PDF 批注未验矩阵 |
| `08-boundary-static.json` | B/C 边界静态断言结果、能力摘要 |
| `ADR-06-references-citation-port.md` | ADR-06「文献库模型与引文端口」（决定/缺口/未验/回退） |
| `09-final-check.txt` | 最终收尾校验：tests/references A/B、M1、既有 document/grid/slides/wps 回归、ARCH、check.py 三模式、git、冻结契约/受保护/参考散列、进程/残留/脱敏扫描、证据散列、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（设计、实现、自测失败与修正、最终结果、未验/交接回退） |

## 关键结果与边界

- `tests/references` 46/0 exit 0；J01–J03 在 endnote 与 zotero 两套参考配置下分别通过；S4 引文路径（库→正文引文→条目→附件→书目）可双向定位、重排更新、样式切换隔离、快照重开可复验；重复合并/撤销/重做/别名重定向可逆且附件全部保留。
- 两配置共享同一实现、ID 方案、附件引用 schema 与引文渲染/端口接口，未复制两套存储层；`editors/references` 纯标准库、无文件系统/网络/GUI/其他编辑器导入。
- **既有模块缺口（已报告未修改）**：MOD-F 无原生引文锚点/字段或段落内文本范围替换 API；`CitationPort` 仅用公开 API 插入可撤销引文展示段落并托管锚点映射，样式切换只替换引文展示段落，正文/批注/页眉不变；不冒称原生文档能力。
- **未验**：真实 EndNote/Zotero 桌面软件重开/导入导出、原生库（.enl/.enlp/.sqlite、zotero.sqlite/storage）、Word 插件引文域、PDF 附件批注（J05）、云同步/登录、完整 S4 组版/图表更新、J06–J08、Windows/Linux、并发/大文件/PLAN 第 27 节性能门槛；未启动任何 GUI/Office/文献软件，未读取/写入用户真实文献库/附件/配置。
- `references.library.v1`/`references.citation_port.v1` 为内部初始 schema，未改冻结 PACT contracts。

## 交接与回退

- `tasks.json`：MOD-J 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-J-build-01，evidence 14 项，reviewer 空），`current` 保持 MOD-J；不置 DONE；MOD-B/MOD-G/MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE。HANDOFF 顶部已加 MOD-J 交付条目，STATUS 已 `--sync`。
- 复核建议：全新临时目录运行 `python3 tests/references/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 46/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-06、README/WORKLOG，确认无 GUI/Office/EndNote/Zotero 进程与参考夹具/受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：将 `tasks.json` MOD-J 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先建立重复条目夹具与文档锚点」），删除 HANDOFF 顶部 MOD-J 条目并运行 `check.py --sync`；删除新增 `editors/references/`、`tests/references/`、`tools/references/`、`docs/workstation/evidence/MOD-J/`；既有契约/模块/旧证据/正式应用/夹具未改，回退不影响 M1 与既有验收。
