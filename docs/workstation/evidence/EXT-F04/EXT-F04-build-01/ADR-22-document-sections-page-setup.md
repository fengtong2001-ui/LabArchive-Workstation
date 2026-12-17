# ADR-22　Word 分节、页眉页脚、页码与横向页面（EXT-F04）

- 工单：EXT-F04「Word 分节、页眉页脚、页码与横向页面（F04 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F04-build-01，2026-12-17）
- 范围：`editors/document`（新增 `sections.py`；最小修改 `session.py`/`README.md`）；DOCX 适配器、其他编辑器/适配器、`workers/`、`contracts/`、`fixtures/`、旧证据、旧测试断言均未改。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

MOD-F 文档编辑器（`editors/document/session.py`）此前提供单一 `header`（`set_header(text, style)` → `doc.header`）、显式分页块 `page_break`、段落 `pageBreakBefore` 与基于行容量估算的 `layout()`/`page_count()`，并在 DOCX 导出中输出单一 `word/header1.xml`。GAP-01 子卡 `GAP-EXT-word-F04-macos-arm64` 要求“分节、页眉页脚、页码及横向页面”，通过条件为“重开后页序与节设置一致”。本卡在纯标准库、无头、无真实 Word/WPS/GUI 条件下增量实现可复现的逻辑模型、快照持久化与能力差异报告。

## 2. 关键决定

### D1. 分节模型与块边界（`editors/document/sections.py`）

- 有序节记录：`section-0001`、`section-0002`…（`^section-[0-9]{4,}$`）。默认单节 `section-0001`：`orientation="portrait"`、`margins={"top":72.0,"bottom":72.0,"left":72.0,"right":72.0}`、`headerText=""`、`footerText=""`、`pageNumbering={"mode":"restart","start":1,"format":"decimal"}`、`name=""`。
- 通过正文中的内部块 `{"type":"section_break","id":"sbN"}` 分隔节；`N` 个节符把文档分成 `N+1` 个连续节。旧无节符文档不创建 F04 状态，隐式投影为默认单节，保证 `layout()`/`page_count()` 与旧快照形状完全不变。
- 显式 F04 状态首次需要时（`add_section_break` 或对隐式节执行非空 `update_section`）建立 `self.f04 = {"schema":"doc.sections.v1","sections":[...]}`；后续节 ID 用已有最大值 +1，不重编号已有节（稳定 ID 优先于阅读顺序单调）。在已有节符之后/之前插入分节符时保持各节内容与属性归属正确（尤其连续分节符生成空节）。
- `add_section_break(after_block_id=None, before_block_id=None)`：两者互斥；无参追加到文末；坏 ID → `not_found/block_not_found`；空文档/文档开头/删除后会使节符落于开头 → `validation_failed/section_break_at_start`。新增后续节默认 `portrait` + `continue` 编号，旧节保持不变。
- `delete_block` 删除 `section_break` 时，把后一节合并进前一节：保留前一节属性、移除后一节记录，返回 `removedSectionId`；删除首块且下一块为节符时拒绝并原子回滚（避免节符位于文档开头）。`copy_range` 含节符时返回 `unsupported_operation/copy_complex_block`；`paste_blocks_after` 不支持节符（经既有通用错误原子回滚）。空节与连续节符合法（各产生空节的一页）。

### D2. 每节属性、校验与原子事务

`update_section(section_id, orientation=None, margins=None, header_text=None, footer_text=None, page_numbering=None, name=None, title=None, **extra)`（`name` 与 `title` 同义，同时给两者 → `validation_failed/invalid_section_name`；`configure_section` 为别名），以及 `set_section_header_footer`、`set_section_orientation`、`set_section_margins`、`set_page_numbering`/`set_section_page_numbering`。规范：

