# ADR-06 文献库模型与引文端口（EndNote / Zotero 参考配置，MOD-J）

- 决策编号：ADR-06
- 日期：2026-12-16
- 关联任务：MOD-J「EndNote 与 Zotero」（工单 MOD-J-build-01）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不构成真实 EndNote/Zotero 实机验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节（S4）、06–12 节（分层/身份引用/编辑器契约/换端口）、24 节 J、26–30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；MOD-F `editors/document` 公开 API；MOD-A/MOD-G 既有约定。
- 证据根：`docs/workstation/evidence/MOD-J/MOD-J-build-01/`。

## 1. 背景与约束

1. MOD-J 要求交付第一版内部可用的文献库与引用端口，J01 批量导入 RIS/BibTeX（中英文作者、多作者/机构作者、花括号/转义/重音/Unicode、多记录混合、重复/非法显式报告），J02 正文引用（带页码引文、锚点记录 entryId/页码/位置/编号、正文↔条目↔附件双向定位、重排编号、numeric/author-year 样式切换含同年消歧/排序/页码规则且只重排引文与书目），J03 合并重复并撤销（旧引用可逆重定向、附件保留），覆盖 S4 引文路径（库→正文→条目→附件）。
2. 边界：纯 Python 3.9 标准库，无新依赖/网络下载；不启动 GUI/Office/WPS/EndNote/Zotero/LibreOffice；`editors` 仅可导入 contracts 与自身，不互引其他编辑器；不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 editors/adapters/workers、旧证据、正式应用源码、夹具；发现既有模块缺口先报告不擅自改；不提交/推送。
3. 真实 EndNote/Zotero 桌面软件、原生库（`.enl/.enlp/.sqlite`、`zotero.sqlite`、storage）、Word 插件域、云同步/登录、PDF 附件批注均为外部能力：不下载、不安装、不启动，不读取/回写用户真实文献库/附件/配置；以显式 `unsupported`/`unverified_external` 声明登记，不冒充实机验收。

## 2. 决定

### 2.1 单一文献库实现 + 两套参考配置

- 新增 `editors/references/`（`session.py`、`citation_port.py`、`styles.py`、`ris.py`、`bibtex.py`、`authors.py`、`profiles.py`、`envelope.py`、`__init__.py`、`README.md`），只导入标准库（`copy`/`hashlib`/`json`/`re`）与同目录模块，无文件系统/数据库/GUI/其他编辑器导入。
- 两套参考配置 `endnote`（EndNote 风格，默认 citation style `numeric`）与 `zotero`（Zotero 风格，默认 `author-year`）共享**同一个** `ReferenceSession` 实现、同一文献 ID 方案（`ref-0001…`，合并后旧 ID 作为 alias 重定向）、同一附件引用 schema（`metadata` / `sandbox-ref`，不读取/不拷贝用户文件）、同一引文渲染接口（`styles.render`）与同一 `CitationPort` 接口；配置与原生格式/桌面软件差异声明在 `profiles.py`。测试对两个配置分别独立执行 J01/J02/J03 全部场景（检查 ID 带 `_endnote_`/`_zotero_`）。
- 文献条目字段：`entryId`、`entryType`（article-journal/conference-paper/book/chapter/thesis/report/webpage/manuscript/misc）、`title`、有序 `authors`（`{family,given,literal,raw}`；机构/中文作者 literal 保留全名，西文逗号姓名拆分）、`year`（4 位）、`containerTitle`、`volume`/`issue`/`pages`、`publisher`/`place`/`edition`、`identifiers`（`DOI/PMID/ISBN/ISSN/URL/accession`）、`abstract`、`language`、`keywords`、`tags`、`source`（导入批次溯源）等。ID 与计数器随快照保存/恢复（`from_snapshot` 恢复 `version_counter` 防回退）。
- 分组/分类/标签：`create_collection/delete_collection/add_to_collection/remove_from_collection/add_tag/remove_tag/entries_in_collection/entries_with_tag/search_entries`；删除分类只删除分类成员关系，不删除条目。

### 2.2 J01 批量导入（RIS / BibTeX）

