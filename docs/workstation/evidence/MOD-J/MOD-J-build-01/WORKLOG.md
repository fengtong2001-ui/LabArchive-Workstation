# MOD-J-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-J「EndNote 与 Zotero」第一版内部可用文献库与引用端口（M3，role 文献，depends DEMO-01；scope `editors/references、引文端口`；accept `J01–J03 两个参考配置均通过，S4 引文路径可追溯`；resume `先建立重复条目夹具与文档锚点`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-J-build-01）
- 前置与接手：确认 MOD-B DONE、MOD-J 状态 TODO、current MOD-J、34 tasks、check.py 与 --baseline 均 0；记录 `00-pre-state.json`（1191 个受保护既有文件散列、冻结 contracts 56 核对、6 个参考夹具/REF 散列、新目录起始不存在），将 MOD-J 置 ACTIVE（owner 我），current 保持 MOD-J；未修改 MOD-B/MOD-G 等既有验收。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04 节 S4、06–12 节、24 节 J、26–30 节、PACT-01 1.0.0 冻结契约、MOD-F 公开 API、DEMO-01 集成约定与 ARCH-01 规则（editors 仅可导入 contracts+self；不互引其他编辑器；标准库白名单无 unicodedata/os 等额外依赖）。
2. 设计记录写成 `ADR-06-references-citation-port.md`：单一共享 `ReferenceSession`/`CitationPort` 实现 + 两套参考配置（EndNote 默认 numeric、Zotero 默认 author-year；共享 ID 方案、附件引用 schema、引文渲染接口）；J01 导入溯源；J02 样式/页码/同年消歧与 MOD-F 真实缺口有限降级；J03 合并/撤销/别名重定向；外部未验登记与回退。
3. 新增 `editors/references/`：
   - `envelope.py`：PACT-01 1.0.0 兼容 `ok`/`error_response`/`canonical_json`/`sha256_hex`。
   - `authors.py`：作者表示 family/given/literal/raw；机构（关键词/全大写缩写/尾部逗号）与中文姓名 literal 保留全名；逗号西文拆分；缩写/`et al.`/`&`/书目作者格式化；排序键。
   - `ris.py`：多记录 RIS 解析（2–4 字符标签支持 `PMID`；AU/A1 顺序、续行、年份提取、SN→ISBN/ISSN、标识符/关键词/摘要）；解析错误/缺 TY/坏行显式归属记录。
   - `bibtex.py`：纯标准库 BibTeX 解析器：多记录扫描、`@string` 宏与 `#` 连接、花括号/引号值、LaTeX 转义与重音→Unicode、保护花括号机构作者、CJK 作者、页码 `--` 归一、解析错误归属记录。
   - `styles.py`：`render()` 纯函数生成引文显示与书目：numeric 首次出现编号/页码/书目编号排序；author-year 作者缩略、同第一作者+年份按题名/entryId a/b 后缀、书目作者年份题名排序、页码规则；`normalize_page_locator`。
   - `profiles.py`：`endnote`/`zotero` 配置、共享接口说明、11 条能力差异（7 supported/1 limited_degradation/2 unsupported/1 unverified_external）、外部未验报告。
   - `session.py`：`ReferenceSession`（schema `references.library.v1`）：条目字段/作者顺序/标识符/source 溯源；`import_ris`/`import_bibtex`/`add_entry`（批量报告、重复显式跳过或导入、非法逐条报告、import_batches）；collections/tags/search；附件仅 metadata/sandbox-ref（不读/不拷贝用户文件）；`find_duplicates`；`merge_entries`（补全缺失字段、冲突记录、附件/标签/分类合并、aliases、merge_log）；undo/redo；snapshot/from_snapshot（恢复 version_counter 与计数器）。
   - `citation_port.py`：`CitationPort`（schema `references.citation_port.v1`）：只通过注入文档对象的公开 `insert_paragraph`/`delete_block`/`paragraph_order`/`cursor`/`document_version` 操作；插入可撤销引文展示段落、托管文档侧锚点映射与书目；`insert_citation`/`move_citation`/`remove_citation`/`refresh_citations`/`set_citation_style`；`locate_citation`/`locate_entry` 双向定位并动态解析合并别名；`snapshot`/`from_snapshot`。
   - `__init__.py`、`README.md`。
