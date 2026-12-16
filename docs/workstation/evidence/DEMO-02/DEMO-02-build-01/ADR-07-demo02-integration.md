# ADR-07 无头集成层 demo/s2（DEMO-02：S2 图像至汇报、S4 引文段与办公配置切换）

- 决策编号：ADR-07
- 日期：2026-12-16
- 关联任务：DEMO-02「图像至汇报与引文」（工单 DEMO-02-build-01）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不构成真实外部软件/GUI 验收。
- 依据：`docs/workstation/PLAN.md` 第 04 节 S2/S4、06–12、16 B、18 D、20 F、21 G、24 J、26–30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；既有模块公开接口（MOD-A/MOD-B/MOD-C/MOD-D/MOD-F/MOD-G/MOD-J、SHELL-01、STORE-01、LINK-01、IO-01）；DEMO-01 `demo/s1` 组合根范例与证据惯例；UI-WB 交互样稿（重复测量/跨图追加/Prism 分组/关窗继续）。
- 证据根：`docs/workstation/evidence/DEMO-02/DEMO-02-build-01/`。

## 1. 背景与约束

1. DEMO-02 需在既有模块之上交付无头集成层：S2（多张合成 WB 灰度图经 MOD-D ImageJ headless 测量 → 追加同一 MOD-A 工作表 → 关闭条带窗格继续 → MOD-C Prism 按图分组汇总 → MOD-G 演示动态/冻结与快照重开 → 图片移动/同名干扰与显式重连）；S4 引文段（MOD-J 文献导入/合并撤销/带页码引文/样式切换/双向定位/快照重开，endnote 与 zotero 两配置）；办公配置切换回归（MOD-B `WpsConfigAdapter` 与真实 MOD-F/A/G 会话 + SHELL-01，切换不影响状态、不串写、不新建存储层）。
2. 边界：纯 Python 3.9 标准库；ImageJ 仅复用现有 `构建/imagej/` 隔离 headless 资产（不下载/安装，启动的 helper 进程必须退出）；不启动 GUI/Office/WPS/LibreOffice/EndNote/Zotero；不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1/`、`tests/demo01/`、旧证据、正式应用源码、夹具；不新建存储层，只复用 STORE-01 等既有能力；未提交/推送。
3. 发现既有模块真实缺口先报告并在集成层显式有限降级/登记，不擅自修改既有模块或断言。

## 2. 决定

### 2.1 新增组合层 `demo/s2/`（只编排公开端口）

- `artifacts.py`：在调用方传入的全新 workdir 生成三张合成 8 位灰阶 PNG（`images/band-01.png` 背景 10/条带 200/矩形 (2,1,4,2)；`images/band-02.png` 背景 20/条带 120/(1,1,3,2)；`distractor/band-01.png` 同名干扰背景 10/条带 90/(4,1,3,2)）；经 `adapters.image_formats.serialize_snapshot` 生成 PNG，像素均值/面积可手算；不读取 REF-01 夹具或用户数据。
- `workflow.py` `S2Workflow`：仅通过 `adapters.imagej.ImageJEngine`、`editors.image.ImageSession`、`editors.grid.GridSession`、`editors.prism.PrismSession`/`ColumnTable`、`editors.slides.SlidesSession`、`shell.WorkbenchShell`、`workers.stats.StatsEngine` 的公开接口编排，不复制业务逻辑，不新建存储层。
- `citations.py` `S4CitationWorkflow`：仅通过 `editors.references.ReferenceSession`/`CitationPort` 与 `editors.document.DocumentSession` 公开接口执行 S4。
- `office.py` `OfficeSwitchWorkspace` + `panes.py`：薄 `EditorPort` 适配器转发真实会话公开方法；`OfficeSwitchWorkspace` 复用既有 `core.project.ProjectStore` 沙盒注册 3 个资产（word/sheet/slides）并以 `open_from_store` 打开真实会话，不新增存储类/目录。
- `README.md` 记录模块与未验；`tests/demo02/run_tests.py` 为仅标准库薄入口（无第一方导入）；`tools/demo02/run_demo02_tests.py` 43 条断言。

### 2.2 S2：测量、同表追加语义与来源溯源

- **MOD-D 实测**：`ImageSession.open_image_file`（`imagej-classic` 内部配置档）打开合成图，`set_calibration(2,3,"um")`，`select_roi`/`measure` 经真实 ImageJ1 1.54p headless helper 计算；实测 `band-01` 条带 ROI 均值 200/8 px/48 µm²，`band-02` 条带 ROI 均值 120/6 px/36 µm²，干扰同名图同一 ROI (2,1,4,2) 均值 50/48 µm² (非 200)，全图均值分别 57.5/38.75/25，原始像素散列互异。
- **MOD-A 同一工作表**：`GridSession` 仅一张 `Measurements` 工作表，15 列（前 12 列对齐 REF-01 S2 基准：序号/图像文件/图像版本ID/ROI/X/Y/宽/高/面积px/面积um2/均值/标定；另 3 列：来源路径/原始像素SHA256/图像修订）。每条记录由 ImageJ 结果行的 `imageId`（`img-band-01-v1`/`img-band-02-v1`）、`imageFile`、`imageVersion`（r1）、ROI id/rect/坐标、`areaPx/areaUm2/mean/...`、`calibration`、`rawPixelHash`、`resultsTable` 与来源路径组成。
- **重复/换图语义（对齐 UI-WB 样稿）**：记录键 = 图像身份（imageKey）+ ROI 矩形坐标。同图同坐标再次测量：在调用 ImageJ 之前命中既有记录，返回 `appended=false, duplicate=true` 与既有行号/记录，不改工作表、不新增 ImageSession 结果、不改 Prism/Slides；换图（band-02）后相同坐标 (2,1,4,2) 因图像身份不同必须追加新行（均值 70），不得误去重。
- **窗格关闭继续**：`setup_shell()` 用 `WorkbenchShell` 打开 pImage/pSheet/pPrism/pSlides 四个无头窗格并订阅对应会话；关闭 pImage 只调用 `unsubscribe` 并让余窗补位/焦点移到 pSheet，ImageJ/Excel 会话仍持有；关闭期间继续测量并追加 row5（band-01 全图 57.5/32 px/192 µm²），`pane.reopen` 新建窗格读取当前会话并恢复订阅，已追加行不丢。
- **记录级 undo/redo/delete**：`undo_measurement` 弹出最后记录、清空对应 Grid 行单元格与 Prism 列单元格、保留 redo 栈，`redo_measurement` 恢复同一记录 ID/原始测量行 ID；`delete_last_measurement` 清空 redo 栈；新追加清除 redo 并分配新 `recordId`/ImageSession 结果行；每次变更同步更新 Prism 分组列与演示（若已就绪）。
- **MOD-C 缺口与有限降级**：MOD-C 当前只有普通 Column 表与独立双样本 t 检验（C01–C03），没有 Grouped 表或按组 n/均值/样本 SD 汇总 API（C04 范围）。集成层建普通 `ColumnTable`（两列 `grp-band-01`/`grp-band-02`，每图一列，值为该图 ROI 均值），通过 `PrismSession.set_cell_value/clear_cell/input_snapshot/run_analysis/graph_public/result_public` 公开接口同步；分组 n/均值/样本 SD 由集成层从 `input_snapshot()` 已纳入的 Prism 列值做投影计算；当两图均 n≥2 时调用 `PrismSession.run_analysis`（workers.stats 双样本 t 检验）取得真实 `resultVersion/mean1/mean2/variance1/variance2/sampleSizes` 并与分组投影交叉核对（实测 mean1=128.75、mean2=95、variance1=10153.125、variance2=1250、n=2/2、p≈0.6986）。当 undo 使某组 n=1 时 Prism 显式 `validation_failed/insufficient_samples`，不展示过期成功结果；分组投影中 n=1 的 SD 明确为 null。未修改 MOD-C。
- **反查**：`locate_measurement_row(row)` 经记录调用 `ImageSession.locate_result(imageResultRowId)` 返回原图版本/ROI 坐标/标定/像素散列/ImageJ 结果表，并附加 Grid 行值与 Prism 列/行/值/来源摘要；`locate_group(imageKey)` 返回该图全部记录、逐条 `locate_result`、分组 n/均值/SD 与来源定位。

### 2.3 S2：MOD-G 演示动态/冻结与快照重开

- `S2Workflow.setup_presentation()` 在 3 页演示的第 2 页经 `SlidesSession.paste_chart` 贴入同一 Prism 源（`sourceId=prism:s2:wb-grouped`）的动态图（`chartMode=dynamic`, `frozen=false`）与冻结图（`chartMode=frozen`, `frozen=true`），并用 `add_shape` 加“测量摘要”文本框，`publish_source(payload)` 注册初始源版本。
- 每次追加/undo/redo/delete/re-append 调用 `sync_presentation()`：`publish_source(新 payload)` → 标记动态图 stale（旧版本）→ `refresh_dynamic()` 只更新动态图绑定/摘要/PNG/版本，冻结图不动；`set_shape_text` 更新摘要文本（n、均值、SD、值列表，按 Prism 公开数据生成）。
- 实测冻结图稳定字段（sourceVersion/bindingVersion/pngSha256/analysisSummary/graphData/frame）在换图追加、undo、redo、delete、re-append 全过程保持初始值；动态图随每步变化且与冻结图 `chartMode`/版本/PNG 可区分；`locate_chart` 两图均 `sourceTrace.traceable=true` 且版本历史可用。`SlidesSession.from_snapshot` 重开后快照（去 sessionId）、3 页顺序/标题、摘要文本、两图定位（版本/散列/摘要/位置/追踪）与重开前逐字段一致。
- 说明：冻结图 `locate_chart` 的 `sourceTrace.currentSourceVersion` 随源当前版本更新是追踪对照信息，不属于冻结内容；测试以稳定内容字段比较冻结不变量。

### 2.4 S2：图片移动/外部变化与显式重连守卫

- **MOD-D 缺口**：MOD-D 无图像文件外部移动/重连身份守卫（`ImageSession.locate_result` 只对内存图像版本/ROI 负责）。集成层 `check_source`/`move_source`/`reconnect_source` 以登记的文件 SHA-256 与原始像素散列做最小显式定位守卫，不改 MOD-D。
- `check_source(imageKey)`：登记路径缺失返回 PACT `not_found/source_unavailable`（`details.autoMatched=false`），内容变化/同名干扰返回 `fingerprint_mismatch/source_modified`（expected/actual 散列）；文件不变返回 ok linked。
- `move_source` 仅在合成 workdir 内移动文件并记录外部移动事件，故意不改登记 locator；移动后 `check_source` 断链，既有测量记录/工作表/Prism/演示状态不变（图像版本仍 r1）。
- 在旧路径放入同名干扰文件后 `check_source` 返回 `source_modified`，`reconnect_source` 尝试重连旧路径/同名干扰返回 `fingerprint_mismatch/source_identity_mismatch`（`details.autoMatched=false`、`recordedLocator` 保持、记录拒绝事件），绝不静默当原图；缺失候选返回 `not_found/source_unavailable`。
- 只有显式 `reconnect_source(imageKey, "moved/band-01.png")` 且候选文件 SHA-256 与登记原图一致时才更新 locator 为 linked，返回 `remeasured=false`、`imageVersion=r1`、`measurementCount=2`，既有测量记录/表格/演示不变；`source_event_log` 审计 `external_move / reconnect_rejected / explicit_reconnect`。

### 2.5 S4：MOD-J 引文段（两配置独立）

- 合成文献：RIS 2 条（ref-0001 Smith/张三 2020 synthetic WB with DOI/ISSN；ref-0002 李娜/王小明 2021 中文 DOI/URL）；BibTeX 2 条（ref-0003 为 ref-0001 重复 DOI+题名+年份+第一作者，带额外 abstract/PMID/ISBN，经 `on_duplicate="import"` 显式报告 imported；ref-0004 Smith/Doe 2020 同年不同题名用于消歧）。`find_duplicates` 报 1 组 [ref-0001,ref-0003]（DOI+title-year-author 键）；创建 collection `col-0001`、tags、4 个附件（metadata 3 + sandbox-ref 1，合成附件文件只在 workdir 且全程散列不变）。
- MOD-F 文档有标题+引言/方法/结果 4 段正文、页眉与 2 条批注；`CitationPort` 经公开 `insert_paragraph/delete_block` 插入 4 条带页码引文（cit-0001 ref-0003 p.20；cit-0002 ref-0001 pp.10-12；cit-0003 ref-0002 p.5；cit-0004 ref-0004 p.3）。
- endnote 默认 numeric、zotero 默认 author-year（同第一作者+年份 3 条产生 2020a/b/c 消歧），两配置各自独立运行同一核心路径并断言各自预期显示字符串。
- 合并 ref-0003→ref-0001：补全 `identifiers.ISBN/PMID`，movedAttachmentIds `att-0002`，主条目保留 DOI/ISSN/作者顺序/题名/年份并合并 tags；旧引文 cit-0001 重定向（entryId 仍 ref-0003，resolvedEntryId ref-0001，redirected true，aliasChain），refresh 后 numeric 由 4 条编号变 3 条，author-year 消歧由 2020a/b/c 变 2020a/b；`locate_citation(cit-0001)` 返回条目+2 附件+书目项，`locate_entry("ref-0003")` 解析 ref-0001 且 citations=[cit-0001,cit-0002]、附件 2；`locate_entry("ref-0002")` 返回附件 att-0003、collectionIds/tags/书目项与 citation cit-0003。
- `undo` 后条目/别名/附件归属/显示/书目恢复合并前；`redo` 重新应用；随后 numeric↔author-year 样式切换：文献库快照逐字段相等、正文 4 段+页眉+2 条批注不变、块数保持 8、仅引文展示段落块 ID 替换、书目重排，切回复原。
- 快照重开：MOD-F 文档快照 + `ReferenceSession.to_snapshot` + `CitationPort.snapshot` 分别 `from_snapshot`，内容（去 sessionId）、显示/书目/定位/重定向/附件全部保持；重开后再切换样式只影响重开文档引文展示段落与书目，原对象与重开文献库不变。
- 明确继承 MOD-J 已报告 MOD-F 缺口：无原生引文域/锚点/文本范围替换；`CitationPort` 托管锚点映射并只用公开 `insert_paragraph/delete_block` 插入/替换可撤销引文展示段落，未修改 MOD-F/MOD-J。

### 2.6 办公配置切换回归（MOD-B + SHELL-01）

- `OfficeSwitchWorkspace` 用既有 `ProjectStore` 沙盒注册 3 个独立资产（`asset:demo02:word/sheet/slides`）并 `open_from_store` 打开真实 `DocumentSession`/`GridSession`/`SlidesSession`，经 `WordPaneEditor`/`SheetPaneEditor`/`SlidesPaneEditor` 挂到 `WorkbenchShell` 三窗格，`WpsConfigAdapter` 只保存配置状态与注入引用。
- 切换 word/sheet/slides 工具栏（review/formulas/design）与自定义 `sheet.quickSum` 为 `Mod+Alt+Shift+Q`：响应 `stateOnly=true`、`sessionStateTouched=false`、`keymapApplied=false`；三会话快照、光标/选区、窗格顺序/焦点、草稿、SHELL-01 16 条默认 keymap 全部不变。
- 聚焦 `common.save`/`common.undo`/`common.redo` 只作用于当前焦点会话与其 `ProjectStore` 草稿（word→sess-1 draftRev 0→1，sheet→sess-2 0→1，slides→sess-3 0→1）；word 中文插入/撤销/重做、sheet B4 3→4/撤销且选区 B2:B4 保留、slides 新增页/撤销，各自不影响其他会话/草稿；修改后的工具栏与快捷键仍可解析；`sheet.quickSum` 只读 B2:B4=6/count3/average2，不改会话、选区或 keymap（MOD-B 既有 `limited_degradation` 语义保持不变）。
- S2 真实 grid/slides + S4 zotero 真实 document 组合挂载到同一 SHELL-01 shell 的只读回归：切换 3 工具栏/快捷键、`word.preview.pagination` 与 `slides.chart.locate`（冻结图）均不修改三会话快照、窗格顺序/焦点/keymap，也不另建存储。

### 2.7 外部未验

- 真实 EndNote/Zotero/WPS/Office/ImageJ/Fiji/Prism 桌面软件重开/导出/插件/原生库、GUI/输入法/录屏、Windows/Linux、并发与性能门槛均未验；本卡未启动任何 GUI/Office/文献软件，未下载/安装依赖，未读写用户真实文献库/附件/配置/样本。
- ImageJ 复用仓库隔离目录现有 Temurin+ij+helper 资产（gitignored）；今次接手初期该目录曾缺失并导致 `ImageJEngine.start()` 失败，已向主人/肥鱼短报；随后资产在 `构建/imagej/` 可用，B07/S2/回归实测通过（未由本卡下载/修改资产）。若后续环境无该目录，套件会如实失败（B07 + S2 + C03）。
- 外部未验报告由 `editors.references.unverified_external_report()`（两配置 verified=false）与 `WpsConfigAdapter.unverified_external_report()`（三组件 verified=false）写入 `07-external-unverified.json`。

## 3. 影响对象、兼容、已知限制与回退

- 新增：`demo/s2/`（`__init__.py`、`artifacts.py`、`workflow.py`、`citations.py`、`office.py`、`panes.py`、`README.md`）；`tests/demo02/`（`run_tests.py`、`README.md`）；`tools/demo02/run_demo02_tests.py`；`docs/workstation/evidence/DEMO-02/DEMO-02-build-01/`（14 文件含 `ADR-07`、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（DEMO-02 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1/`、`tests/demo01/`、旧证据、正式应用源码、夹具；prestate 1231 个受保护旧文件 0 变化、REF-01 S2 参考 7 文件 0 变化；git index 空、未提交/推送。
- 已知限制：MOD-C 分组汇总为集成层投影（C04 未实现）；MOD-A 无整行原子 API，记录级撤销索引由 `S2Workflow` 持有，绕过它直接对单格 undo 不会同步记录索引；MOD-F 引文锚点为 `CitationPort` 托管有限降级；MOD-D 图像源移动/重连守卫仅集成层合成图范围；图像源 `reconnectLog/reconnectCount` 同时记录拒绝与成功尝试（审计）；演示冻结图 `sourceTrace.currentSourceVersion` 反映源当前版本，不属于冻结内容。
- 回退：删除新增 `demo/s2/`、`tests/demo02/`、`tools/demo02/`、`docs/workstation/evidence/DEMO-02/`；恢复 `tasks.json` DEMO-02 为 `state=TODO`、`owner=\"\"`、`evidence=[]`、`blocker=\"\"`、`reviewer=\"\"`、原 `resume`（「复用样例测量并更新演示，补测 WB 换图后向同一表追加及 Prism 读取」），删除 HANDOFF 顶部 DEMO-02 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
