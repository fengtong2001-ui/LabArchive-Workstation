# editors/references（MOD-J 文献库与引文端口，内部无头子集）

纯 Python 3.9 标准库（`copy`/`hashlib`/`json`/`re`），只导入同目录模块；不导入 `editors/document`、其他编辑器、`core/`、`shell/`、`hosts/`、`adapters/`、`workers/`，不读写文件系统/网络/数据库，不启动 GUI 或 EndNote/Zotero/WPS/Office。实现 **EndNote 风格**与 **Zotero 风格**两套参考配置：共享同一 `ReferenceSession` 实现、同一文献 ID（`ref-0001…`）、同一附件引用结构与同一引文渲染/引文端口接口，各自独立运行验收（默认引文样式不同：EndNote→numeric，Zotero→author-year）。

## 模块

| 文件 | 职责 |
|---|---|
| `authors.py` | 作者表示 `{family, given, literal}`；中文/机构作者保持 literal 全名；逗号西文姓名解析；保持作者输入顺序；引文/书目格式化（`et al.`、`&`、缩写）。 |
| `ris.py` | 多记录 RIS 解析：`TY/ER/AU/A1/TI/T1/JO/JF/T2/PY/Y1/DA/VL/IS/SP/EP/DO/PMID/AN/SN/UR/AB/N2/KW/PB/CY/ET/LA`；`PMID` 自定义标签支持；续行拼接；缺 `TY`/坏行/重复/非法字段显式报告，不静默丢记录。 |
| `bibtex.py` | 多记录 BibTeX 解析：花括号/引号值、`@string` 宏、`#` 连接、LaTeX 转义（`\&`/`\%`/`\_`/`\{` 等）、重音（`\'e`、`\"O`、`\c{c}` 等转 Unicode）、保护花括号机构作者、CJK 作者；多记录混合；`@comment/@preamble` 忽略；解析错误记录在对应条目。 |
| `styles.py` | 引文/书目渲染纯函数：`numeric`（按首次出现编号 `[n]`，页码 `p. N`/`pp. N-M`，书目按编号排序）与 `author-year`（`(Family, YEAR)`/`(Family & Other, YEAR)`/`(Family et al., YEAR)`，同第一作者+年份按题名/entryId 排序加 a/b/… 后缀，书目按第一作者/年份/题名/entryId 排序）；`normalize_page_locator`；不修改条目。 |
| `profiles.py` | 两套参考配置 `endnote`/`zotero` 声明：默认样式、共享接口说明（entryIdScheme、attachmentRefSchema、citationRenderInterface、styles/importFormats、sharedSessionImplementation、sharedPortImplementation）、11 条能力差异（7 supported、1 limited_degradation、2 unsupported、1 unverified_external）与 `unverified_external_report()`（真实桌面软件/原生库/Word 插件域/云同步/PDF 批注均未验）。 |
| `session.py` | `ReferenceSession`（schema `references.library.v1`）：条目字段（entryId/entryType/title/authors 有序/year/containerTitle/volume/issue/pages/publisher/place/edition/identifiers{DOI,PMID,ISBN,ISSN,URL}/abstract/language/keywords/tags/source 来源追溯）；`import_ris`/`import_bibtex` 批量导入（批量报告、重复检测显式跳过或 `on_duplicate="import"` 显式导入、非法记录逐条报告、`import_batches` 与每条 source{batchId,format,sourceName,recordIndex,recordKey,recordSha256}）；分组/分类/标签（删分类不删条目）；附件引用仅 `metadata` 或 `sandbox-ref`（不复制/不读取用户文件）；重复检测 `find_duplicates`（DOI/PMID/ISBN 与题名+年份+第一作者键，显式 groups）；`merge_entries` 合并（主条目保留，重复条目别名重定向 `aliases[dup]=primary`；补全缺失字段并记录 `identifierConflicts`；附件全部保留并转挂主条目；标签合并；分类成员去重映射；`merge_log`）；`undo`/`redo` 快照恢复条目/别名/附件/分类/标签/合并日志；`to_snapshot`/`from_snapshot`。 |
| `citation_port.py` | `CitationPort`（schema `references.citation_port.v1`）：文档侧引文插入/重排/移除/样式切换/双向定位；注入 `library` 与文档对象，只调用公共接口（`DocumentSession.insert_paragraph/delete_block/paragraph_order/cursor/document_version`），不导入 MOD-F；宿主保存文档侧引文锚点映射（`citationId/entryId/page/pageLabel/position/number/blockId/displayText/yearLabel/suffix`）与书目展示；`locate_citation`（正文→条目→附件+书目项，合并后动态别名重定向）、`locate_entry`（条目/别名→正文锚点列表+附件+书目项+tags/collectionIds）；`snapshot`/`from_snapshot` 用于与 MOD-F 文档快照一起重开。 |
| `envelope.py` / `__init__.py` | PACT-01 1.0.0 兼容 `ok`/`error_response` 与导出。 |

## 关键接口

- 文献库：`import_ris(text, source_name="", on_duplicate="skip")`、`import_bibtex(...)`、`add_entry(fields, source_name="")`、`get_entry`、`list_entries`、`resolve_entry_id`、`alias_chain`、`locate_entry`、`create_collection`、`delete_collection`、`add_to_collection`/`remove_from_collection`、`add_tag`/`remove_tag`、`entries_in_collection`、`entries_with_tag`、`search_entries`、`add_attachment`、`attachments_for`、`find_duplicates`、`merge_entries`、`undo`/`redo`、`to_snapshot`/`from_snapshot`。
- 引文端口：`CitationPort(library, document, style=None, session_id=...)`、`insert_citation(entry_id, page=None, after_block_id=None, citation_id=None)`、`move_citation(citation_id, after_block_id)`、`remove_citation(citation_id)`、`refresh_citations(style=None, force=False)`、`set_citation_style(style)`、`citations()`、`bibliography_entries()`/`bibliography_texts()`、`locate_citation(citation_id)`、`locate_entry(entry_id)`、`style_info()`、`snapshot()`/`from_snapshot(...)`。

## MOD-F 真实缺口与有限降级（已报告，未修改 MOD-F）

- MOD-F `DocumentSession` **没有原生引文域/引文锚点模型，也没有段落内文本范围替换 API**。按工单允许的有限降级，`CitationPort` 以 MOD-F 公开 `insert_paragraph` 插入可撤销的引文展示段落（文本如 `[1, p. 5]` / `(Smith et al., 2020a, pp. 5-7)`），并由端口托管文档侧锚点映射与书目展示；样式切换/重排时通过公开 `delete_block` + `insert_paragraph` 只替换引文展示段落，正文段落、批注、页眉与文档其他部分不变。锚点映射不是 MOD-F 原生字段，文档撤销后锚点不会自动回滚；已在 ADR-06/README/WORKLOG/证据 05/09 明确登记，不冒称原生文档能力。
- 完整 S4 组版/图表更新、PDF 附件批注（J05）、原生库迁移（.enl/.enlp/.sqlite、zotero.sqlite）、Word 插件域、云同步/登录、真实 EndNote/Zotero 桌面软件重开均未实现/未验（显式 `unsupported`/`unverified_external` 声明）；本卡只覆盖 S4 的“文献库→正文引文→条目→附件”可追溯路径。

## 未验

真实 EndNote/Zotero 桌面软件、原生库导入导出/Word 插件域、PDF 附件批注、云同步/登录、真实软件样式引擎、Windows/Linux、并发/性能门槛；未下载/安装/启动任何 GUI/Office/文献软件，未读取/修改用户真实文献库/附件/配置。
