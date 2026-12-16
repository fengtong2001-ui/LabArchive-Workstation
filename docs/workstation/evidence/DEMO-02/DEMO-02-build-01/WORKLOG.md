# DEMO-02-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：DEMO-02「图像至汇报与引文」（M3，role 集成，depends MOD-B/MOD-D/MOD-G/MOD-J；scope「S2、S4 引文段与办公回归」；accept「完成 S2、S4 引文段及办公配置切换，S1 重跑通过」；resume「复用样例测量并更新演示，补测 WB 换图后向同一表追加及 Prism 读取」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 DEMO-02-build-01）
- 接手：核对 MOD-J 已复核 DONE、看板 current=DEMO-02、DONE 22/34；记录 `00-pre-state.json`（1231 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、REF-01 S2 参考 7 文件散列、新目录起始不存在），DEMO-02 置 ACTIVE（owner 我）并 `check.py --sync`。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04 节 S2/S4、06–12、16 B、18 D、20 F、21 G、24 J、26–30 节；查看既有 `demo/s1` 组合根、`tools/wps/wps_harness.py`、`tests/demo01` 证据惯例、`editors/image`/`adapters/imagej`、`editors/grid`/`editors/prism`/`workers/stats`、`editors/slides`、`editors/document`、`editors/references`、`adapters/wps_config`、`shell`、`core/project`、`hosts/fileio`；阅读 UI-WB 交互样稿以对齐“同图重复坐标不重复追加、不同图相同坐标不去重、Prism 按图 n/均值/SD（n=1 SD 空）、关条带窗格继续测量、点行/组反查原图与 ROI”语义。
2. 写 `docs/workstation/evidence/DEMO-02/DEMO-02-build-01/ADR-07-demo02-integration.md`：组合层边界、S2 追加/去重/来源溯源、MOD-C 分组缺口有限降级、S2 冻结/动态演示、图像源移动/重连守卫、S4 两配置引文路径、MOD-B 配置切换回归、外部未验与回退。
3. 新增 `demo/s2/`：
   - `artifacts.py`：合成 8 位灰阶 WB PNG（band-01/band-02/同名干扰），只用 `adapters.image_formats.serialize_snapshot` 与手算像素。
   - `workflow.py` `S2Workflow`：`ImageJEngine`+`ImageSession` 实测两图；同一 `GridSession` 工作表 `Measurements`（15 列：REF S2 12 基准列 + 来源路径/原始像素SHA256/图像修订）；`append_measurement` 同图同 ROI 去重返回既有行/换图同坐标追加；`undo_measurement`/`redo_measurement`/`delete_last_measurement` 清/写 Grid 单元格、Prism 分组列与 Slides 动态同步；`locate_measurement_row`/`locate_group` 反查原图版本/ROI/坐标/来源；`check_source`/`move_source`/`reconnect_source` 源移动/同名干扰拒绝/显式 SHA-256 匹配重连；`setup_presentation`/`sync_presentation` 动态+冻结图/摘要/发布刷新/快照重开；`setup_shell` 无头 WorkbenchShell 窗格关闭继续与重开；`close` 关闭 ImageJ helper 并核对进程存活状态。
   - `citations.py` `S4CitationWorkflow`：合成 RIS/BibTeX、重复显式导入、附件（metadata+sandbox-ref）与 collection/tag；MOD-F 文档正文/页眉/批注；`CitationPort` 4 条带页码引文；合并/undo/redo 重定向；numeric↔author-year 样式切换隔离；双向定位；三快照重开并切样式。
   - `office.py` `OfficeSwitchWorkspace`：复用既有 `ProjectStore` 沙盒注册 3 资产并 `open_from_store` 打开真实 MOD-F/A/G 会话；经薄 `panes.py` 挂到 SHELL-01 三窗格 + `WpsConfigAdapter`；验证工具栏/快捷键切换、聚焦保存/撤销/重做与 `sheet.quickSum`。
   - `__init__.py`、`README.md`。