- `ris.py`：多记录 RIS 解析（`TY/ER/AU/A1/TI/T1/JO/JF/T2/PY/Y1/DA/VL/IS/SP/EP/DO/PMID/AN/SN/UR/AB/N2/KW/PB/CY/ET/LA`；支持自定义 `PMID` 标签、续行拼接、年份从 `2021/05/01` 提取；缺 `TY`/坏行/缺 `ER` 有显式 warning/error）。
- `bibtex.py`：自研纯标准库 BibTeX 解析器，支持多记录混合、`@string` 宏、`#` 连接、花括号/引号值、嵌套花括号清理、LaTeX 转义（`\&`/`\%`/`\_`/`\{`/`\}`）、重音/特殊字符转 Unicode（`\'e`→é、`\"O`→Ö、`\c{c}`→ç、`\ss`→ß 等）、保护花括号机构作者（`{{World Health Organization}}` → literal）、中文作者（张三/王小明 → literal 全名）、页码 `--`→`-`；解析错误归属于对应记录。
- `ReferenceSession._import_parsed` 统一导入流程：
  - 批次 `import_batches[batchId]` 持久化报告：`format/sourceName/profile/recordCount/importedCount/duplicateCount/invalidCount/importedEntryIds/duplicates/invalid/warnings/parseErrorCount`；每个导入条目的 `source` 记录 `batchId/format/sourceName/recordIndex/recordKey/recordSha256`，可追溯到来源批次与记录索引/键/原文散列。
  - 非法记录（缺题名/非法年份/缺作者/解析错误）逐条进入 `invalid` 列表（含 recordIndex/recordKey/title/year/errors/rawSha256），不静默丢弃；有效记录继续导入。
  - 重复检测键：DOI（大小写/前缀归一）、PMID、ISBN、`title-year-author`（归一题名+年份+第一作者）；匹配已有条目或同批已导入条目时进入 `duplicates` 列表（含 matchedEntryIds/matchKeys/recordIndex/action），默认 `on_duplicate="skip"` 显式报告并跳过；`on_duplicate="import"` 可显式导入并标 `duplicateOf`（供 J03 重复夹具构造）。

### 2.3 J02 正文引用、样式与 MOD-F 真实缺口

- **MOD-F 真实缺口（已报告，未修改 MOD-F）**：`DocumentSession` 没有原生引文域/引文锚点模型，也没有段落内文本范围替换 API。本卡按工单允许的有限降级方案实现 `CitationPort`：
  - 通过 MOD-F 公开 `insert_paragraph(text, style="Normal", after_block_id=...)` 把引文作为**可撤销的引文展示段落**插入文档（正文插入位置由 `after_block_id` 或文档 `cursor` 决定，均在文档会话中）；锚点映射（`citationId/entryId/page/pageLabel/position/number/blockId/displayText/yearLabel/suffix`）与书目展示由 `CitationPort` 托管，不伪称 MOD-F 原生字段。
  - 重排/样式切换时，`CitationPort` 通过公开 `paragraph_order()` 读取当前块顺序，仅对需要更新的引文展示段落调用公开 `delete_block` + `insert_paragraph` 替换文本；正文段落、批注、页眉、其他块保持不变，文档块总数不变。端口通过注入对象调用公共方法，不导入 `editors/document`、不访问私有属性。
  - 快照重开：MOD-F 文档快照 + `ReferenceSession` 快照 + `CitationPort` 快照分别恢复，锚点 blockId 与文档块 ID 保持一致；重开后显示/书目/双向定位/再次切换样式均可复验。限制：若调用方绕过端口直接撤销文档中的引文段落，端口锚点不会自动回滚（已登记）。
- 样式（`styles.py`，纯函数、不修改条目）：
  - `numeric`：按文档首次出现顺序编号 `[n]`；带页码 `[n, p. 5]` / `[n, pp. 5-7]`；书目按编号升序 `[1] Authors (Year). Title. Venue. https://doi.org/...`；多条引文/重排后编号与书目顺序更新。
  - `author-year`：`(Family, YEAR)` / `(Family & Other, YEAR)` / `(Family et al., YEAR)`，页码 `, p. N` / `, pp. N-M`；同一第一作者+年份按题名/entryId 排序加 `a/b/...` 后缀（`yearLabel` 如 `2020a`），书目按第一作者/年份/题名/entryId 排序，使用相同后缀；不同作者同年或同作者不同年不加后缀。
  - 页码规则：`normalize_page_locator` 统一 `p. N` / `pp. N-M`（接受 `5`、`p. 5`、`5-7`、`5--7`、`5–7`、`12, 14`、`Section 2` 等）。
  - 隔离验证：`set_citation_style` 只重排引文展示段落与书目；`ReferenceSession` 快照（条目元数据/附件/分类/标签/别名/导入批次）逐字节不变，文档批注/页眉/正文不变，合成 sandbox 附件文件散列不变，只有引文段落块被替换。
