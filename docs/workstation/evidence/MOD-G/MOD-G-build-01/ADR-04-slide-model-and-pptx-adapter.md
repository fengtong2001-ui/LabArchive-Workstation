# ADR-04 演示文稿模型与轻量 PPTX 适配器（MOD-G）

- 决策编号：ADR-04
- 日期：2026-12-16
- 关联任务：MOD-G「PowerPoint 演示」（工单 MOD-G-build-01）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不构成真实 Office 引擎选型通过或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04/06/07/08/09/10/11/12/21/26/27/28/29/30 节；`contracts/` PACT-01 1.0.0（冻结未改）；ADR-02 路线 B「轻量 OOXML 适配器作为明确有限降级」；MOD-C Prism 图输出与 MOD-F 文档动态/冻结对象约定。
- 证据根：`docs/workstation/evidence/MOD-G/MOD-G-build-01/`。

## 1. 背景与约束

1. MOD-G 要求第一版内部可用演示编辑器，覆盖 G01 页面管理、G02 对象编辑、G03 科研图表动态/冻结，并保持 PLAN 第 21 节基本结构（页、形状、占位符、备注、母版/版式）。验收条件：G01–G03 通过，动态和冻结图在重开后仍可区分、可回溯来源版本。
2. 边界：纯 Python 3.9 标准库/既有工具；不下载/安装依赖；不启动任何 GUI/Office/WPS/LibreOffice/ImageJ 窗口；不改 `contracts/` 语义、`core/`、`shell/`、`hosts/`、既有编辑器/适配器/旧证据/正式应用源码/分支/索引；不提交/推送。
3. ARCH-01 分层：`editors/slides` 不得导入其他编辑器、核心、宿主、适配器、workers 或文件系统/Java；`adapters/slide_formats` 只依赖标准库和自身，不持有跨模块业务状态。跨编辑器结果以普通 JSON 字典传入（`prism.graph.v1`），不导入对方内部类型。
4. 既有参考夹具 `fixtures/复制预览.pptx` 含外链图片关系（`r:link`/`TargetMode="External"`）；不能为通过夹具而静默丢弃外链。

## 2. 决定

### 2.1 演示数据模型与稳定 ID（`editors/slides`）

- 采用自有无头会话模型 `SlidesSession`，快照 schema `slides.presentation.v1`；默认 16:9 EMU 画布（12192000×6858000）。不嵌入任何 GUI/Office SDK。
- 独立 ID 命名空间：页 `sN`、形状 `shN`、组合 `grpN`、占位符 `phN`、段落 `paraN`、备注 `nN`；母版/版式占位符定义另用 `m-ph-*`/`l-ph-*`。ID 口令单调递增并随快照 `idSeed` 与内容扫描恢复。
- 身份与顺序规则：
  - 页顺序是唯一缩略图顺序；`slideId` 在复制/拖动换序/删除/撤销/重做中稳定；复制页分配全新 `slideId`、`shapeId`、`groupId`、`placeholderId`、`paragraphId`、`notesId` 并返回 `idMap`，源页不变；备注对象（`notesId`+文本）随所属页移动/删除/撤销恢复。
  - 形状 z-order 由页内数组顺序定义（索引 0 最底、末尾最顶，对外 `zIndex=i+1`）；组合占据被选形状最高 z 位置，子形状保持相对顺序；对齐/分布不改变 z-order；组合内子形状的几何由组合控制；当前只支持非嵌套组合。
  - 占位符实例 `placeholderId` 与 `shapeId` 独立；新页从 `layout1` 定义实例化 title/body 占位符，保留 `placeholderType/idx/几何/样式`；母版 `master1`/版式 `layout1`/主题色存在于结构与快照中。母版/版式编辑（G04）不在此卡范围。