- `orientation`：严格 `"portrait"` 或 `"landscape"`，否则 `validation_failed/invalid_orientation`。
- `margins`：对象，仅允许 `top/bottom/left/right`，值为有限非布尔数值 `0..1000`（部分更新与当前值合并；未知键/负数/超界/NaN/Inf/bool/缺失值拒绝 → `invalid_margins`）。
- `headerText`/`footerText`：字符串、长度 `<=256`（Unicode 码点计数），否则 `invalid_header_footer` / `header_footer_too_long`；模板校验见 D3。
- `pageNumbering`：对象，仅允许 `mode`/`start`/`format`；`mode ∈ {"restart","continue"}`；`format` 仅 `"decimal"`；`restart` 需要正整数 `start`（非 bool、非 float），`continue` 禁止非空 `start`。`normalize_page_numbering` 支持部分更新/继承当前节值；错误 reason 为 `invalid_page_numbering` / `invalid_page_number_format`。
- `name`/`title`：字符串，`strip()` 后 `<=80` 字符；非字符串/超长 → `invalid_section_name` / `section_name_too_long`。
- 未知字段 → `validation_failed/unknown_section_field`；未知节 → `not_found/section_not_found`。无变化或同值更新返回 `noChange=True`、`changedFields=[]`、不递增版本。
- 所有变更走既有 `_perform_change`：状态包含 `f04`；校验在变更前或 `SectionsError`/`ValueError` 在 `_perform_change` 内被捕获并恢复 `_state()`（styles/blocks/fields/comments/header/f04）；版本计数器、撤销栈、快照保持不变。成功变更递增 `rN` 并入撤销/重做栈。错误信封为 PACT 1.0.0 `ErrorResponse`，`SectionsError.details` 经 `_detail_safe` 递归规范化，保证 NaN/Inf 等非有限值不进入 JSON details。

### D3. 页眉/页脚模板与占位符

- 模板扫描器逐个字符解析：`{{` → 字面量 `{`，`}}` → 字面量 `}`；`{name}` 中 `name ∈ {"page","pages","sectionPage","sectionPages"}`；未知名称、未闭合 `{`、孤立 `}` → `validation_failed/invalid_header_footer_placeholder`（details 含支持的占位符列表）。解析在写入前执行，失败原子。
- 渲染语义（`render_template`）：
  - `{page}`：当前页的节内显示页码（`pageNumber`，受 restart/continue 影响）；
  - `{pages}`：全文档总页数（跨节合计，不受页码重启影响）；
  - `{sectionPage}`：当前节内页序号（1 起）；
  - `{sectionPages}`：当前节总页数。
- 页眉页脚仅保存在节记录/`page_plan()` 渲染结果，不进入正文 `blocks`、`paragraph_order`、`paragraph_texts` 或 `page_plan.bodyBlockCount`。

### D4. 节感知分页与横向页面（`build_page_plan`）

- 按节符把正文块划分为每节连续块序列；每节独立调用**未修改**的 `layout.compute_layout`，因此保留既有段落行数（CJK 宽 2）、`keepWithNext`、`pageBreakBefore`、表格行切分与表头重复规则。
- 方向容量规则（内部逻辑模型明确约定）：`portrait` 使用 `(pageUnits, pageCapacity)`；`landscape` 使用 `unitsPerLine = 2×pageUnits`、`lineCapacity = max(1, floor(pageCapacity/2))`。该规则只改变逻辑行/容量估算，不声称真实 Word 页面几何/字体度量/重排。
- 页面按节阅读顺序合并，全局字段：`pageIndex`（1 起）、`sectionId`、`sectionIndex`、`sectionPageIndex`、`sectionPageNumber`、`sectionPageCount`、`orientation`、`margins`、`pageNumber`（整数）、`displayPageNumber`（十进制字符串）、`pageNumberFormat`、渲染后 `headerText`/`footerText`、`blockIds`、`firstBlockId`/`lastBlockId`、`items`、`layout`、`isSectionFirstPage`/`isSectionLastPage`/`isDocumentFirstPage`/`isDocumentLastPage`、`pageDigest`（对不含 `pageDigest` 的页字典 canonical JSON 的 SHA-256）。
- `sections` 汇总每节 `order/name/orientation/margins/headerText/footerText/pageNumbering/unitsPerLine/lineCapacity/blockIds/blockCount/pageCount/firstPageIndex/lastPageIndex/pageNumbers/firstPageNumber/lastPageNumber`。
- `blockSpans` 保留每块 `lines/kind`，`startPage/endPage` 为全局页号并保留 `localStartPage/localEndPage`；`tableSplits` 的 `pageRows[].page` 加全局偏移并保留 `localPage`，`startPage/endPage` 全局化，附 `sectionId/sectionIndex`。`bodyBlockCount` 只统计正文块（不含节符/页眉页脚），`sectionBreakCount`/`sectionBreakIds` 记录节符数/ID。
- 顶层 `planDigest`：对不含 `planDigest` 的计划载荷（schema/pageCount/pages/sections/bodyBlockCount/sectionBreakCount/blockSpans/tableSplits/sectionBreakIds/pageMetrics）canonical JSON 的 SHA-256。
- 页码计算：按节顺序，`restart` 的首页码为 `start`；`continue` 的首页码为前一节末页码 +1（首节 `continue` 也按 1 起）；每页 `pageNumber = 首页码 + 页内偏移`，`displayPageNumber = str(pageNumber)`。空节仍计 1 页（`compute_layout` 对空块返回一页空内容），因此会参与 continue 计数。
- 旧无 F04 文档：`layout()` / `page_count()` / `page_plan()` 的 `pageCount` 一致；`layout()` 未修改，`page_count()` 仍读 `layout()`；旧快照形状不变。

