# tests/references（MOD-J 文献库与引文端口测试入口）

薄入口 `tests/references/run_tests.py` 只调用 `tools/references/run_references_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区夹具通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/EndNote/Zotero/WPS/Office 进程；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录，不读取/修改用户真实文献库/附件/配置；合成附件仅在 workdir 下创建并只作为 `sandbox-ref` 元数据引用（编辑器不读取/不拷贝）。

## 运行

```sh
cd <仓库根>
python3 tests/references/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out
# 预期：exit 0；SUMMARY MOD-J pass=46 fail=0 contractVersion=1.0.0
```

输出：
- `02-references-tests.json`：全部断言与摘要；
- `03-j01-batch-import.json`、`04-j02-citations-styles.json`、`05-j03-duplicate-merge.json`、`06-profiles-capability-diff.json`、`07-external-unverified.json`：两配置档 J01/J02/J03 场景、能力差异与外部未验明细。

## 覆盖（46 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B09 | 边界/静态 | PACT 1.0.0 与内部 schema；冻结 contracts 56 文件 0 差异；MOD-J prestate 1191 个受保护旧文件 0 变化；参考夹具 6 文件 0 变化；`editors/references` 纯标准库（copy/hashlib/json/re）无文件系统/无 GUI/无 peer editor 导入/无私有 document·library 访问；无 EndNote/Zotero/Office/WPS 主进程/Java helper；git index 空；8 类公共错误响应 Schema 合法 + 非法导入显式报告；单一共享实现/无 SQLite 使用/配置文件清单完整 |
| C01–C03 | 两配置/差异/样式/外部未验 | `endnote`(默认 numeric)/`zotero`(默认 author-year) 共享接口（entryIdScheme `ref-NNNN`、附件引用 schema、citationRenderInterface、sharedSessionImplementation/sharedPortImplementation、styles numeric/author-year、RIS/BibTeX）；11 条能力差异计数 supported=7/limited_degradation=1/unsupported=2/unverified_external=1 且均 `bothProfiles=true`；`normalize_page_locator` 9 组（None/空/`5`/`p. 5`/`5-7`/`5--7`/`5–7`/`12, 14`/`Section 2`）；同年消歧后缀 a/b 仅同第一作者+年份且按题名/entryId；LaTeX 重音解码；外部未验报告两配置均 verified=false、策略不启动 GUI/不读写用户库、原生格式明确列出 |
| J01_01–04 × {endnote,zotero} | J01 批量导入（每配置独立 4 条） | RIS 4 记录混合：2 条导入（ref-0001 英文+中文+机构作者顺序/literal 标记、题名/年/卷期页/DOI/PMID/关键词/续行摘要；ref-0002 中文机构作者/图书/ISBN/URL/出版社/地址）、1 条重复（DOI 大小写等价 + title-year-author 键显式报告 matched ref-0001、action skipped）、1 条非法（missing_authors+invalid_year 逐条报告），计数 4/2/1/1；再次导入同 RIS 得 imported 0/duplicates 3/invalid 1 且书库仍 2 条、批次 2 个；BibTeX 5 记录混合：3 条导入（`@string` 宏、`Caf\'e`→Café/`{\"O}`→Ö/`{\c{c}}`→ç 重音、`{A} Study` 花括号清理、`\& \% \_` 转义、`{{World Health Organization}}` 机构作者 literal、张三/王小明中文作者、DOI/ISSN/ISBN/URL、article/inproceedings/book 类型、页码 `45--60`→`45-60`/`1--10`→`1-10`）、2 条非法（missing_title/badyear invalid_year）；条目 source 记录 batchId/format/sourceName/recordIndex/recordKey/64位 recordSha256，批次报告计数与导入条目 IDs 可追溯 |
| J02_01–08 × {endnote,zotero} | J02 正文引用/样式/S4（每配置独立 8 条） | 两配置默认样式分别为 numeric/author-year；collections（删除临时分类不删条目）/tags/search（Café 检索与分类过滤）/附件 metadata（sha256/filename/sizeBytes）与 sandbox-ref（不拷贝、合成文件散列不变）两附件可查；numeric 按文档顺序插入 4 条引文 c1 ref-0001 p.5、c2 ref-0002 p.12、c3 ref-0003 p.5-7、c4 ref-0004 p.9（置于 p_results 后 c3 后）：显示 `[1, p. 5]`/`[2, p. 12]`/`[3, pp. 5-7]`/`[4, p. 9]`，锚点记录 entryId/page/pageLabel/position/number/blockId/displayText，正文段落不变、undo 栈 +4，书目 4 条按编号排序并含 DOI/URL。`locate_citation(c1)` 返回条目+2 附件+书目项；`locate_entry(ref-0001)` 返回 citations [c1]+2 附件+tags+collectionIds；`locate_entry(ref-0002)` 返回 [c2]。`move_citation(c4, p_intro)` 重排为 [c4,c1,c2,c3]，编号重算为 1..4、显示更新 `[1, p. 9]`/`[2, p. 5]`/`[3, p. 12]`/`[4, pp. 5-7]`、书目重排 [ref-0004,ref-0001,ref-0002,ref-0003]，正文方法与结果段落仍在原相对位置。`set_citation_style("author-year")`：显示 `(Lee & 王小明, 2021, p. 9)`、`(Smith et al., 2020b, p. 5)`、`(中国疾病预防控制中心, 2021, p. 12)`、`(Smith et al., 2020a, pp. 5-7)`；同年 Smith 2020 按题名排序 a/b（ref-0003 a "A Study…"、ref-0001 b "中文标题…"）；书目排序 [ref-0004 2021, ref-0003 2020a, ref-0001 2020b, ref-0002 2021]，number=null、position 1..4、`yearLabel` 含 2020a/2020b；样式切换前后文献库 snapshot 完全一致（条目元数据/附件/分类/标签/别名/导入批次不变）、批注/页眉/正文不变、合成附件文件散列不变；仅 4 个引文段落块 ID 被替换、文本更新，正文 3 段与批注 target 保持、文档块数不变。快照重开（library+MOD-F document+port snapshot）后 author-year 显示/书目/位置一致，`locate_citation`/`locate_entry` 仍追溯到条目+2 附件+书目项，再切回 numeric 可重排编号与书目 |
| J03_01–05 × {endnote,zotero} | J03 重复合并/撤销（每配置独立 5 条） | 重复夹具：RIS ref-0001 + BibTeX `on_duplicate="import"` 显式导入 ref-0002（同 DOI/题名/年份/作者，重复报告 action imported、matchKeys DOI+title-year-author）；`find_duplicates` 返回 1 组 [ref-0001,ref-0002]。合并 ref-0002→ref-0001：`merge_entries` 返回 primaryId/duplicateId/alias；补全缺失字段 `abstract`/`identifiers.ISBN`/`identifiers.PMID`，主条目保留原 DOI/ISSN/作者顺序/题名/年份，tags 合并；`movedAttachmentIds` [att-0002,att-0003]；两分类成员去重映射到主条目。附件保留 3 个（att-0001 metadata 主 + att-0002 sandbox-ref + att-0003 metadata 重复），ID 集合不变、元数据/散列/文件名/sandboxRef 不变，后两者 entryId 改主条目并标 `mergedFromEntryId=ref-0002`；合并后 `attachments_for("ref-0002")` 经别名返回 3 个，`follow_alias=False` 返回 0。旧引文重定向：cA(ref-0001) 与 cB(原 ref-0002) 刷新后均 resolvedEntryId=ref-0001，cB redirected=true/aliasChain ["ref-0002"]；numeric 下 cB `[2, p. 15]`→`[1, p. 15]`、书目 2→1 条；author-year 下 cB `(Chen & 李娜, 2019b, p. 15)`→`(Chen & 李娜, 2019, p. 15)`（同年消歧后缀消失）；`locate_citation(cB)` 返回主条目+3 附件+书目项；`locate_entry("ref-0002")` resolved ref-0001、citations [cA,cB]、附件 3。撤销 `undo` 精确恢复两条条目/空 aliases/主条目缺省 identifiers 与空 abstract/重复条目 PMID/ISBN/abstract/tags/att1 归 ref-0001、att2/att3 归 ref-0002/分类成员含两条/merge_log 空，附件 3 个元数据不变；端口刷新后显示/书目恢复合并前（numeric `[1,p.10]`/`[2,p.15]`；author-year 2019a/2019b），locate 重定向解除。`redo` 重新应用合并、别名重定向、附件合并、引文显示与 locate 再次一致；全部过程合成附件文件散列不变 |

## 未验

真实 EndNote/Zotero 桌面软件、原生库（.enl/.enlp/.sqlite、zotero.sqlite/storage）、Word 插件域、PDF 附件批注（J05）、云同步/登录、分类检索高级筛选、真实字体/样式引擎、Windows/Linux、并发/性能门槛均未验；本卡不启动任何 GUI/Office/文献软件，不读写用户真实文献库/附件/配置。MOD-F 缺口（无原生引文锚点/文本范围替换 API）以 CitationPort 托管锚点+可撤销展示段落有限降级，不冒称原生能力。