- 文本与撤销粒度：段落拥有稳定 `paragraphId`、`text/alignment/level/style`；`set_paragraph_text` 只改一个段落文本，`set_shape_paragraphs` 按位置复用旧 ID 并对新段分配新 ID；可编辑组合内子形状文本而不改变几何/组合/层级。每个用户命令（插入/复制/换序/删除页、备注、加形状/移动、对齐、分布、组合/取消组合、z-order、段落编辑）各占一个撤销条目；`undo`/`redo` 恢复该命令前后完整状态；选区是短期会话状态，不属于文档快照历史。
- 对齐/分布整数 EMU 规则：对齐相对选中包围框（`center/middle` 向下取整）；分布要求 ≥3 项，保持首尾外边界，间隙总长整除分配，余数按 1 EMU 分给靠前间隙；结果确定性可复算。
- 图表对象（G03）：接收 `{sourceId,resultVersion,inputDigest,graph}` 普通字典，内部用自带 `imaging.py` 提取 plain 摘要并渲染确定性 120×80 PNG（不导入 `editors/prism`/`editors/document`）；同一图同一版本 PNG 散列相同。`paste_chart(frozen=False|True)` 分别创建 `chartMode="dynamic"`/`"frozen"` 对象：
  - `publish_source(payload)` 只把受影响动态图标 `stale=true`/`pendingVersion` 并保存来源及历史；冻结图不参与；
  - `refresh_dynamic()` 只更新动态图 `binding/graphData/png/hash/sourceVersion/stale/pendingVersion`，保持 `x,y,width,height,rotation`、z-order、组合归属不变；冻结图逐字段不动并列入 `frozenUntouched`；缺源/坏图写入 `errors` 并保留 stale；
  - `locate_chart(shape_id)` 返回 `chartMode/frozen/sourceId/bindingVersion/sourceVersion/currentSourceVersion/inputDigest/analysisSummary/graphData/frame/pngSha256/sourceTrace`；`sourceTrace` 含来源版本、`versionAvailable`、`frozenAtVersion`、条目摘要与 `traceable`。冻结图始终保持首次粘贴版本（如 r1），动态图跟到最新（如 r2/r3）。
- 因为不新增/修改公共契约，结果以普通 JSON 字段供文档/结果表/后续消费者读取；PACT 1.0.0 错误码沿用冻结集合（`invalid_request`/`validation_failed`/`not_found`/`unsupported_operation`/`unsupported_capability` 等），错误体通过冻结 Schema 校验。

### 2.2 轻量 PPTX OOXML 适配器（`adapters/slide_formats`）

- 选择路线：按 ADR-02 的明确有限降级，用纯标准库 `zipfile` + 正则 XML 读写实现最小 PPTX 子集（不引入 python-pptx/openpyxl/XML 外部库，不下载/安装 Office 引擎）。ZIP 时间戳固定（2026-01-01）、部件排序，同一快照输出字节完全确定。
- 写出标准部件：`[Content_Types].xml`、`_rels/.rels`、`docProps/core.xml`、`docProps/app.xml`、`ppt/presentation.xml`(+rels)、`presProps.xml`、`viewProps.xml`、`theme/theme1.xml`、`slideMasters/slideMaster*.xml`(+rels)、`slideLayouts/slideLayout*.xml`(+rels)、`slides/slide*.xml`(+rels)、`notesSlides/notesSlide*.xml`(+rels)、`media/image*.png`。演示顺序由 `sldIdLst`+关系决定；稳定 `slideId/masterId/layoutId/notesId` 存 `p:cSld/@name`；形状用标准 `<p:sp>/<p:pic>/<p:grpSp>`，占位符用 `<p:ph>`，文本用 `<a:p>/<a:pPr>/<a:r>`，图片以关系嵌入媒体。
- 稳定形状/段落/组合/占位符 ID 以及动态/冻结图表元数据（模式、来源、绑定版本、摘要、散列、stale/pending）写入形状 `p:cNvPr/@descr="labarchive:{json}"`（替代文字属性），媒体放 `ppt/media/`。重开时同时从标准 OOXML 结构与元数据恢复：动态/冻结仍可区分、媒体 PNG 散列与形状 `pngSha256` 一致、`locate_chart` 仍能追溯冻结 r1/动态 r2 等来源版本（PPTX 包内不含来源历史字典，形状绑定/摘要/图像自身构成可追溯快照，`sourceTrace.versionAvailable=true`；重开后 `publish_source`/`refresh_dynamic` 仍只刷新动态对象）。
- 未知非活动部件：读入存入 `preservedParts`（base64）并给出 `preserved_opaque_parts` 警告；回传 `preserved_parts` 时原样写回，碰撞不覆盖生成部件仅警告。
- 显式拒绝（`unsupported_capability`，不静默丢数据）：宏/`vbaProject`/宏启用内容类型、外链关系或 `<a:blip r:link>`、`ppt/embeddings`/OLE、音视频媒体、动画/切换（`p:timing`/`p:transition`）、原生图表/原生表格/SmartArt。`ppt/pptm/pdf/key/odp` 等返回 `unsupported_format`；坏 ZIP/缺必需部件/坏图/坏快照返回 `invalid_request`/`validation_failed`。
- 夹具行为：只读打开 `fixtures/复制预览.pptx` 明确返回 `unsupported_capability` + `feature="external_links"`（检测到外链图片关系），夹具散列保持 `404febf3…d957` 不变；不为了打开它而丢弃外链或改写原件。

