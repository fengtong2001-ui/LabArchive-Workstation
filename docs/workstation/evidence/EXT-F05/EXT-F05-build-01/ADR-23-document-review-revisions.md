# ADR-23　Word 批注回复、作者范围与修订接受拒绝（EXT-F05）

- 工单：EXT-F05「Word 批注回复、作者范围与修订接受拒绝（F05 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-F05-build-01，2026-12-17）
- 范围：`editors/document`（新增 `review.py`；最小修改 `session.py`/`README.md`）；`layout.py`/`sections.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/doc_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、旧测试断言、20 个守卫 runner 均未改。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

MOD-F 文档编辑器的旧批注仅支持 `add_comment(target_block_id, text, author, initials)` 的段落级单条批注：`doc.comments` 为 `{commentId, author, initials, text, targetBlockId}` 列表、区块 `commentRefs` 记录引用、DOCX 适配器写出单一平面 `word/comments.xml`。无范围偏移、作者长度约束、回复线程、修订追踪/接受拒绝。GAP-01 子卡 `GAP-EXT-word-F05-macos-arm64` 要求“添加批注，开启修订，接受再撤销；作者、范围、回复与修订不串段”。本卡在纯标准库、无头、无真实 Word/WPS/GUI 条件下增量实现可验证逻辑模型、可选审阅快照、撤销/重做兼容与能力差异报告。

## 2. 关键决定

### D1. 可选审阅状态与旧形状兼容

- 旧 `add_comment(target_block_id, text, author="审阅者", initials="R", comment_id=None)` 保持旧结果 `{commentId,targetBlockId}`、`doc.comments` 4 键字典、区块 `commentRefs`、旧快照 14 键精确形状与旧 DOCX `comments.xml`；校验文本/作者/缩写非空与长度上限（合法旧用法无变化），未知 block 返回 `not_found/block_not_found`，错误原子。
- 新 F05 范围批注/回复/追踪/作者/修订/接受拒绝保存在 `session.review`（`None` 表示未使用 F05）；首次使用任意 F05 写操作才建立 `{"schema":"doc.review.v1","trackChanges":bool,"reviewAuthor":str,"comments":[...],"replies":[...],"revisions":[...],"commentOrder":[...]}`。`to_snapshot()` 仅当 `review is not None` 时追加可选 `review` 键；旧文档（无论有无 `sections`）快照形状不变。
- 新范围批注**不**加入 `doc.comments`、不写入 `block.commentRefs`；`list_comments/get_comment/comment_thread` 把旧批注与范围批注按 `commentOrder` 合并为统一只读视图。`export_snapshot()` 继续只输出 `self.comments` 旧批注列表、不输出 `review`；范围批注/回复/修订均不进入 DOCX（`adapters/doc_formats` 未改），满足旧 DOCX 兼容并明确限制。

### D2. 精确范围批注与作者/Unicode

- API：`add_comment_range(block_id, start, end, text, author="审阅者", initials="R", comment_id=None)` 或 `add_comment(..., block_id=..., start=..., end=...)`；`add_comment` 同时给 `target_block_id` 与不同 `block_id`、只给 start/end 之一均拒绝 `invalid_comment_target`/`invalid_comment_range`。
- 范围仅允许同一 paragraph 块；`start/end` 为非布尔整数且 `0 <= start < end <= len(paragraph_plain_text)`，偏移单位是 Python Unicode 码点（中文/emoji/阿拉伯文等各按码点计）；创建时记录 `selectedText = text[start:end]`。未知块 `not_found/block_not_found`；非段落块 `validation_failed/invalid_comment_anchor`；越界/反序/零长/负值/非整数/bool `invalid_comment_range`。
- 文本/作者/缩写：`text` 非空字符串且 `strip()` 后 `<=2000` 字符；`author` 非空字符串 `<=80`；`initials` 非空字符串 `<=16`；空/非字符串/超长分别返回 `empty_comment_text|invalid_comment_text|comment_text_too_long`、`empty_author|invalid_author|author_too_long`、`empty_initials|invalid_initials|initials_too_long`；范围批注存储规范化（去首尾空白）作者/缩写/文本；旧 `add_comment` 存储原合法字符串值以精确兼容旧形状。重复 `commentId`（含与已有范围批注/旧批注/回复 ID 冲突）返 `duplicate_comment_id`。
- 查询：`get_comment(comment_id)` 返回根批注视图与 `replies`；`list_comments(block_id=None)` 按 `commentOrder` 返回所有根批注视图（可按锚定块过滤），含 `commentId/author/initials/text/status/anchor/range/blockId/targetBlockId/start/end/selectedText/currentText/stale/orphaned/replies/replyCount`；`comment_thread(comment_id)` 支持根或回复 ID 并解析到根，返回 `rootCommentId/comment/replies/replyCount/threadSize`。只读查询不改变状态/版本，全部为可 JSON 序列化纯对象。
- 锚定规则（“不串段”）：范围批注偏移**不可变**且始终绑定创建时 `blockId`，不会自动移动到其它段；编辑其它段完全不影响本批注；编辑同段前后文本后按当前段落文本 `text[start:end]` 重算 `currentText`，若与 `selectedText` 不同或越界则 `stale=true`（不静默平移重指向）。`delete_block` 删除锚定块时，旧批注按既有 F01_09 行为从 `doc.comments` 移除并清 `commentRefs`（撤销恢复）；新范围批注保留记录、`orphaned=true`/`stale=true`/`currentText=""`，绝不改挂到其它段；撤销删除块后自动恢复非 orphan。`status` 固定 `"open"`，批注解决/删除生命周期不实现，列入 `limited_degradation`。

### D3. 回复线程

- `reply_to_comment(comment_id, text, author="审阅者", initials="R", reply_id=None)` 支持旧批注、范围批注与已有回复（对回复再回复）：若目标是回复，则 `rootCommentId=该回复.rootCommentId`、`parentCommentId=该回复.replyId`；若目标是根批注，则两者均为根 ID。回复扁平存放在 `review.replies` 列表，追加顺序即线程顺序（视图 `sequence` 1 起），不同根线程互不混入。
- 回复记录固定键 `{replyId,rootCommentId,parentCommentId,author,initials,text}`；`replyId` 默认稳定 `rpN`，可显式自定义但必须非空字符串、不与任何回复/批注 ID 冲突（`duplicate_reply_id`/`invalid_reply_id`），未知目标 `not_found/comment_not_found`；回复文本/作者/缩写与批注同限（`empty_reply_text/invalid_reply_text/reply_text_too_long` 等）。所有错误原子。

### D4. 修订追踪（插入/删除/替换）

- API：`enable_track_changes(enabled=True, author=None)`（`enabled` 必须 bool，否则 `invalid_track_changes_flag`；可选同时设置合法作者）、`set_review_author(author)`、`get_track_changes()`（返回 `trackChanges/reviewAuthor/pendingRevisionCount/totalRevisionCount/reviewUsed`）。`enable_track_changes(False)` 在尚未使用 F05 时 noChange 且不创建 `review` 键；开启/关闭追踪、设置作者均进入既有撤销/重做栈。
- 修订记录固定键 `{revisionId,author,type,blockId,start,end,text,status}`：`revisionId` 稳定 `revN`；`author` 为操作时 `reviewAuthor`（多作者可 `set_review_author` 切换，旧记录保留原作者）；`type ∈ {"insert","delete"}`；`blockId` 为段落块；`start/end` 是当前可见文本中的码点范围且 `end-start == len(text)`；`status ∈ {"pending","accepted","rejected"}`。
- 文本编辑与可见语义（文档明确约定）：
  - `insert_text_at(block_id, offset, text)` 与既有光标 `insert_text(text)`：立即把插入串写入可见文本；开启追踪时生成 pending `insert` 修订 `[offset, offset+len(text)]`，`text=插入串`。`insert_text_at` 拒绝空串/非字符串/非法偏移/非段落/字段段落；`insert_text` 保持旧无 review 文档原代码路径/结果形状。
  - `delete_text(block_id, start, end)`：开启追踪时生成 pending `delete` 修订，**可见文本保持不变**（本模型不模拟删除线渲染，删除文本在可见文本中保留至接受）；关闭追踪时立即移除可见文本且不生成修订。
  - `replace_text(block_id, start, end, text)`：开启追踪时等价于对旧范围生成 pending `delete` 修订 + 在旧范围前插入 `text` 并生成 pending `insert` 修订；可见文本 = `前缀+新文本+旧文本+后缀`（不接受任何修订时原文仍在，两种都接受得到 `前缀+新文本+后缀`，都拒绝恢复原文）；`text=""` 仅生成删除修订；关闭追踪时直接替换为 `前缀+text+后缀` 且不生成修订。
  - 任意同段文本编辑（追踪或未追踪）先检查与 pending 修订的重叠：编辑区间 `[s,e)` 与 pending `[rs,re)` 有交集（`rs < e and re > s`）拒绝 `revision_overlap`；零长插入点严格位于 pending 内部（`rs < s < re`）亦拒绝；边界（恰在 `rs` 前/`re` 后/相邻）允许。通过后按长度差确定平移 pending 修订：`re <= start` 不变、`rs >= end` 平移 `new_len-(end-start)`；不同段修订互不影响。字段段落编辑拒绝 `field_paragraph_not_editable`；`split_paragraph`/`delete_block` 在块有 pending 修订时拒绝 `revision_conflict`（整段结构操作不追踪）；`insert_paragraph` 不生成修订。
- 所有错误由 `ReviewError` 经 `_perform_change` 转 PACT 1.0.0 `ErrorResponse` 并整态回滚（blocks/review/comments/fields/header/f04、版本/撤销栈不变）。`_state`/`_restore` 包含 `review`，故所有审阅变更可撤销/重做。

### D5. 接受/拒绝与“接受再撤销”

- `accept_revision(id)`：insert → 仅把状态置 `accepted`（文本已是可见状态）；delete → 校验 pending 范围仍与可见文本匹配后从段落移除该范围（同时按 D4 规则平移其它 pending 修订），状态置 `accepted`。
- `reject_revision(id)`：insert → 从可见文本移除插入串（同时平移其它 pending 修订），状态置 `rejected`；delete → 文本不变，状态置 `rejected`。
- 已解决修订保留在 `review.revisions` 中可查询；再次处理返回 `validation_failed/revision_already_resolved`；未知/非法 ID 返回 `not_found/revision_not_found` / `validation_failed/invalid_revision_id`；若 pending 范围不再匹配可见文本或块缺失返回 `validation_failed/revision_corrupt` / `revision_block_missing`，全部原子。
- `accept_all_revisions()`/`reject_all_revisions()`：收集全部 pending，按 `(block 在 blocks 中顺序, start 降序, 原列表顺序)` 依次解析（同块降序保证删除右侧文本不影响左侧 pending 偏移）；返回 `accepted`/`rejected` ID 列表、`resolvedCount`、`pendingRevisionCount`；无 pending 返回 `noChange=true`（不创建 review）；中途任何损坏修订整操作回滚。
- 接受/拒绝是普通 `_perform_change` 事务：`undo()` 精确恢复操作前 `blocks+review+comments+fields/header/f04` 等（含 pending 状态与文本），`redo()` 再应用；测试覆盖接受单项后 undo/redo、accept_all 后 undo、reject_all 后 undo/redo。

### D6. 快照、严格校验与 DOCX 限制

- `to_snapshot()` 若 `review is not None` 追加 `review` 键；`export_snapshot()` 永不包含 `review`，继续只含旧 `comments`。`from_snapshot()` 无 `review` 时 `review=None` 并保持旧合法快照可读；含 `review` 时调用 `validate_review_snapshot` 严格校验：
  - 容器键恰为 `schema/trackChanges/reviewAuthor/comments/replies/revisions/commentOrder`，schema=`doc.review.v1`，trackChanges bool，reviewAuthor 非空 `<=80`；
  - 范围批注记录键/ID 唯一（且不与旧批注冲突）/blockId 非空/偏移整数且 `start<end`/text/author/initials/selectedText/status 合法；`commentOrder` 为无重复字符串列表且集合恰等于旧批注 ID ∪ 范围批注 ID；
  - 回复记录键/ID 唯一且不与批注冲突/root 存在/parent 为根或已有回复且 root 一致/文本作者缩写合法；
  - 修订记录键/ID 唯一/type/status/author/blockId/范围与 `len(text)` 一致；所有 pending 修订必须引用存在 paragraph 块、范围匹配当前可见文本切片、且同块 pending 范围互不重叠；
  - 非法快照抛 `ValueError` 且不修改调用方对象。重开保留范围批注/回复顺序/作者/追踪开关/作者/修订状态与文本；`_seed_counters_from_blocks` 扫描审阅 ID 继续生成不冲突的 `cN/rpN/revN`。
- DOCX 适配器未改：仍只写旧平面 `comments.xml`（仅旧 `add_comment` 批注）、单一 `header1.xml`、固定纵向 `pgSz`，无 `w:ins/w:del`/回复/范围批注部件；真实 Word/WPS 审阅窗格/重开对拍与原生修订部件往返为 `unverified_external`/`unsupported`。

### D7. 能力差异与外部未验

- `f05_capability_report()`：profile `word-review-comments-track-changes-f05-headless`（task `EXT-F05`、catalogId `F05`、gapCardId `GAP-EXT-word-F05-macos-arm64`、`notRealDesktopAcceptance=true`）；9 项 summary `supported=5`（单段范围批注/作者 Unicode、回复线程、追踪插入/删除/替换、接受拒绝全部与撤销重做、可选审阅快照/旧形状）、`limited_degradation=1`（仅单段纯文本码点范围、无跨块/富格式、无批注解决/删除生命周期、追踪删除保持可见且无删除线、结构级段落操作不追踪、锚点不可变可能 stale/orphan、旧 DOCX 忽略审阅新数据）、`unsupported=1`（原生 Word/WPS 批注线程/修订部件写盘与审阅窗格 GUI）、`unverified_external=2`（真实 Word/WPS 重开批注/回复/修订/接受拒绝对拍；真实审阅窗格/GUI/作者元数据/目视验收）。
- `f05_unverified_external_report()`：`verified=false`，8 个外部/原生 features 全 false，声明未下载/安装/启动 Word/WPS/LibreOffice/GUI 或读写真实文档/配置。

### D8. 守卫与边界

- 仅修改既有允许文件 `editors/document/{README.md,session.py}`（2 个），新增 `editors/document/review.py`、`tests/ext_f05`、`tools/ext_f05`；未改 `layout.py`/`sections.py`/`envelope.py`/`imaging.py`/`__init__.py`/`adapters/doc_formats` 或任何守卫 runner。修改前捕获 `00-pre-state.json`：protectedTree 1591 个其余受保护旧文件（排除任务文档、新证据、2 个允许文档文件）、allowedScopeOriginalHashes 2 原散列、authorizedRegressionGuardOriginalHashes 空、参考夹具 7、contracts 56、catalog SHA `0ece6bac…`/104 行、F05 子卡、43 任务/DONE 38/TODO 5/current=EXT-F05、新路径 existenceBefore false。既有 20 个 F04 守卫的 `ext_f04_scope` 仍覆盖 `editors/document/{README.md,session.py}` 实际变更，故无需修改任何守卫。

## 3. 备选方案与否决理由

1. **把范围批注/回复塞入旧 `doc.comments` 或修改旧批注结构**：否决。会破坏 Q06/ST01 旧形状断言与旧 DOCX `comments.xml` 行为；采用独立可选 `review` 状态并按 `commentOrder` 合并只读视图。
2. **追踪删除立即从可见文本移除**：可选但改用“删除文本保留可见、接受时才移除”（类似 Word All Markup，无删除线标记）。这样删除修订范围始终是真实可见切片，后续编辑偏移调整与 reject/accept 校验更简单可验证；README/ADR 明确该展示规则。
3. **对批注范围也做偏移自动平移**：否决。批注锚点不可变 + `currentText/stale/orphaned` 规则更简单、可审计，且绝不跨段；修订范围因接受/拒绝必须准确所以做确定性平移。
4. **`split_paragraph`/`delete_block` 自动携带/迁移修订**：否决。跨块重映射复杂且易错；对含 pending 修订的块显式 `revision_conflict` 原子拒绝，结构级操作不追踪，列入限制。
5. **改 DOCX 适配器写 `w:ins/w:del` 或 comments 回复关联**：否决。超出允许范围且无真实 Word 往返对拍；保持适配器不变，旧平面 comments 兼容，新增审阅数据不写 DOCX 并在能力/外部报告如实标注未验。

## 4. 后果与限制

- 正面：纯标准库确定性、JSON 安全、旧批注/快照/DOCX/撤销完全兼容；范围/线程/多作者/多段严格隔离；所有错误 PACT 1.0.0 `ErrorResponse` 原子回滚；接受后 undo/redo 精确恢复。
- 限制：见 D7（单段纯文本码点、无富格式/跨块/表格范围、无批注解决/删除、无删除线渲染、无结构级修订、无格式/移动修订、旧 DOCX 不写新审阅数据、真实 Word/WPS 未验）。
- 回退：删除 `editors/document/review.py`、`tests/ext_f05/`、`tools/ext_f05/`、`docs/workstation/evidence/EXT-F05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/document/{README.md,session.py}`；恢复 `tasks.json` EXT-F05 字段与 `HANDOFF.md` 顶部条目并运行 `check.py --sync`。守卫未改无需回退。