4. 新增 `tests/demo02/run_tests.py` 薄入口（仅标准库无第一方导入）+ `tests/demo02/README.md`；`tools/demo02/run_demo02_tests.py` 43 断言：B01–B09、S2_01–S2_13、S4_endnote/zotero_01–07、O01–O04、C01–C03。
5. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1/`、`tests/demo01/`、旧证据/正式应用/夹具；未下载/安装依赖；未启动 GUI/Office/WPS/LibreOffice/EndNote/Zotero；仅使用 `构建/imagej/` 既有隔离 headless 资产（gitignored）；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **接手初期环境异常**：首次 S2 smoke 启动 `ImageJEngine.start()` 返回 `internal_error/imagej_helper_unavailable`，`构建/imagej/` 整个目录缺失（三项资产均无），系统 `/usr/bin/java` 也不可用；按边界不下载/不伪造测量，向主人/肥鱼 chat 短报阻塞与所需恢复项。随后 `构建/imagej/` 资产可用（Temurin JRE + `ij-1.54p.jar` + `ImageJHelper.class`，23:11 时间戳），S2/B07/C03 与既有 `tests/image` 实测恢复通过；本卡未下载/修改资产。若复核环境缺失该目录，B07/S2/C03 如实失败。
2. **S4 首次运行 `KeyError('proseOnly')`**：`snapshotReopen.docProseCommentsHeaderEqual` 在生成结果字典时引用了尚未计算的 `final_parts["proseOnly"]`。改为先计算 `final_prose_only` 与重开 `re_parts_only` 再构造结果，并删除后置覆盖代码。
3. **S4 重开比较误报（docSnapshotEqual/docProseCommentsHeaderEqual/allCitationBlocksPresent=False）**：在重开后再执行样式切换后又取重开文档快照与切换前文档比较，导致块 ID/版本文本比较失败（并非数据丢失）。改为在 `from_snapshot` 后、重开样式切换前捕获 `re_doc_snapshot_initial`/`re_parts`/`re_anchor_blocks_initial`；同时文献库与文档快照比较去除 `sessionId`（重开使用新会话 ID）；原断言未放宽（内容、版本、块 ID 映射、显示/书目均仍逐字段比较）。
4. **S4 undo aliases 初版错误**：结果里 undo 的 aliases 使用了延时读取当前库（redo 后状态）并写成占位 `{}`；改为 undo 后立即深拷贝 `undo_aliases`，redo 后同样记录 `redo_aliases` 并分别断言。
5. **S2_03 `KeyError('order')`**：`SlidesSession.thumbnails()` 返回 `index` 而非 `order`；`slides_state()` 改用 `enumerate` 映射显示顺序。仅改集成层映射，不改 MOD-G。
6. **S2_04/07/08/09/10/11 冻结图比较误报**：初版把 `locate_chart` 返回的 `sourceTrace` 整体与初始冻结快照比较，但其中 `currentSourceVersion` 是“源当前版本”参考信息，会随源版本更新；冻结图本身稳定字段（sourceVersion/bindingVersion/pngSha256/analysisSummary/graphData/frame）未变。将 `frozen_is_initial` 改为比较冻结稳定字段集合，`sourceTrace` 可追溯性另在 S2_11 显式断言（traceable/versionAvailable/frozen），未降低冻结保持要求。
7. **S2_05 订阅计数误报**：check 条件中 `wf.panes["image"].subscriber_count() == 0` 放在 `pane.reopen` 之后求值，此时已恢复为 1；改为在 `pane.close` 后立即捕获 `image_subs_after_close` 并断言 0，重开仍单独断言 1。
8. **S2_12 重连审计计数期望不符**：`reconnectLog/reconnectCount` 同时记录被拒尝试与成功重连（审计需要），第一次被拒 + 第二次成功使 `reconnectCount=2`（初版期望 1）。更新断言为 2，并保留事件顺序 `external_move/reconnect_rejected/explicit_reconnect` 与拒绝错误字段断言。
9. **B08 Schema 校验恒假**：`vdef()` 返回错误列表，初版把 `[]` 当布尔假；改为 `== []`（空列表即 Schema 合法），未改被测错误信封。
10. **O02 误报与可变引用**：`cur0=ws.word.cursor` 为可变字典引用，后续输入/重做原地修改使其与初始不相等；改为 `copy.deepcopy`。同时孤立的会话快照比较放在后续 sheet/slides 操作之后求值（sheet undo 后修订/栈变化、slides undo 后版本递增导致误报）；改为在 word 操作后、sheet 操作后、slides 操作后分别捕获快照，按阶段断言“当前操作只影响当前会话/草稿”，仍保持跨会话不串写断言。
11. **O04 异常**：S2 初版异常时 `wf_s2.shell` 尚未建立，O04 组合检查抛 `NoneType.pane_order`；给 O04 增加 `shell` 就绪守卫，正常路径仍做完整组合只读回归。
12. **`S2Workflow.close()` 返回 None 误报**：`ImageJEngine.close()` 无返回值，`workflow.close` 初版调用 `res.get("ok")` 触发 `NoneType.get`；改为关闭前后读取 `engine.stats()`，以 `after.alive is False` 判 closed 并保留调用计数/helper 信息。
13. **去重/换图初始手工核对**：band-02 在坐标 (2,1,4,2) 的像素均值手算 70.0（8 px、48 µm²，ROI 横跨条带与背景），与 ImageJ 实测一致；band-01 全图 57.5（32 px、192 µm²）；干扰同名图同 ROI 50.0/全图 25.0 与散列不同，均进入断言。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY DEMO-02 pass=43 fail=0 contractVersion=1.0.0`；A/B 两次全新目录去 `ranAt` 后 02–07 JSON 全一致（03–07 场景 JSON 逐字节规范化一致）；证据 02–07 来自最终 A 输出。
- 既有回归：`tests/demo01/run_tests.py` exit 0（35/0）；`tests/m1/run_m1.py` exit 0（6/6、215 断言）；`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0 均 exit 0。
- `tools/arch/check_deps.py` exit 0、0 违规（197 文件/108 py/1 JS-TS、482 imports、132 解析边；layers adapters=28, contracts=51, core=11, editors=41, hosts=10, shell=7, tests=43, workers=6；新增 demo/ 与 tools/ 不在扫描层，tests/demo02 入口 README 计入 tests 层）。
- `check.py --sync`/无参/`--baseline` 均 0（`OK 34 tasks, 104 cases, current DEMO-02`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1231 个受保护旧文件 0 变化；REF-01 S2 参考 7 文件 0 变化；git index 空；未提交/推送；无 `__pycache__`/仓库状态残留；证据与新增代码脱敏扫描干净；ImageJ helper close 后 `alive=false`、无残留 Java/ImageJHelper 进程；无 GUI/Office/WPS/LibreOffice/EndNote/Zotero 进程。
- `构建/imagej/` 现有隔离资产核对：Temurin 21 JRE 可执行文件、`ij-1.54p.jar`、`helper/ImageJHelper.class`、helper 源存在；B07 断言 Java 源无 `IJ.run(`/`RoiManager`/`WindowManager`/`GenericDialog`/javax.swing/Robot。

## 4. 未验与限制

- 真实 ImageJ/Fiji/Prism/Excel/PowerPoint/Word/WPS/EndNote/Zotero 桌面程序重开、导出保真、插件域、原生文献库迁移（.enl/.enlp/.sqlite、zotero.sqlite/storage）、云同步/登录、GUI/输入法/剪贴板/录屏、Windows/Linux、并发与性能门槛（PLAN 26–30）均未验；未启动任何 GUI/Office/文献软件，未下载/安装依赖，未读取/修改用户真实文献库、附件、配置或样本。
- 既有模块缺口（已报告，未修改既有模块）：MOD-C 无 Grouped 表/按组汇总 API（C04 范围），由集成层普通 Column 表投影 n/mean/sampleSD + 两图 n≥2 时真实 MOD-C t 检验交叉核对；MOD-A 无整行原子追加/删除 API，集成层逐格写同一表并维护记录级撤销/删除索引（绕过集成层单格 undo 不同步记录索引）；MOD-F 无原生引文域/锚点/文本范围替换（继承 MOD-J CitationPort 有限降级）；MOD-D 无图像文件移动/重连身份守卫，集成层合成图范围显式 SHA-256 守卫；`source reconnectLog` 同时记录拒绝与成功审计。
- 演示冻结图 `sourceTrace.currentSourceVersion` 为源当前版本对照信息，不属于冻结内容；冻结稳定字段逐项校验。

## 5. 交接与回退

- `tasks.json`：DEMO-02 置 REVIEW（owner 我，工单 DEMO-02-build-01，evidence 14 项，reviewer 空，current 保持 DEMO-02），不置 DONE；MOD-J/MOD-G/MOD-D/MOD-B/MOD-F 等既有 DONE 未改。`HANDOFF.md` 顶部追加 DEMO-02 交付条目，`STATUS.md` 由 `check.py --sync` 重建。
- 复核：全新临时目录串行运行 `tests/demo02/run_tests.py`（预期 43/0 exit 0）、`tests/demo01/run_tests.py`（35/0）、`tests/m1/run_m1.py`（6/6、215 断言）、既有回归 document/grid/slides/image/wps/references、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-07、README/WORKLOG；确认 `构建/imagej/` 资产存在、`pgrep -f ImageJHelper` 为空、无 GUI/Office 进程、受保护文件/参考夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `demo/s2/`、`tests/demo02/`、`tools/demo02/`、`docs/workstation/evidence/DEMO-02/`；恢复 `tasks.json` DEMO-02 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`；删除 HANDOFF 顶部 DEMO-02 条目并 `check.py --sync`；既有模块/证据/正式应用/夹具未改，回退不影响既有验收与 M1。
