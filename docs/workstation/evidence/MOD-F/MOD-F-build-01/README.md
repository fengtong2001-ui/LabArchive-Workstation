# MOD-F-build-01 证据入口

工单：MOD-F Word 文档与字段（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：
- `editors/document/`：无头 Word 风格文档编辑器（样式层级、中文输入/跨页粘贴/撤销、动态/冻结字段、动态/冻结统计图、PNG 渲染、分页、报告/批注/页眉/书签/表格、快照/STORE 端口；仅标准库+同目录）
- `adapters/doc_formats/`：纯标准库 DOCX 有限子集读写（段落/样式/页眉/批注/书签/表格/内联 PNG；未知部件保留；显式降级/拒绝；不写盘）
- `tests/document/`：薄测试入口与说明；套件实现 `tools/document/run_document_tests.py`
- 本证据目录 `docs/workstation/evidence/MOD-F/MOD-F-build-01/`（13 个文件）

复验命令（仓库根，全新临时目录；仅 Python 3.9 标准库，无网络、无 GUI、无 python-docx/Office SDK）：
- `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（回归 QA-01 M1）
- `python3 tools/arch/check_deps.py`

## 验收映射

| 验收项 | 交付/行为 | 验证证据 |
|---|---|---|
| **F01 正文与样式** | `DocumentSession` 内置样式继承（`Normal→Title/Heading1/Heading2/Heading3/Caption/DynField/FrozenField/TableText/Header`，`basedOn` 解析、自定义样式、成环拒绝并回滚）；中文输入（光标 `insert_text`、`split_paragraph`）与撤销/重做；`set_paragraph_style`、段落顺序保持；`keepWithNext` 标题与下一段同页（不落单）；`copy_range`/`paste_blocks_after` 跨页复制粘贴（含分页块、样式与顺序保持，页数 2→3；撤销恢复 2 页）；显式分页不产生空白页；删除带批注段落同时清理批注并可撤销恢复。 | 02/03 的 `F01_01–09`；`03-f01-text-style-pagination.json` |
| **F02 动态字段** | 段落内插入 S1 的 P 值动态字段（来源 MOD-C `result_public` 的版本/摘要/方法/参数，binding 为纯 JSON）：显示 `P = 0.02131164113`（11 位小数约定），`locate_field` 返回 `Raw!B2:B4`/`Raw!C2:C4`、`inputVersion`、`inputDigest`、`method`、`parameters`、精度；冻结字段显示 `P = 0.02131164113（冻结副本，来源 r1）`。改源 B4 3→6 得 r2 后 `publish_source` 令动态字段 stale（`value=None`，显示 `P = [待刷新：绑定 r1，源 r2]`，不展示旧值冒充新值），冻结字段不变；`refresh_dynamic` 更新为 `P = 0.28786413473`、版本/摘要 r2、定位来源 r2；撤销源得 r3 后刷新恢复 `P = 0.02131164113`、动态版本 r3、冻结仍 r1；快照重开保留动态/冻结字段与定位信息（`locate_field` 仍可定位来源版本）；重开后再次更新源，冻结对象仍可读且不变。 | 02/04 的 `F02_01–07`；`04-f02-dynamic-fields.json` |
| **F03 动态图表** | 以 MOD-C `graph_public()` 纯 JSON 为输入插入动态统计图：`图 1 两组均值`、书签 `fig_1`、确定性 96×64 PNG（均值 2/5）、版本/摘要 r1；`freeze_graph_image` 生成独立冻结副本 `图 2 两组均值（冻结副本，来源 r1）`（`fig_2`，初始字节相同）。改源 r2 后动态图 stale（图注附待刷新、有效 PNG 换占位符），冻结图保持原 PNG/版本/均值；`refresh_dynamic` 更新动态图 PNG（均值 3/5、版本 r2、PNG SHA 变化），冻结图仍 r1 原图；撤销源 r3 刷新动态图回到均值 2/5（PNG 随版本摘要变化），冻结图仍 r1 原图；导出 DOCX 的 ZIP 含两份 `word/media/imageN.png`（分别等于当前动态图与冻结图字节）、2 个 `drawing`/`r:embed` 关系，adapter 重读得到 2 个 PNG 图块且哈希一致、冻结题注可见；无效图 binding 显式拒绝。 | 02/05 的 `F03_01–07`；`05-f03-graph-images.json` |
| **Q06 报告** | 构造含页眉、标题、中文段落、Heading1/Heading2、动态/冻结字段、动态/冻结图（图 1/图 2）、16 行跨页表格（含表头与重复表头）、两条不同作者批注、`title/methods/results/fig_1/fig_2/tbl_1` 唯一书签的报告。内部 `from_snapshot` 重开：段落顺序/文本/样式、页数（4 页）、跨页表格切分（第 3–4 页，13+3 行分布）、图编号、书签、页眉、批注、表格行、字段显示与样式继承全部一致。重开后发布 r2 刷新：动态字段/图同版更新，冻结字段/图保持 r1 原值与来源且仍可读。DOCX 导出 ZIP 含 `[Content_Types].xml`、`_rels/.rels`、`word/document.xml`、`word/styles.xml`、`word/header1.xml`、`word/comments.xml`、`word/_rels/document.xml.rels`、`word/media/image1.png`、`word/media/image2.png`（9 部件）；XML 含中文正文/标题、样式（Title/Heading1/Heading2/Caption 与 `Heading2 basedOn Heading1`）、动态/冻结字段文本、图注/表注、所有书签、16 行表 + `w:tblHeader`、批注范围/引用与作者文本、页眉文本、2 个 drawing/关系；adapter `open_bytes` 重读结构与原报告一致（段落/2 图/16 行表/批注作者与内容/样式继承/书签/页眉）；未知部件 `word/custom/opaque.bin` 在读取 `preservedParts` 并再次写出后字节一致保留（`opaque_part_preserved` warning）；错误信封通过 PACT Schema。 | 02/06 的 `Q06_01–09`；`06-q06-report-docx.json` |
| **DOCX 适配器显式降级与边界** | 非 docx 格式（doc/docm/pdf 等）→ `unsupported_format`；宏（`vbaProject.bin`）、修订（`w:ins` 等）、复杂域、脚注、嵌套表格、altChunk → `unsupported_capability`（details 指明 feature）；损坏 zip/缺部件/非法路径 → `invalid_request`/`validation_failed`；未知部件作为 opaque 部件保留；DOCX 动态字段/图以可见文本/静态 PNG 导出（明确降级，不写 Word 复杂域/外链）；`capabilities.externalWordReopen` 明确 `unverified`。 | 02 的 `F03_07`、`Q06_08/09`；`08-ref01-doc-baseline.txt` |
| **冻结对象重开仍可读** | 内部快照重开后动态/冻结字段与图、批注、页眉、表格、书签、样式、来源缓存全部恢复；冻结字段/图在改数、撤销、重开及再次源更新后保持 r1 原值/原 PNG/原版本；冻结图字节与动态图字节在更新后分离；DOCX 导出中冻结图可见且哈希与冻结对象一致。 | `F02_06/07`、`F03_02/04/05/06`、`Q06_03/04/05` |
| **STORE-01 集成** | 文档快照（含字段/图/批注/页眉）注册沙盒资产；`open_from_store` 恢复；中文编辑+`persist_draft` 写 `draft.edit` 日志且原件/目录不变；新 `ProjectStore` 实例 `resume_from_store` 恢复草稿并重算；`commit_to_store` r2 幂等回放；`attempt_original_write` 返回 `read_only/original_write_disabled`。 | `ST01–ST03`；`07-store-hooks.json` |
| **边界与回归** | `editors/document` 仅标准库白名单+同目录（不导入 prism/workers/core/shell/hosts/adapters，无第三方 Office 库）；`adapters/doc_formats` 仅标准库白名单+同目录（不导入 editors/workers/core/shell/hosts）；均无 os/pathlib/tempfile/shutil 文件访问与 GUI/网络 token；冻结 `contracts/` 56 文件 0 差异；MOD-F 前 605 个受保护既有文件（含 MOD-A/C 产物与旧证据）散列 0 变化；REF-01 四个文档基准文件散列未变；ARCH check 0 违规（139 文件/66 py/1 TS、304 imports、85 解析边、无环；layers adapters=10、editors=21、tests=28、workers=6 等）；M1 回归 6/6、215 断言全绿；`check.py --sync`/无参/`--baseline` 均 0。 | `B01–B09`；`09-final-check.txt` |

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时 git 状态/HEAD/分支、check.py、MOD-C DONE / MOD-F TODO、冻结 contracts 56 文件核对、605 个受保护既有文件散列、REF-01 四个文档基准文件散列、`editors/document`/`adapters/doc_formats`/`tests/document` 起始不存在、工具环境 |
| `01-env-and-files.txt` | 平台/Python、`editors/document/`、`adapters/doc_formats/`、`tests/document/`、`tools/document/` 交付文件 SHA-256/字节 |
| `02-document-tests.txt` / `02-document-tests.json` | 全新 workdir/out-dir 运行 `tests/document/run_tests.py` 完整输出与脱敏结构化结果（**44 PASS / 0 FAIL**） |
| `03-f01-text-style-pagination.json` | F01 样式链/中文文本/跨页粘贴/分页结果 |
| `04-f02-dynamic-fields.json` | F02 r1/stale/r2/冻结/r3/定位/重开结果 |
| `05-f03-graph-images.json` | F03 动态/冻结图、PNG 哈希、版本、DOCX 媒体、公开图数据 |
| `06-q06-report-docx.json` | Q06 报告结构/页数/表格切分/内部重开/DOCX 部件/XML 结构/回读/未知部件保留/显式拒绝 |
| `07-store-hooks.json` | STORE-01 提交/回放/原件写入关闭/日志类型 |
| `08-ref01-doc-baseline.txt` | REF-01 文档基准文件散列、字段/图注对照、DOCX 结构摘要、外部 Word/WPS 重开未验声明 |
| `09-final-check.txt` | 收尾校验：复跑与确定性、M1 回归、ARCH 检查、check.py 三模式、git 状态/索引、冻结契约/受保护散列/REF 文档散列、01 哈希一致、证据散列、脱敏与 __pycache__ 扫描 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（含自测失败与修正） |

## 关键结果（2026-12-16 实测）

- `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY MOD-F pass=44 fail=0 contractVersion=1.0.0`。
- 关键行为：动态字段 `P = 0.02131164113`→改数后 stale 不显示旧值→刷新 `P = 0.28786413473`→撤销刷新回 `0.02131164113`；冻结字段始终 `P = 0.02131164113（冻结副本，来源 r1）`；动态图 PNG 随版本/数据更新，冻结图保持原 PNG/均值/版本；Q06 报告 4 页、跨页表格第 3–4 页切分、图 1/2、书签 `title/methods/results/fig_1/fig_2/tbl_1`、2 条批注、页眉；DOCX ZIP 9 部件/2 PNG 图片/drawing/批注/书签/表格/样式齐全，adapter 重读结构一致；未知部件字节保留；宏/修订/PDF 等显式拒绝。
- `python3 tests/m1/run_m1.py ...` 退出 0：`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（未修改 tests/m1 与既有 tests）。
- `python3 tools/arch/check_deps.py` 退出 0：`RESULT: ARCH CHECK PASS`，0 违规；139 文件（66 py、1 JS/TS）、304 imports、85 解析边、无环；layers adapters=10、contracts=51、core=11、editors=21、hosts=5、shell=7、tests=28、workers=6（absentRoots 无）。
- `check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current MOD-F`、`BASELINE MATCH 122`）；冻结 contracts 56 与 605 受保护文件、REF-01 文档基准散列 0 变化；证据脱敏、无 `__pycache__`。