4. 新增 `tests/references/run_tests.py` 薄入口（仅标准库，无第一方导入）+ `tests/references/README.md`；`tools/references/run_references_tests.py` 46 断言（B01–B09、C01–C03、J01_01–04 ×2、J02_01–08 ×2、J03_01–05 ×2），两配置独立运行 J01–J03，含重复夹具、文档锚点、numeric/author-year 样式、同年消歧、排序、页码、重排、样式切换隔离、快照重开 S4 路径、合并/撤销/重做、错误路径与静态边界。
5. 未修改既有 contracts/core/shell/hosts/editors/adapters/workers/旧证据/正式应用/夹具；未下载/安装依赖；未启动 GUI/Office/WPS/EndNote/Zotero；未读取/修改用户真实文献库/附件/配置；未提交/推送；仅更新交接资料 tasks.json/HANDOFF.md/STATUS.md 与本证据目录。

## 2. 关键行为与 MOD-F 真实缺口

- **MOD-F 缺口（已报告，未修改 MOD-F）**：`DocumentSession` 无原生引文域/引文锚点模型与段落内文本范围替换 API。`CitationPort` 作为显式有限降级：用公开 `insert_paragraph` 插入可撤销引文展示段落，端口托管锚点映射（citationId/entryId/page/pageLabel/position/number/blockId/displayText/yearLabel/suffix）与书目；样式切换/重排只用公开 `delete_block`+`insert_paragraph` 替换引文展示段落，正文段落、批注、页眉、其他块不变；不冒称原生文档能力；文档直接 undo 引文段落不会自动同步端口锚点（已登记限制）。
- 样式切换隔离：`ReferenceSession` 快照/元数据/附件/分类/标签/导入批次不变，文档批注/页眉/正文不变，合成 sandbox 附件文件散列不变，只有引文展示段落与书目变化。
- 合并/撤销：重复条目旧引文保留 requested entryId、resolvedEntryId 指向主条目（redirected true/aliasChain）；undo 恢复条目/别名/附件归属/分类成员/标签/合并日志/缺失字段；redo 重新应用；附件 ID/元信息/sha/sandboxRef 全程保留不丢。

## 3. 自测失败与修正（保留失败记录，未放宽断言）

1. `authors.parse_author_name` 初版未接受 RIS 解析器传入的 `style` 参数；改为接受可选 `style=None`（不影响解析规则）。
2. BibTeX 重音正则初版 `\s*` 在字母后贪婪吃掉了后续空格，`Caf\'e and` 解码成 `Caféand`；改为仅当有 `}` 时吞掉尾部空白（`(?:\s*\})?`），复测 `Café and Österreich and çava` 正确。
3. `bibtex.parse_bibtex` 初版在 `@string` 宏未定义错误后重复调用 `_parse_fields_with_macros` 两次；清理为一次重解析。
4. `CitationPort.insert_citation` 初版用 `ins_res.get("blockId")`，而 `DocumentSession.insert_paragraph` 把 `blockId` 放在 `result.blockId`，导致锚点 blockId=None、第二条引文编号错误、后续无法替换；新增 `_inserted_block_id()` 提取嵌套结果并修复所有插入点。
5. `CitationPort._render_from_ordered` 初版返回 canonical citations 列表而不是 ordered anchor 对象列表，`_apply_displays` 改到了临时字典而非 `self.anchors`，造成切换 author-year 后书目已变但正文引文仍为 numeric；修正返回 ordered anchors，重排/样式切换均正确替换显示段落。
6. `_new_citation_id` 自动 ID 可能与显式传入的 citationId 冲突；自动生成循环跳过已存在 ID。
7. `normalize_page_locator("Section 2")` 初版因含数字被误判为 `pp.`；改为只有全数字/逗号/空格/连字符时才归为页码范围，文本定位符返回 `p. Section 2`。
8. 测试首轮 B05 禁用 token `"wx"` 命中 `styles.py` 字符串 `abcdefghijklmnopqrstuvwxyz`（假阳性）；改为对 `wx` 做词边界正则，其余 token 不变。
9. B08 初版断言非法 RIS 首错为 `missing_authors`，实际校验先追加 `invalid_year` 再 `missing_authors`；改为断言错误原因集合为两者（未放宽：仍要求两类错误均报告）。
10. C03 检查 `"not launched" in zotero.desktopSoftware`，profiles 文本为 `not installed/downloaded/launched`；改为匹配完整措辞。
11. J02_08 快照重开检查在切回 numeric 之后才读取 `port_re.style`/citations/bibliography，误判；改为在切回前捕获 reopen_style/reopen_bib/reopen_displays/reopen_doc_texts 再断言。
12. J03_01 初版期望合并结果键 `primaryEntryId`/`duplicateEntryId`，实际返回 `primaryId`/`duplicateId`（与 mergeLog 一致）；对齐测试期望键名（未改语义）。
13. J03_05 初版把 `lib.list_entries()`（条目字典列表）与 `["ref-0001"]` 字符串列表比较；改为比较 `[e["entryId"] for e in lib.list_entries()]`。
14. RIS 标签正则初版仅允许 2 字符标签，无法识别测试中的 `PMID` 标签；放宽为 2–4 字符（`[A-Z][A-Z0-9]{1,3}`），标准标签与续行行为不变。
15. 证据脱敏：测试中 sandbox 附件路径改为相对 `sandbox/...` 引用，避免绝对临时路径进入场景 JSON；合成文件仅在 workdir 下创建用于散列不变核对，编辑器不读取。

