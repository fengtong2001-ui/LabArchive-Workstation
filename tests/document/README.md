# tests/document/ — MOD-F Word 文档与字段测试

仅 Python 3.9 标准库；无 GUI、无网络、无第三方依赖；全新 `--workdir`/`--out-dir` 运行，不写仓库或旧证据。`tests/document/run_tests.py` 为薄入口，套件实现位于 `tools/document/run_document_tests.py`（保持 ARCH-01 既有 copied-workspace 夹具与 M1 arch 步骤不变绿，不改既有 tests）。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/document/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测（含 FIX-DOCVER-01 回归）：**47 PASS / 0 FAIL**，退出 0（`SUMMARY MOD-F pass=47 fail=0 contractVersion=1.0.0`）。输出：

- `02-document-tests.json`：全部断言结果（脱敏后进证据）
- `03-f01-text-style-pagination.json`：F01 样式层级/中文输入/跨页粘贴/分页
- `04-f02-dynamic-fields.json`：F02 动态/冻结 P 字段、陈旧/刷新/定位/重开
- `05-f03-graph-images.json`：F03 动态/冻结统计图、图注/书签/PNG/DOCX 媒体
- `06-q06-report-docx.json`：Q06 报告（中文/页眉/批注/跨页表格/图/书签/样式）内部重开与 DOCX 部件/XML 结构、未知部件保留、显式拒绝
- `07-store-hooks.json`：STORE-01 文档快照 hooks
- `08-fix-docver.json`：FIX-DOCVER-01 重开版本计数恢复与 publish/refresh 版本单调回归

## 覆盖

