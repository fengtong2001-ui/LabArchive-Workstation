# MOD-F-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-F Word 文档与字段（M2，前置 QA-01 DONE；接手时 MOD-C 复核通过）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-F-build-01）
- 范围：新增 `editors/document/`、`adapters/doc_formats/`、`tests/document/`（薄入口+README）、`tools/document/run_document_tests.py` 与本证据目录 `docs/workstation/evidence/MOD-F/MOD-F-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/`、`shell/`、`hosts/`、`editors/grid/`、`editors/prism/`、`workers/stats/`、`tools/arch/`、既有各套 tests（contracts/shell/store/links/arch/m1/grid/prism）、正式应用源码、旧证据（含 REF-01 文档基准与夹具）、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/安装依赖，未启动任何 GUI/Office 窗口。

## 1. 接手与设计

1. 复核通过后先将 MOD-C 置 DONE（reviewer 照抄「肥鱼独立复跑 tests/prism/run_tests.py：新 workdir/out-dir exit 0，50 PASS / 0 FAIL；Q01 与 PLAN/REF-01 基准在容差内一致；M1 回归 6/6、215 断言；arch 0 违规；冻结契约与既有模块核对通过」，保留 13 项证据），`current` 改 MOD-F。
2. 记录 `00-pre-state.json`：分支/HEAD、check.py、MOD-C DONE / MOD-F TODO、冻结 contracts 56 文件 0 差异、605 个受保护既有文件散列、REF-01 四个文档基准文件散列、`editors/document`/`adapters/doc_formats`/`tests/document` 起始不存在；再设 MOD-F ACTIVE（owner 我，工单 MOD-F-build-01）。
3. 读 MOD-F 卡（scope「editors/document、文档适配器」；accept「F01–F03、Q06 通过，冻结对象重开仍可读」；resume「以段落内一个可回溯字段开工」）、PLAN 第 04/06/07/08/09/10/11/12/20/26/27/28/29/30 节、PACT-01 1.0.0、STORE-01、LINK-01、SHELL-01、MOD-A/MOD-C 结构化输出、REF-01 `S1-F-document-baseline-v1.md`、`S1-report.docx` 结构（`DynField`/`FrozenField`、图注、页眉、`[[DYN ...]]`/`[[FROZEN ...]]` 标记、字段显示 `P = 0.02131164113` / `0.28786413473`）、ADR-02 DOCX 适配器限制与 ARCH-01 规则。
4. 设计：`editors/document` 只接收来自 MOD-C 的**纯 JSON** binding/source payload（不导入 editors/prism/workers，避免 ARCH editors 跨编辑器导入）；`adapters/doc_formats` 只做纯标准库 ZIP/XML 读写（不导入 editor/core）；测试在 `tools/document/` 中用 MOD-C PrismSession/StatsEngine 生成真实 r1/r2/r3 结果与图并转成 binding/source payload 注入文档；`tests/document/run_tests.py` 仅标准库薄入口，保持 ARCH-01 既有 copied-workspace 夹具与 M1 全绿，不改既有 tests。
5. 页面/分页：内部 `layout.py` 以样式/文本/表格行数/显式分页计算确定性页面；标题 `keepWithNext` 与下一段首行同页；表格跨页切分行并在新页重复表头；页首/连续分页不产生空白页。Q06 报告用 16 行表在 `page_capacity=14` 下跨第 3–4 页切分（13+3 行含表头重复），总 4 页。
6. 字段/图冻结：字段/图块记录 `sourceId/resultVersion/inputDigest`；`publish_source` 发布新来源时按版本/摘要比对将动态对象标记 stale（字段不显示旧数值、改为待刷新提示；图用占位 PNG、图注附待刷新），冻结对象不自动变化；`refresh_dynamic` 更新动态对象版本/显示/PNG；`locate_field`/`locate_graph` 返回来源 locator（`Raw!B2:B4` 等）、输入版本、摘要、方法/参数、精度。P 值显示按 REF-01 约定 11 位小数（`format(value, ".11f")`）输出 `0.02131164113`/`0.28786413473`。

## 2. 实现内容