## 4. 最终结果（以 `09-final-check.txt` 为准）

- `python3 tests/references/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-J pass=46 fail=0 contractVersion=1.0.0`；A/B 新目录两次复跑去 `ranAt` 后一致，03–07 场景 JSON A/B 一致，证据 02–07 与最终一致。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`M1 PASS (6/6 steps, 215 assertions)`。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/wps` 44/0 均 exit 0（既有行为/断言未改）。
- `python3 tools/arch/check_deps.py`：exit 0、`ARCH CHECK PASS`、0 违规（195 文件/107 py/1 JS-TS、477 imports、132 解析边；layers adapters=28, contracts=51, core=11, editors=41, hosts=10, shell=7, tests=41, workers=6）。
- `check.py --sync`/无参/`--baseline`：均 exit 0（`OK 34 tasks, 104 cases, current MOD-J`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；MOD-J prestate 1191 个受保护旧文件 0 变化；参考夹具/REF 6 文件 0 变化；git index 空；未提交/推送；无 `__pycache__`/仓库残留状态/备份目录；新增代码/证据脱敏扫描干净；无 GUI/Office/EndNote/Zotero/WPS 主进程/Java helper 进程。

## 5. 未验与边界

- 真实 EndNote/Zotero 桌面软件打开/导入/导出/插件域未验；原生库 `.enl/.enlp/.sqlite`、`zotero.sqlite`/storage 未读取/未写回/未迁移；Word 插件引文域、PDF 附件批注（J05）、云同步/登录、完整 S4 组版/图表更新、J06–J08 未实现/未验；均未下载/安装/启动任何 GUI/Office/文献软件，未读取/写入用户真实文献库/附件/配置。
- 既有 MOD-F 真实缺口（已报告未擅自修改）：无原生引文锚点/引文域/文本范围替换；CitationPort 以公开 API 插入可撤销引文展示段落并托管锚点映射，样式切换/重排只替换引文展示段落，正文/批注/页眉/其他块不变；不冒称原生能力。
- 无 Windows/Linux、并发/大文件/PLAN 第 27 节性能门槛验证；`references.library.v1`/`references.citation_port.v1` 为内部初始 schema，未改冻结 PACT contracts。

## 6. 交接与回退

- `tasks.json`：MOD-J 置 REVIEW（owner 我，工单 MOD-J-build-01，evidence 14 项，reviewer 空，current 保持 MOD-J），不置 DONE；MOD-B/MOD-G/MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE；HANDOFF 顶部加 MOD-J 交付条目，STATUS 由 `check.py --sync` 重建。
- 复核：全新临时目录运行 `tests/references/run_tests.py`（预期 46/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-06、README/WORKLOG；确认无 GUI/Office/EndNote/Zotero 进程与夹具/受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/references/`、`tests/references/`、`tools/references/`、`docs/workstation/evidence/MOD-J/`；恢复 `tasks.json` MOD-J 为 TODO（owner/evidence/blocker/reviewer 清空，resume 还原「先建立重复条目夹具与文档锚点」），删除 HANDOFF 顶部 MOD-J 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响 M1。