- **B01–B09 边界**：冻结 contracts 56 文件 0 差异；MOD-F 前 605 个受保护既有文件（含 MOD-A/MOD-C、旧证据、REF-01 文档基准）散列 0 变化；REF-01 四个文档基准文件散列未变；`editors/document` 与 `adapters/doc_formats` 仅标准库白名单+同目录；无跨层/第三方库导入、无 os/pathlib/tempfile/shutil 文件访问、无 GUI/敏感启动 token；错误码属于冻结集合；DOCX 能力明确 `externalWordReopen=unverified`。
- **F01（`F01_01–09`）**：样式层级 `Normal→Heading1→Heading2→Heading3`（level 1/2/3、字号递减、keepWithNext、Caption 斜体），自定义样式继承，成环拒绝且回滚；中文输入 `实验记录` + 光标插入 `：中文输入测试` + 撤销/重做；无效样式拒绝；段落样式/顺序保持与 `set_paragraph_style`；段落拆分保留样式/内容；标题 `keepWithNext` 不落单（标题与下一段同页）；跨页复制粘贴（包含分页块、5 块）内容/样式/页数保持（2→3 页，无空页）且撤销恢复 2 页与原文本；显式分页在页首不产生空白页；删除带批注段落后批注清理并可撤销恢复。
- **F02（`F02_01–07`）**：从 MOD-C S1 结果（r1）构造纯 JSON binding；段落内插入动态 P 字段显示 `P = 0.02131164113`（11 位小数约定）、`locate_field` 返回 `Raw!B2:B4`/`Raw!C2:C4`、`inputVersion=r1`、inputDigest/method/parameters/精度；冻结字段显示 `P = 0.02131164113（冻结副本，来源 r1）`；MOD-C 改 B4 3→6 得 r2 后 `publish_source` 令动态字段 stale（`value=None`、显示 `P = [待刷新：绑定 r1，源 r2]`，旧数值不再显示冒充新值），冻结不变；`refresh_dynamic` 更新为 `P = 0.28786413473`、版本/摘要 r2、定位来源版本 r2，冻结仍 r1；MOD-C 撤销得 r3 后刷新回到 `P = 0.02131164113`、动态版本 r3、冻结仍 r1；快照重开保留动态/冻结字段显示与定位；重开后再次源更新，冻结仍可读且不变。
- **F03（`F03_01–07`）**：从 MOD-C 图字典构造 binding 插入动态图：`图 1 两组均值`、书签 `fig_1`、96×64 有效 PNG、系列均值 2/5、版本/摘要 r1；`freeze_graph_image` 得 `图 2 两组均值（冻结副本，来源 r1）`、`fig_2`、字节相同；改源 r2 后动态图 stale（图注含待刷新、有效 PNG 换占位符），冻结不变；`refresh_dynamic` 更新动态图 PNG（均值 3/5、版本 r2、PNG SHA 变化）而冻结 PNG/版本/均值保持 r1；撤销源 r3 刷新动态图回到均值 2/5 但 PNG 随版本摘要变化，冻结仍 r1 原图；导出 DOCX 含 2 个 `word/media/imageN.png`（字节等于当前动态图与冻结图）及 2 个 `<w:drawing>`/`r:embed`，adapter 重读得 2 个图块且哈希一致、冻结题注可见；无效 graph binding 拒绝。
- **Q06（`Q06_01–09`）**：报告含页眉、标题、中文正文、Heading1/Heading2、动态/冻结字段、动态/冻结图（图1/图2）、16 行含表头跨页表格（layout pageCount=4，表格在第 3–4 页切分且新页重复表头）、两条不同作者批注、`title/methods/results/fig_1/fig_2/tbl_1` 唯一书签；内部 `from_snapshot` 重开后段落顺序/文本/样式/页数/表格切分/图编号/书签/页眉/批注/表格行/字段显示全部一致；重开后发布 r2 刷新，动态字段/图同步 r2、冻结字段/图保持 r1 原值原图且定位版本 r1；DOCX 导出 ZIP 含必需部件（document/styles/header1/comments/Content_Types/rels/media×2），XML 含中文段落、样式（Title/Heading1/Heading2/Caption + basedOn）、字段可见值、图注/表注、所有书签、16 行表格+`w:tblHeader`、批注引用/批注文本与作者、页眉文本、2 个图 drawing/关系；adapter `open_bytes` 重读结构一致（段落数、2 图哈希、16 行表、批注作者/内容、样式继承、书签）；未知部件 `word/custom/opaque.bin` 在读取 `preservedParts` 与再次写出后原字节保留并带 `opaque_part_preserved` warning；PDF/doc 格式 → `unsupported_format`；宏/修订 → `unsupported_capability`；损坏 zip → `invalid_request`；错误信封通过 PACT Schema 校验。
- **FIX-DOCVER-01（`FIXDOC_01–03`）**：`from_snapshot` 从快照 `version` 恢复 `version_counter`（r5→5、显式 r15→15、缺省旧快照 r1→1）；重开后 `publish_source` 使版本 r5→r6（不回退 r2）并标动态字段/图 stale；`refresh_dynamic` 使版本 r6→r7 且字段/图更新到 r2、显示 `P = 0.28786413473`。
- **STORE-01（`ST01–ST03`）**：文档快照（含字段/图/批注/页眉）注册沙盒资产，`open_from_store` 恢复字段/图/批注/页眉/书签；编辑中文+`persist_draft` 写 `draft.edit`，原件散列与目录不变；新 store `resume_from_store` 恢复草稿并重算，`commit_to_store` r2 幂等回放，`attempt_original_write` 返回 `read_only/original_write_disabled`。

## 边界与未验

- 未启动 GUI/Word/WPS；未做真实 Microsoft Word/WPS 外部重开（未安装/未批准），仅 ZIP 部件/XML 结构及 adapter 重读结构检查；DOCX 动态字段/图以可见文本/静态 PNG 导出（无 Word 复杂域/外链保真）；不宣称页面布局与 Word 分页一致。
- 未验 C04–C08（页面设置/修订/引用目录/复杂排版/长文 PDF 导出）；动态字段/图元数据在 DOCX 中降级为可见值，完整动态/冻结行为依赖内部 `doc.document.v1` 快照重开；无 PLAN 第 27 节性能门槛。
