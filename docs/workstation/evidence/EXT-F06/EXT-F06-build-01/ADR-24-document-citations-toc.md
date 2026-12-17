# ADR-24　Word 引文、图注、目录与交叉引用（EXT-F06）

- 工单：EXT-F06「Word 引文、图注、目录与交叉引用（F06 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F06-build-01，2026-12-17）
- 范围：`editors/document`（新增 `outline.py`；最小修改 `session.py`/`README.md`）；`layout.py`/`sections.py`/`review.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、旧测试断言、25 个守卫 runner 均未改。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

MOD-F 已有图/表题注与书签（`图 N`/`表 N`、`fig_N`/`tbl_N`）、F04 分节与节感知 `page_plan()`（`sections.py`）、F05 审阅范围批注/回复/修订（`review.py`），但无引文库/文内引文/参考文献表，无交叉引用自动更新，无自动目录（TOC），也没有块移动 API。GAP-01 子卡 `GAP-EXT-word-F06-macos-arm64` 要求“插引文、图注、目录及交叉引用；移动段落后编号和参考文献可同步更新”。本卡在纯标准库、无头、无真实 Word/WPS/GUI 条件下增量实现确定性块移动与引用/目录同步模型、严格可选 `documentRefs` 快照、撤销/重做兼容与能力差异报告。

## 2. 关键决定

### D1. 可选 F06 状态与旧兼容

- 内部 `self.f06`（`None` 表示未使用 F06）；首次任意 F06 写操作建立 `{"schema":"doc.refs.v1","items":[],"citations":[],"crossRefs":[],"tocs":[],"bibliographies":[]}`。`to_snapshot()` 仅当 `f06 is not None` 时追加可选键 `"documentRefs"`（注意内部字段名与快照键名：snapshot 用 `documentRefs`）；旧无 F06 文档快照精确保持 14 键，或叠加 F04 `sections`/F05 `review` 而不出现 `documentRefs`。`export_snapshot()` 永不包含 `documentRefs`。
- `export_snapshot()`/未改 DOCX 适配器把 F06 渲染后的文本当作普通纯文本段落导出（TOC/文献表/引文/交叉引用显示文本都是普通 text runs），不写 Word 引文域/TOC 域/REF/PAGEREF/SEQ 域；旧 `comments.xml`/单 `header1.xml` 行为保持。范围批注/回复/修订仍不进 DOCX。

### D2. 确定性块移动 `move_block`

- API：`move_block(block_id, after_block_id=None, before_block_id=None, index=None)`；三者必须恰给一个（否则 `validation_failed/invalid_move_target`）。未知 block/目标 `not_found/block_not_found`；`after_block_id`/`before_block_id` 指向自身拒绝 `invalid_block_move`；`section_break` 块不可移动 `section_break_move_unsupported`；`index` 为 0..（移除自身后剩余块数）的非 bool 整数；同位置移动 `noChange=true`；移动后若首块为 `section_break` 拒绝 `section_break_at_start`。
- 移动仅重排 `self.blocks` 中块对象，**块 ID/内容/书签/字段 `paragraphId`/F05 批注 `targetBlockId` 与范围锚点 `blockId`/修订 `blockId`/F04 节符位置均稳定**；跨节符移动会自然改变节归属，F04 `page_plan()` 按新块顺序重算节 blockIds/方向/页码。移动后 `_renumber_captions()` 按新顺序重算图/表 `figureNumber`/`tableNumber`、自动书签 `fig_N`/`tbl_N` 与题注文本（显式书签保留），`_sync_f06_state()` 随后更新所有引文/参考文献/交叉引用/TOC。
- 由于 `_perform_change` 在每次成功 mutate 后调用 `_sync_f06_state()`，所有移动/插入/删除/文本编辑/样式变化/审阅接受拒绝/刷新字段操作都会自动同步 F06（无 F06 时该调用立即返回，旧行为不变）；同步异常（如引用锚点冲突或 F05 pending 修订重叠）使整个操作原子回滚。

### D3. 引文条目与文内引文

- `set_citation_items(items)` 替换引文库：条目可为 `{"key"| "id", "authors":[...], "year": int, "title": str, "journal"| "container": str}`；`key/id` 同时给且不一致、`journal/container` 冲突、未知字段、非对象/非列表拒绝 `validation_failed/invalid_citation_item`；key 非空去空白、不含空白、≤64（`invalid_citation_key`/`citation_key_too_long`）；authors 非空列表、每个非空去空白≤80（`invalid_citation_item`/`author_too_long`）；year 非 bool 整数 1..9999；title 非空去空白≤300（`citation_title_too_long`）；journal 可选字符串≤200（`journal_too_long`）。重复 key 拒绝 `duplicate_citation_key`。已有引文使用的 key 不允许删除（`citation_key_in_use`）；未引用条目可增删改，修改后所有引文/文献表自动更新。`list_citation_items()` 查询。
- `insert_citation(block_id, offset, keys, style="numeric", citation_id=None)`：锚定单段落纯文本码点偏移；偏移非 bool 整数 0..段落长度（`invalid_reference_offset`）；锚点不能是字段段落（`field_paragraph_not_editable`）或 TOC/文献表管理块（`reference_managed_block`）；`keys` 非空列表、≤32、每个 key 已注册、同条不重复（`invalid_citation_keys`/`invalid_citation_key`/`citation_key_not_found`/`duplicate_citation_key`）；style 仅 `"numeric"`/`"author-year"`（`invalid_citation_style`）；稳定 `citN` 或自定义唯一 ID（`duplicate_citation_id`/`invalid_citation_id`）。
- 序列化记录 `{citationId,keys,style,blockId,start,end,displayText}`；显示文本更新由同步完成：
  - 数字编号：按引文块在文档中的顺序、再按段内 `start`（同一起点按创建顺序）扫描所有引文，按 key 首次出现顺序编号 1..N（跨 numeric/author-year 引文统一编号）；同一引文 keys 可多个，numeric 显示排序后的数字 `"[1,2]"`；重复 key 共享编号。
  - author-year：按 key 传入顺序用 `"; "` 连接 `"(...)"`；单作者用姓（逗号前部分，无逗号多词取末词，中文整名）；双作者 `A & B`；≥3 作者 `A et al.`；每条 `作者, 年份`，同作者多年份逐 key 重复 `(Smith, 2024; Smith, 2020)`。
- `delete_citation(citation_id)` 从段落删除锚文本、移除记录、平移同段其他锚点并重新编号；`set_citation_style` 切换样式并同步；`list_citations()`/`get_citation()` 查询纯 JSON。

### D4. 参考文献表

- `insert_bibliography(after_block_id=None, before_block_id=None, title="参考文献", style="numeric", bib_id=None)` 在指定位置新建普通 Normal 段落块并登记 `{bibId,blockId,title,style,entries,displayText}`；支持多个文献表（各自风格可不同；`bibN`/自定义唯一 ID，重复 `duplicate_bibliography_id`）。标题允许空字符串，去空白≤200（`invalid_title`）。
- 同步仅纳入**被引条目**（未引用条目不出现）。numeric：按首次引文出现顺序编号 `[1]..[N]`，每条文本 `"[n] Authors (Year). Title. Journal."`（无 journal 省略期刊段）；author-year：条目按（第一作者姓 casefold、作者数/姓名列表、年份、标题 casefold、key）排序，`number=None`，文本 `Authors (Year). Title. Journal.`（多作者用 `"; "` 连接全名）。`displayText` 为可选标题行 + 每条 `text` 以 `\n` 连接，并写入文献表段落文本。`delete_block` 删除文献表块或同步清理记录；`list_bibliographies()`/`get_bibliography()`/`delete_bibliography()`。

### D5. 交叉引用

- `insert_cross_reference(block_id, offset, target, kind="number", reference_id=None)`：锚点校验同引文（单段码点偏移、非字段/非管理块、偏移严格位于已有 F06 锚点内部拒绝 `reference_anchor_conflict`，锚点边界允许）；`target` 为非空字符串，优先按块 ID 解析，否则按书签解析（`resolve_target_block`），解析后保存 `targetBlockId` 与 `targetRef`；未知 `not_found/reference_target_not_found`；目标必须为 image/table 块或 `Heading1/2/3` 段落（否则 `invalid_cross_reference_target`）；不能引用自身锚点段落（`cross_reference_self`）；`kind ∈ {"number","text","page","full"}`（`invalid_cross_reference_kind`）；`reference_id` 为空/重复返回 `invalid_reference_id`/`duplicate_reference_id`；记录 `{refId,blockId,start,end,targetBlockId,targetRef,kind,displayText,broken}`。
- 显示规则：image/table：`number` = `图 N`/`表 N`（按当前 `figureNumber`/`tableNumber`），`text` = `captionTitle`，`full` = `number + " " + text`；heading 段落：按文档顺序维护计数器（Heading1 `第 N 章`；Heading2 `第 N.M 节`；Heading3 `第 N.M.K 节`；缺失层级按 1 起），`text` = 标题纯文本，`full` = 编号 + 空格 + 标题；`page` = 目标块在 F04 `page_plan()` 的**显示页码**（由 `blockSpans.startPage` 映射到 `pages[].pageNumber`，故 restart/continue/横向节均按节感知显示页码）。目标块删除或标题样式改为非 Heading1/2/3 时 `broken=true`，显示 `"[失效交叉引用: {targetRef}]"`（不保留旧号/旧标题），不静默伪装；撤销/恢复目标后同步恢复非 broken 显示。`delete_cross_reference` 移除锚文本并平移同段其他锚点；`list_cross_references()`/`get_cross_reference()`。

### D6. 自动目录（TOC）

- `insert_toc(after_block_id=None, before_block_id=None, levels=None, title="目录", toc_id=None)` 新建 Normal 段落块并登记 `{tocId,blockId,levels,title,entries,displayText}`；`levels` 默认 `[1,2,3]`，必须是非空列表且元素仅为 int 1/2/3（非 bool；去重排序；否则 `invalid_toc_levels`）；标题可为空，去空白≤200；多个 TOC 支持，tocId 唯一（`duplicate_toc_id`/`invalid_toc_id`）；位置校验同其它插入（`block_not_found`/`invalid_block_move`）。TOC 块本身与文献表块均从标题集合排除，不递归；空文档/无匹配标题 entries 为空，`displayText` 仅为标题行（title 为空则为空串）。
- 同步扫描文档中所有非管理块的 `Heading1/Heading2/Heading3` 段落（空标题保留 entry，text="")，记录 `{level,text,blockId,bookmark,page}`，按文档顺序并按 `levels` 过滤；`page` 为该标题块的显示页码（同 D5 的 F04 节感知映射）；`displayText` = 可选标题行 + 每条 `"  "*(level-1) + text + " .... " + page` 行，写入 TOC 段落文本。TOC 文本长度变化可能影响后续分页，因此同步最多迭代 5 轮：每轮调用 `page_plan()` 重算页码 -> 更新 TOC/文献表/锚文本 -> 若不再变化则停；一般 2 轮收敛。标题移动/文本编辑/级别变化/增删/删除块/节设置变化后 TOC 条目、文本与页码自动同步；`list_tocs()`/`get_toc()`/`delete_toc()`/`update_toc()`/`update_fields()`/`update_citations()`。

### D7. 文本锚点、修订/批注/分节共存

- F06 内联锚点（citation/crossRef）按码点区间存于 `f06`，显示文本写入段落 runs（重建为单 text run，保留 block 的 style/bookmark/commentRefs/pageBreakBefore 等字段）；同一段锚点按 `start` 排序构建新文本并同步 shift 偏移，非重叠校验在快照与插入时执行。F05 文本编辑（`insert_text`/`insert_text_at`/`delete_text`/`replace_text`/修订接受拒绝）调用 `_adjust_f06_anchors_for_edit`：编辑在锚点之前平移偏移、在之后不变、严格落在锚点内部或覆盖锚点拒绝 `validation_failed/reference_anchor_conflict`；零长插入在锚点起点/终点允许（起点将锚点右移），严格内部拒绝。`split_paragraph` 遇段落含 F06 锚点拒绝 `reference_anchor_conflict`；删除块时同步清理该块上的 citation/crossRef 记录（其他块引用目标删除则按 D5 marked broken）；删除 TOC/文献表块清理管理记录。
- F06 锚点不能插入字段段落/管理块；字段段落仍可独立生成字段并在 `publish_source`/`refresh_dynamic` 后刷新 stale 显示；这两个方法在 F06 存在时也会触发 `_sync_f06_state()`，保证标题含字段时的 TOC 文本同步。F06 同步对同段 F05 pending 修订做偏移平移；若显示文本更新与 pending 修订区间重叠则原子拒绝 `revision_overlap`（操作整体回滚）。F04 `page_plan()` 保持纯确定性，F06 同步通过调用它读取 blockSpans/pages，不改 F04 数据结构或节逻辑。

### D8. 快照、严格校验与撤销

- `to_snapshot()` 可选键 `documentRefs`；`from_snapshot()` 含该键时调用 `validate_refs_snapshot(refs, blocks)`：
  - 容器键恰为 `schema/items/citations/crossRefs/tocs/bibliographies`，schema=`doc.refs.v1`；
  - items 全量规范化/唯一；citations 字段/唯一 ID/keys 均登记/style 合法/blockId 存在且为 paragraph 且非字段段落/偏移 `0<=start<end<=len(text)` 且 `text[start:end]==displayText`；
  - crossRefs 字段/唯一 ID/kind/broken bool/targetBlockId/targetRef 非空、非 broken 时目标必须存在且类型合法、broken 时目标必须不存在或非有效目标类型（标题改样式后可 broken 但块仍存在）、锚点块与切片一致；
  - 同段落所有 citation/crossRef 区间不重叠；
  - tocs 字段/唯一 ID/levels/title/entries 结构且 entry level 匹配当前 heading 样式/heading 存在/page 非负 int/显示文本同时等于块文本和 `render_toc_text(title, entries)`；
  - bibliographies 字段/唯一 ID/style/entries 字段/key 存在/numeric number 为正整数、author-year number 为 null/text 非空/显示文本同时等于块文本和 `render_bibliography_text(title, entries)`；
  - 非法抛 `ValueError` 且不修改调用方对象。重开完整保留 items/citations/crossRefs/tocs/bibliographies 及段落文本，`_seed_counters_from_blocks` 扫描 `citN/xrefN/tocN/bibN` 继续生成不冲突 ID；`_state`/`_restore` 包含 `f06`，所有 F06 操作（移动、条目、引文、文献表、交叉引用、TOC、更新字段/删除）进入既有 undo/redo，undo 精确还原 blocks+f06，redo 重放。

### D9. 能力差异与外部未验

- `f06_capability_report()`：profile `word-citations-toc-crossrefs-f06-headless`（task `EXT-F06`、catalogId `F06`、gapCardId `GAP-EXT-word-F06-macos-arm64`、`notRealDesktopAcceptance=true`）；9 项 summary `supported=5`（块移动/题注书签节归属同步；引文条目/numeric+author-year/参考文献；交叉引用目标移动/删除/页码失效；多级自动 TOC 与节感知页码；可选快照/严格校验/撤销/旧兼容）、`limited_degradation=1`（纯文本格式、单模板 TOC、管理块手工编辑会被覆盖、字段段落不可插内联锚点、跨锚点编辑拒绝、节符不可移动、自引用/循环交叉引用不解析、DOCX 仅导出扁平文本）、`unsupported=1`（原生 Word/WPS 引文/目录/交叉引用/REF/SEQ 域写盘、域缓存更新、参考文献库集成、GUI）、`unverified_external=2`（真实 Word/WPS 重开/更新域/引文样式对拍；真实 GUI/目录/引文/交叉引用版面与目视验收）。
- `f06_unverified_external_report()`：`verified=false`，8 features 全 false，声明未下载/安装/启动 Word/WPS/LibreOffice/GUI 或读写真实文档/配置。

### D10. 守卫与边界

- 仅修改既有允许文件 `editors/document/{README.md,session.py}`（2 个），新增 `editors/document/outline.py`、`tests/ext_f06`、`tools/ext_f06`；未改任何其他编辑器/适配器/workers/契约/夹具/旧证据/守卫 runner。修改前捕获 `00-pre-state.json`：protectedTree 1612 个受保护旧文件（含全部 25 个 tools 守卫 runner；排除任务文档、新证据、2 个允许文档文件）、allowedScopeOriginalHashes 2 原散列、authorizedRegressionGuardOriginalHashes 空、参考夹具 7、contracts 56、catalog SHA `0ece6bac…`/104 行、F06 子卡、44 任务/DONE 39/TODO 5/current=EXT-F06、新路径 existenceBefore false。20 个 F04 守卫的 `ext_f04_scope` 仍覆盖 2 文件实际变更，无需修改任何守卫。

## 3. 备选方案与否决理由

1. **修改 `session.comments` 或 DOCX 适配器写 Word 域**：否决。旧形状/DOCX 兼容会被破坏且超出范围；新增可选 `documentRefs` 与扁平文本导出。
2. **TOC 用独立块类型**：否决。既有 `layout.py`/DOCX 适配器对未知块类型会拒绝或仅估算；采用 Normal 段落块 + F06 管理记录，TOC/bib 文本随同步写入段落 text runs，旧分页/DOCX 天然可处理。
3. **在更新时不重算 TOC 文本对分页的影响**：否决。TOC 文本行数会改变标题页码；采用最多 5 轮 page_plan 迭代求稳定页码，并将该规则写入 ADR/README。
4. **让引用/交叉引用使用 Word 复杂域或自动字段**：否决。无头环境与未改适配器无法表达；使用确定性文本锚点与同步重写，限制如实登记。
5. **移动段落后按标题/图块重排所有引用锚点**：不需要。锚点绑定块 ID + 段内偏移；块移动不改块内文本，同时同步按新块顺序重算引文编号、交叉引用标签/页码、参考文献顺序与 TOC 条目/页码。

## 4. 后果与限制

- 正面：纯标准库确定性、JSON 安全、旧快照/评论/节/审阅/DOCX 兼容；块移动、引文、参考文献、交叉引用、TOC 在移动/编辑/删除/节设置/撤销重做中自动同步；严格校验 64 类畸形 `documentRefs` 快照；112 条错误 PACT 1.0.0 `ErrorResponse` Schema 合法且原子。
- 限制：见 D9；仅单段码点锚点、纯文本格式、无 CSL/脚注/尾注/图表目录/富格式、无 Word 域写盘/自动更新、无真实 Word/WPS 对拍；TOC/文献表段落手工编辑被同步覆盖；字段段落/管理块不支持内联锚点；`section_break` 不可移动。
- 回退：删除 `editors/document/outline.py`、`tests/ext_f06/`、`tools/ext_f06/`、`docs/workstation/evidence/EXT-F06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F06 字段与 `HANDOFF.md` 顶部条目并运行 `check.py --sync`。守卫未改无需回退。