- `locate_citation` 返回正文锚点、请求/解析条目（含别名重定向）、条目元数据、附件列表、书目项；`locate_entry` 返回条目/附件/tags/collectionIds 与引用该条目的全部正文锚点及书目项，形成正文↔条目↔附件↔书目双向定位。

### 2.4 J03 合并重复与可逆重定向

- `find_duplicates` 按 DOI/PMID/ISBN/`title-year-author` 键分组报告重复候选（显式 groups/matchKeys）。
- `merge_entries(primary_id, duplicate_id)`：校验两活动条目/不同 ID；重复条目从活动表移除并建立 `aliases[duplicate_id] = primary_id`（支持链式解析/防环）；主条目缺失字段从重复条目补全并记录 `filledFields`，标识符冲突保留主值并记录 `identifierConflicts`（不静默丢失）；合并 keywords/tags；重复条目的全部附件转挂主条目（保留 attachmentId/label/filename/mediaType/sizeBytes/sha256/sandboxRef/metadata，记录 `mergedFromEntryId`），不删附件；分类成员把 duplicate 映射为 primary 并去重；写入 `merge_log`。
- 旧引文重定向：`CitationPort.locate_citation`/`locate_entry` 动态调用 `ReferenceSession.resolve_entry_id`，旧引文 `entryId` 保持原 ID、`resolvedEntryId` 指向主条目、`redirected=true`；`refresh_citations` 只重排显示/书目（numeric 编号合并、author-year 同年消歧后缀变化）。
- `undo` 精确恢复合并前快照（两条条目、空 aliases、各自附件归属与 `mergedFromEntryId` 移除、分类成员含两条、tags、无 merge_log、主条目缺失字段恢复为空）；`redo` 重新应用。两配置档分别验证 numeric/author-year 下的重定向/后缀变化/撤销/重做。

### 2.5 外部未验与能力差异

- `profiles.py` 声明 11 条能力差异：supported 7（RIS/BibTeX 导入、分组/标签、附件引用、样式、合并/撤销、S4 路径）、limited_degradation 1（CitationPort 文档引文锚点因 MOD-F 缺口）、unsupported 2（PDF 批注/笔记 J05；EndNote/Zotero 原生库迁移/Word 引文域）、unverified_external 1（真实桌面软件重开/插件/云同步）。
- `unverified_external_report()` 两配置均 `verified=false`，策略：不启动 EndNote/Zotero/Office/WPS/GUI，不读写用户文献库/附件/配置，无网络；列出各自原生格式（`.enl/.enlp/.sqlite`、`zotero.sqlite`/storage 等）与补验条件（主人批准的可见窗口/隔离副本桌面环境）。本卡未下载/安装/启动任何此类软件，未读取用户真实文献库/附件/配置。

## 3. 影响对象、兼容、未验与回退

- 新增：`editors/references/`（10 文件）、`tests/references/`（薄入口+README）、`tools/references/run_references_tests.py`、`docs/workstation/evidence/MOD-J/MOD-J-build-01/`；修改：`docs/workstation/tasks.json`（MOD-J 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 兼容：不改冻结 `contracts/`（56 文件 0 差异）与既有 core/shell/hosts/editors/adapters/workers/旧证据/正式应用/夹具；`references.library.v1` 与 `references.citation_port.v1` 为内部初始 schema，后续 J04–J08/原生迁移扩展时增量演进并补测试；错误统一 PACT 1.0.0 `ErrorResponse`。
- 未验：真实 EndNote/Zotero 桌面软件打开/导入/导出、原生库 `.enl/.enlp/.sqlite`/`zotero.sqlite`、Word 插件引文域、PDF 附件批注（J05）、云同步/登录、完整 S4 组版/图表更新、J04 之外高级检索/跨设备冲突（J06–J08）、Windows/Linux、并发与性能门槛；MOD-F 无原生引文锚点/文本范围替换仍为既有缺口，当前以 CitationPort 有限降级并显式登记。
- 回退：删除新增 `editors/references/`、`tests/references/`、`tools/references/`、`docs/workstation/evidence/MOD-J/`；恢复 `tasks.json` MOD-J 为 TODO（owner=`""`、evidence=[]、blocker=`""`、reviewer=`""`、resume 还原「先建立重复条目夹具与文档锚点」），删除 HANDOFF 顶部 MOD-J 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响 M1 与既有验收。
- 升级/补验触发：主人给可见窗口/后续阶段批准隔离副本实机核对时另建证据卡分别补 EndNote/Zotero 桌面重开/插件/原生库取证；若后续批准修改 MOD-F 增加原生引文锚点/文本范围替换，替换 CitationPort 的展示段落有限降级并补旧消费者回归。