- **`editors/document/`**：
  - `envelope.py`：PACT 兼容 `ok`/`error_response`、canonical JSON/SHA-256。
  - `imaging.py`：`render_graph_png` 纯标准库确定性 PNG（zlib/struct，96×64 RGB，按图系列均值/点/样式颜色绘制，并在右上角嵌入版本/摘要指数指纹使版本变化 PNG 变化）；`render_stale_png` 过期占位图；`extract_graph_summary` 提取系列/点/样式/均值/analysisSummary 纯 JSON 摘要；`png_info`（签名/宽高/SHA-256）。
  - `layout.py`：`compute_layout` 段落显示宽度（CJK 宽 2）/行数估算、image 7 行、表格 caption+逐行切分+新页表头重复、keepWithNext 预留、pageBreakBefore/page_break 无空白页；返回 `pageCount/pages/blockSpans/tableSplits`。
  - `session.py`：`DocumentSession` — 默认 10 种样式 + `define_style`/`style_chain`/`resolve_style`（basedOn 继承、成环拒绝并回滚）；`insert_paragraph`/`set_cursor`/`insert_text`（中文）/`split_paragraph`/`set_paragraph_style`/`insert_page_break`/`delete_block`（清理批注）/`copy_range`+`paste_blocks_after`（跨页块复制，普通段落+分页块，复杂字段/图/表显式 `unsupported_operation`）；`set_header`/`add_comment`/`insert_table`；`insert_field`/`freeze_field`/`field_display`/`locate_field`（动态/冻结、11 位小数、段落内插入、stale/pendingVersion、来源 refs/版本/摘要/方法/参数/精度）；`insert_graph`/`freeze_graph_image`/`graph_images`/`locate_graph`（图注图号/书签自动重编、PNG、动态/冻结/stale）；`publish_source`/`refresh_dynamic`；`undo`/`redo` 全文档状态（含样式/块/字段/批注/页眉）；`layout`/`page_count`/`bookmarks`/`validate_bookmarks`/`paragraph_order`/`paragraph_texts`；`to_snapshot`/`from_snapshot` 重开保留全部内容与来源；`export_snapshot` 输出适配器 `doc.document.v1`（字段文本已渲染、图片 base64、stale 用占位 PNG）；STORE-01 端口 `open_from_store`/`resume_from_store`/`persist_draft`/`commit_to_store`（JSON 快照文本，幂等回执缓存）。
  - `README.md`：行为/同版/边界。
- **`adapters/doc_formats/`**：
  - `envelope.py`；`docx_subset.py`：纯标准库 DOCX 写出/读取（ZIP 固定时间戳排序；样式/`basedOn`/字号/粗斜体/keepNext；段落/中文文本/`pageBreakBefore`/分页；书签；批注范围/引用 + comments.xml；页眉 header1.xml；表格行/单元格/表头 `tblHeader`；内联 PNG drawing + media + rels；Content_Types/rels；读取解析 styles/document/header/comments/media；未知部件放入 `preservedParts` base64 + `opaque_part_preserved` warning；`serialize_docx(..., preserved_parts=...)` 原字节写回；显式拒绝宏/修订/复杂域/脚注/尾注/嵌套表/altChunk → `unsupported_capability`；损坏包 → `invalid_request`）。
  - `__init__.py`：`capabilities()`（明确 `externalWordReopen: unverified (not installed/approved; structure/zip checks only)`）、`open_bytes(data, fmt="docx")`、`serialize_snapshot(snapshot, fmt="docx", preserved_parts=None)`；非 docx 格式 → `unsupported_format`。
  - `README.md`：接口/支持/保留/拒绝/限制。
- **`tests/document/` + `tools/document/`**：`tests/document/run_tests.py` 薄入口；`tools/document/run_document_tests.py` 44 断言（B01–B09、F01_01–09、F02_01–07、F03_01–07、Q06_01–09、ST01–ST03），使用 MOD-C `PrismSession`/`StatsEngine` 真实输出构造纯 JSON binding/source payload；冻结 `schema_validator` 校验 ErrorResponse；输出 02–07 场景 JSON。

## 3. 自测失败与修正

1. `DocumentSession._perform_change` 初稿在 `mutate` 抛 `ValueError`（样式成环检测）时未恢复状态，导致 `styles["LoopA"].basedOn` 已被改坏；改为异常时 `self._restore(before)` 后返回错误，成环拒绝且样式状态不变（F01_01 通过）。
2. `locate_field` 的 `locate` 字典缺少 `pendingVersion` 字段（`field_display` 顶层有），F02_03 断言失败；补充 `pendingVersion` 到 locate 结构。
3. DOCX 解析器首版顶层扫描条件误写 `scan[pos:4]`/`scan[pos:6]`（永远得到 `"<w:p"`/`"<w:tbl"` 而非结束字符），导致所有段落/表格被当作未知标签跳过、读取 blocks 为空；改为 `scan[pos+4:pos+5]`/`scan[pos+6:pos+7]`，并修正 `find_close` 从开标签 `>` 之后开始扫描避免嵌套深度重复计数；随后段落/表格/图片/样式/页眉/批注/书签解析正常。
4. `layout.py` 表格跨页切分首版 `page_rows` 初始为空，第一次溢出时未记录第一页行列表导致 `tableSplits` 为空；改为初始化 `page_rows=[{"page":startPage,"rows":[]}]`，溢出时追加新页条目并在新页重复表头行；Q06 表格正确记录第 3–4 页 13+3 行切分。
5. `docx_subset.serialize_docx` 首稿重复构 ZIP 时误把 BytesIO 当 ZipFile 传给 `_zip_write` 且重复构建；改为一次 `ZipFile` 构建并写入固定 `ZipInfo`。
6. 未知部件保留测试失败：`serialize_docx` 初稿把所有 `.bin` 都当宏拒绝，误拒 `word/custom/opaque.bin`；改为仅 `vbaProject`/`macros`/`.docm` 判为宏（宏显式拒绝测试仍通过），未知 `.bin` 原字节保留。
7. Q06 初版测试把表格行数写成 19（实际构造 1 表头 + 12 B + 3 C = 16 行）、冻结图题注把 `（冻结副本）` 同时写入 title 与自动后缀导致重复；修正测试期望为 16 行，并将冻结图插入 title 设为 `两组均值` 使题注为 `图 2 两组均值（冻结副本，来源 r1）`；同时修正 rels 断言为 `Target="media/imageN.png"`（关系文件相对 word/ 路径）。
8. `copy_range` 返回顶层 `blocks`（非嵌套 result）导致测试取值 KeyError；修正测试调用（接口语义明确）。
9. 证据脱敏：递归替换仓库根/临时路径/主目录为 `<REPO>`/`<TMP>`/`<HOME>`，grep 校验干净。