## 未验与边界

- **外部 Microsoft Word/WPS 重开未验**：本机未安装/未批准，未启动任何 Office/GUI；仅完成 DOCX ZIP 部件/XML 结构检查、adapter 重读结构检查与内部快照重开；不声称 Word 重开无修复提示或排版一致（详见 `08-ref01-doc-baseline.txt` 与 `capabilities`）。
- 文档编辑器是内部无头模型：无真实 GUI/光标绘制/输入法/标尺/批注气泡/修订模式/页眉分节/脚注/目录/交叉引用/公式排版；分页为确定性行数估算，不等同 Word 排版引擎页数。
- DOCX 导出将动态字段/图以可见文本/静态 PNG 落盘（不写 Word 复杂域/外部链），动态/冻结的完整区分依赖内部 `doc.document.v1` 快照重开；外部 DOCX 中字段为静态文本。
- 未实现 C04–C08（页面设置/审阅修订/引用目录/复杂排版/长文 PDF）；未跑 PLAN 第 27 节性能门槛；STORE-01 仅存 JSON 快照文本。

## 交接与下一步

- `tasks.json`：MOD-F 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，evidence 13 项，reviewer 空）；`current` 保持 MOD-F；未置 DONE。
- 复核建议：全新临时目录运行 `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 44 PASS / 0 FAIL，exit 0）、`python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言、exit 0）、`python3 tools/arch/check_deps.py`（0 违规）与 `check.py`/`--baseline`；抽查 02–08/09 证据与 REF-01 文档基准未变；通过后置 DONE，再排下一张（IO-01 可排期，STAB-01 留 backlog）。
- 回退：删除新增 `editors/document/`、`adapters/doc_formats/`、`tests/document/`、`tools/document/` 与 `docs/workstation/evidence/MOD-F/MOD-F-build-01/`；把 MOD-F 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 MOD-F 条目并运行 `python3 docs/workstation/check.py --sync`；既有契约/核心/网格/统计/旧证据未改，回退后 M1 既有 6 步仍可运行。