### D5. 快照、重开与严格验证

- `to_snapshot()`：仅当 `self.f04 is not None` 时附加可选键 `"sections": {"schema":"doc.sections.v1","sections":[...]}`；旧文档快照键严格保持 14 个旧键（`schema/sessionId/documentId/title/version/pageUnits/pageCapacity/styles/blocks/fields/comments/header/sources/bookmarks`），`snapshot_json()` 同样无 `sections`。显式 F04 快照保留 `blocks` 中的 `section_break` 块与 `sections` 记录。
- `from_snapshot(data)`：保持既有字段/版本恢复逻辑；若含 `sections` 键，调用 `validate_sections_snapshot` 严格检查：
  - `sections` 对象键恰为 `schema`,`sections` 且 schema 正确；节列表非空、每节记录字段恰为 `sectionId/orientation/margins/headerText/footerText/pageNumbering/name`；ID 合法且唯一；orientation/margins（四键完整）/header/footer 模板与长度/pageNumbering（三键完整）/name 均合法；
  - `blocks` 为列表；每块为对象、含非空字符串 `id` 与 `type`、块 ID 不重复；节符数 +1 == 节数；首块不得为 `section_break`。
  - 若快照无 `sections` 键但 `blocks` 含 `section_break` → 拒绝。非法输入抛 `ValueError` 且不修改调用方对象（既有 classmethod 风格）。
- 重开不重算/不改写节设置；`list_sections`/`get_section`/`section_layout`/`page_plan` 的结果（含渲染页眉页脚、页码、方向、页摘要与计划摘要）与重开前逐字段一致。`undo`/`redo` 覆盖 F04 状态（含首次 `update_section` 从无 `sections` 键回到无键）。
- `export_snapshot()`（供未改动的 DOCX 适配器）保持 `doc.document.v1`，输出单一旧 `header`（首节/旧 `set_header` 同步），并把正文中的 `section_break` 映射为普通 `page_break`，不输出 `sections`；DOCX 导出仍只有单一 `word/header1.xml` 与固定纵向 `w:pgSz`，忽略多节/页脚/页码域/横向/自定义 margins，页眉占位符不渲染。

### D6. 旧 `set_header` / `doc.header` 兼容

- 旧无 F04 文档调用 `set_header(text, style)`：校验样式与模板（新增长度/占位符校验），保持 `self.header = {"text": raw_text, "style": style}` 与旧快照形状；`page_plan()` 的隐式单节 headerText 通过 `template_from_legacy` 从旧 header 文本派生，对含孤立 `{`/`}` 的旧文本按字面量转义以保持可渲染。
- 显式 F04 状态存在时：`set_header` 同步第一 `section-0001` 的 `headerText`（规范化模板）与 `self.header`；对第一节调用 `update_section(header_text=...)` 同样回写 `self.header["text"]`。其余节的页眉页脚不影响 `doc.header`。旧 DOCX 导出因此仍拿到单一页眉文本。

### D7. 能力差异与外部未验

- `f04_capability_report()`：profile `word-sections-page-setup-f04-headless`（task `EXT-F04`、catalogId `F04`、gapCardId `GAP-EXT-word-F04-macos-arm64`、`notRealDesktopAcceptance=true`）；9 项能力 summary `supported=5`（分节/节符、页眉页脚模板与占位符、页码 restart/continue 十进制、横向节逻辑分页、可选快照与旧形状兼容）、`limited_degradation=1`（无头逻辑行容量分页/仅十进制/无 DOCX 分节与页脚页码域，旧 DOCX 导出忽略 F04 并把节符降为分页）、`unsupported=1`（原生 Word/WPS 分节部件/多页眉页脚/页码域/横向写盘/GUI）、`unverified_external=2`（真实 Word/WPS 重开页序/节设置对拍；真实 GUI/标尺/打印预览/目视验收）。
- `f04_unverified_external_report()`：`verified=false`，全部 8 个外部/原生能力键为 `false`，声明未下载/安装/启动 Word/WPS/LibreOffice/GUI/打印机驱动或读写真实用户文档/配置。

### D8. 守卫透明同步（仅豁免段）