### 2.3 保存/重开与 STORE hooks

- `to_snapshot`/`from_snapshot` 保存/恢复 masters/layouts/slides/sources/sourceHistory/idSeed/selection/版本；按 `version`（`rN`）恢复 `version_counter`（并吸收 FIX-DOCVER-01 的教训），重开后下一次变更版本递增不回退（验证 r7→r8、r15→r16、legacy r1→r2）。
- 提供与 Document/Grid/Prism 相同约定的 STORE-01 草稿/提交 hooks（`open_from_store`/`resume_from_store`/`persist_draft`/`commit_to_store`，幂等回执重放、冲突 `idempotency_conflict`、原件写入关闭），不导入 `core`，由调用方注入 store。

## 3. 影响对象、兼容性与退出/回退

- 新增目录：`editors/slides/`、`adapters/slide_formats/`、`tests/slides/`、`tools/slides/`、`docs/workstation/evidence/MOD-G/`；修改：`docs/workstation/tasks.json`（MOD-G 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部 MOD-G 条目、`STATUS.md`（`check.py --sync` 重建）。既有 `contracts/`（56 文件）、`core/`、`shell/`、`hosts/`、其他编辑器/适配器/workers、旧证据、正式应用源码、夹具均未改（prestate 1142 个受保护旧文件散列 0 变化）。
- 公开数据形状 `slides.presentation.v1`、适配器错误码与 `capabilities()` 为内部初始版；后续如需新增幻灯片能力（G04–G08）在本模块内增量扩展并补消费者测试；若需破坏性变更按 PACT-01 兼容规则先写 ADR 与双读/迁移。
- 退出/回退：删除新增五个目录与 evidence/MOD-G 目录；恢复 `tasks.json` MOD-G 为 TODO（owner/evidence/blocker/reviewer 清空，resume 复原为「验证页、形状和占位的稳定 ID」），删除 HANDOFF 顶部 MOD-G 条目，运行 `check.py --sync`；既有模块/旧证据不受影响。
- 升级触发：若验收要求真实 PowerPoint/LibreOffice 打开保真、放映/动画/媒体/母版编辑或外部软件兼容，本轻量适配器不得宣称满足；按 ADR-02 需主人另行批准完整引擎（如 LibreOffice headless，ADR-02 记录其 dmg 300.7MB/预计展开 >1GB，未批准未下载）或专用于格式对照的审批环境，再另立证据卡补测。

## 4. 验证摘要与未验

- 本卡测试 `tests/slides/run_tests.py` 在全新 workdir/out-dir：57 PASS / 0 FAIL，退出 0（详见 `02-slide-tests.txt/.json` 与 `03`–`07` 场景证据）；`tests/m1` 6/6、215 断言；`tools/arch/check_deps.py` 0 违规；`check.py`/`--baseline` 0；详细最终结果见 `09-final-check.txt`。
- 未验：真实 Microsoft PowerPoint/WPS/LibreOffice Impress/ONLYOFFICE 重开、渲染、字体排版、母版编辑/主题/版式切换（G04）、放映/演讲者视图/备注视图（G05）、图片裁切/原生表格（G06）、动画/切换（G07）、媒体嵌入/离线交换（G08）、批注/修订/外部链接/宏、Windows/Linux、并发/大文件/PLAN 第 27 节性能门槛。所有外部软件重开与 GUI 能力均不可由本卡测试证明。