## 4. 最终验证结果

（详见 `09-final-check.txt`）
- `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`SUMMARY MOD-F pass=44 fail=0 contractVersion=1.0.0`。
- F01：样式链 `Normal→Heading1→Heading2→Heading3` 与成环拒绝；中文输入/光标/撤销重做/拆分；标题 keepWithNext 同页；跨页粘贴 2→3 页且撤销回 2 页；分页无空白页；删除批注块并撤销恢复。
- F02：动态 `P = 0.02131164113`（来源 MOD-C r1）→ r2 发布 stale 不显示旧值 → 刷新 `P = 0.28786413473` 版本 r2 → 撤销跳 r3 刷新回 `0.02131164113`；冻结字段恒 `P = 0.02131164113（冻结副本，来源 r1）`；快照重开及重开后源更新冻结仍可读。
- F03：动态图 `图 1 两组均值`（均值 2/5、PNG 96×64）→ 冻结副本 `图 2 两组均值（冻结副本，来源 r1）`；改源 r2 动态图 stale/刷新均值 3/5 PNG 变化，冻结图 PNG/版本/均值不变；撤销 r3 动态图均值 2/5 PNG 随版本变化，冻结图仍 r1 原 PNG；DOCX 导出含 2 PNG 媒体并由 adapter 重读为 2 图块。
- Q06：报告 4 页、跨页表格 3–4 页切分（13+3 行含重复表头）、图编号 1/2、6 书签唯一、2 批注、页眉、中文段落与样式层级；内部重开全部一致；重开后源更新动态/冻结分离；DOCX 9 部件结构与 XML 检查通过、未知部件保留、宏/修订/PDF/损坏包显式拒绝。
- `python3 tests/m1/run_m1.py ...`：退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（QA M1 配置与既有套件未改）。
- `python3 tools/arch/check_deps.py`：退出 0，`RESULT: ARCH CHECK PASS`，0 违规；139 文件（66 py、1 JS/TS）、304 imports、85 解析边、无环；layers adapters=10、contracts=51、core=11、editors=21、hosts=5、shell=7、tests=28、workers=6（absentRoots 无）；旧代码例外 4 项列举。
- 冻结 `contracts/` 56 文件 0 差异；MOD-F 前 605 个受保护既有文件散列 0 变化；REF-01 四个文档基准文件散列未变；`check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current MOD-F`、`BASELINE MATCH 122`）。
- 未提交/推送；git index 空；无 `__pycache__`；证据 13 文件脱敏干净。

## 5. 未验与边界

- **外部 Word/WPS 重开未验**：未启动/未安装 Microsoft Word/WPS/Office SDK；仅 DOCX ZIP 部件/XML 结构检查 + adapter 重读结构检查 + 内部快照重开；不声称 Word 打开无修复提示或排版/页数一致。
- 文档编辑器为内部无头模型：无 GUI/输入法/标尺/批注气泡/修订模式/页眉分节/脚注/目录/公式排版；分页为确定性行数估算。
- DOCX 导出把动态字段/图写成可见文本/静态 PNG（不写 Word 复杂域/外链，属显式降级）；完整动态/冻结行为依赖内部 `doc.document.v1` 快照重开；未知部件保留为 opaque 字节（未保证其关系/Content_Types 语义）。
- 未实现 C04–C08；STORE-01 仅 JSON 快照文本；无跨进程/性能测试。

## 6. 交接与回退

- `tasks.json`：MOD-F 置 **REVIEW**（owner 我，evidence 13 项，reviewer 空）；`current` 保持 MOD-F；未置 DONE。
- 复核：按 README 在新临时目录运行 `tests/document/run_tests.py`（预期 44/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言 exit 0）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 02–08/09 证据与 REF-01 文档基准未变；通过后置 DONE，再排下一张（IO-01 可排期，STAB-01 留 backlog）。
- 回退：删除新增 `editors/document/`、`adapters/doc_formats/`、`tests/document/`、`tools/document/` 与 `docs/workstation/evidence/MOD-F/MOD-F-build-01/`；把 MOD-F 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 MOD-F 条目并运行 `--sync`；既有应用/契约/核心/网格/统计/旧证据未改。