- 本卡实际修改的既有文件闭包 = 允许的 2 个文档文件 `editors/document/{README.md,session.py}` + 20 个既有守卫 runner（`tools/{demo01,demo02,demo03,events,ext_a04,ext_a05,ext_a06,ext_c04,ext_c05,ext_c06,fileio,gap,image,migrate,plots,references,slides,statistics,vector,wps}/run_*tests.py`）。在修改任何代码/守卫之前已捕获 `00-pre-state.json`：`protectedTreeFileCount=1551` 排除上述 2+20 文件；`allowedScopeOriginalHashes` 记录 2 个原散列；`authorizedRegressionGuardOriginalHashes` 记录 20 个守卫原散列。
- 每个守卫 runner 仅在其既有 B03 守卫豁免段新增 `ext_f04_scope`（精确等于该 runner prestate 与最终改动集合的交集减去已由既有 `ext_a04_scope`/`fix_docver_scope`/`fix_guard_scope`/`ext_c04_scope`/`ext_c05_scope`/`ext_a06_scope` 覆盖的部分；其中 `demo01`/`fileio` 为 `{editors/document/README.md}`，其余 16 个非特殊守卫为 `{README.md,session.py}`，`ext_a05` 覆盖 2 文档 + 18 守卫，`ext_a06` 覆盖 2 文档 + 15 守卫，`ext_c05` 覆盖 2 文档 + 17 守卫，`ext_c06` 覆盖 2 文档 + 15 守卫且 `ext_c04` 已由既有 `ext_a06_scope` 覆盖）。新增分支只收集 `ext_f04_changed` 并断言 `sorted(ext_f04_changed)==sorted(ext_f04_scope)`；既有断言 ID、数量、scope 判断、prestate/旧证据均未改。`ext_a05` 的 `other_guards_protected` 等旧字段保留，新增字段记录 F04 实际变更。
- 最终全部 20 个守卫套件复跑通过，证明受保护旧文件残余 0 差异、允许文件与守卫实际变更且旧断言未削弱。

## 3. 备选方案与否决理由

1. **每节复制一份 `layout.py` / 修改 `layout.py`**：否决。`layout.py` 为既有受保护模块且已有 47 个文档测试和多个守卫依赖；按节调用同一 `compute_layout` 并传入方向容量即可达到节隔离，无需改动。
2. **在快照总是输出 `sections` 键或改旧 `header` 形状**：否决。会破坏无 F04 旧快照精确键形与旧 DOCX/STORE 兼容；改为仅显式 F04 输出可选键。
3. **分节符改造成 `page_break` 变体或独立结构**：否决。用显式 `section_break` 块可复用正文顺序/撤销/删除/块查询，且通过 `export_snapshot` 映射到 `page_break` 保持未改 DOCX 适配器可导出；同时 `copy_range` 明确拒绝复制节符避免静默错节。
4. **插入中间分节时重编号所有后续节 ID**：否决。会使既有 `update_section(section_id)` 指向漂移；保持稳定 ID，文档顺序由块位置决定（测试明确记录连续节符场景的 ID 顺序与阅读顺序）。
5. **修改 DOCX 适配器写多节/页脚/页码域**：否决。超出文档编辑器允许范围且无真实 Word 对拍；保持适配器不变，在能力报告/外部报告如实标记忽略与未验，防止误称 F04 桌面写盘通过。
6. **用真实字体/几何/页面尺寸计算横向分页**：否决。无头环境无字体度量且会引入不可复现差异；采用明确的逻辑容量规则（横向行宽 ×2、行容量减半且至少 1）并在能力报告标为 `limited_degradation`。

## 4. 后果与限制

- 正面：纯标准库、确定性、可序列化；旧行为/快照/DOCX 兼容保持；20 守卫透明同步且可哈希审计；错误全部 PACT 1.0.0 `ErrorResponse` 且原子。
- 限制：逻辑分页非 Word 排版（字体、页边距真实几何、分栏、表格列宽、图片尺寸重排未建模）；页码仅十进制；页眉页脚仅纯文本模板占位符（无格式/多部件/奇偶页/首页不同）；分节仅下一页分节（无连续/奇偶分节）；无 DOCX 多节/页脚/页码域写盘；真实 Word/WPS 重开、GUI/标尺/打印预览/目视验收未验/未支持（`verified=false`）。
- 回退：删除 `editors/document/sections.py`、`tests/ext_f04/`、`tools/ext_f04/`、`docs/workstation/evidence/EXT-F04/`；按 `00-pre-state.json` 的 `allowedScopeOriginalHashes` 还原两个文档文件，按 `authorizedRegressionGuardOriginalHashes` 还原 20 个守卫 runner；恢复 `tasks.json` EXT-F04 字段与 `HANDOFF.md` 条目并运行 `check.py --sync`。
