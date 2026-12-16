# MOD-G-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-G「PowerPoint 演示」第一版内部可用演示编辑器（M3，role 演示，depends DEMO-01；scope `editors/slides、演示适配器`；accept `G01–G03 通过，动态和冻结图在重开后仍可区分`；resume `验证页、形状和占位的稳定 ID`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-G-build-01）
- 前置与接手：确认 MOD-G 状态 TODO、current MOD-G、34 tasks、check.py 与 --baseline 均 0；记录 `00-pre-state.json`（1142 个受保护既有文件散列、冻结 contracts 56 核对、参考夹具/REF 散列、新目录起始不存在），将 MOD-G 置 ACTIVE（owner 我），current 保持 MOD-G；未修改 MOD-D 等既有验收。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04/06/07/08/09/10/11/12/21/26/27/28/29/30 节、PACT-01 1.0.0 冻结契约、ADR-02 路线 B 决定、MOD-C Prism 图/结果输出约定、MOD-F 文档动态/冻结与 STORE hooks 写法、ARCH-01 分层白名单（纯标准库白名单无 xml/urllib/html 等，adapter/editor 禁跨层）。
2. 设计记录写成 `ADR-04-slide-model-and-pptx-adapter.md`：自有 `SlidesSession` 模型（稳定 `sN/shN/grpN/phN/paraN/nN` ID、页顺序/缩略图/备注、母版/版式占位符、组合与 z-order、文本段落与每命令撤销粒度、动态/冻结图表语义、快照版本计数恢复、STORE hooks）+ 轻量 PPTX OOXML 子集适配器（确定性 ZIP、标准部件/元数据、未知部件保留、活动特性显式拒绝）。
3. 新增 `editors/slides/envelope.py`、`imaging.py`（独立 plain `prism.graph.v1` 摘要提取与 120×80 确定性 PNG，无跨编辑器导入）、`session.py`（`SlidesSession`）、`__init__.py`、`README.md`。
4. 新增 `adapters/slide_formats/envelope.py`、`pptx_subset.py`（最小 PPTX ZIP 读/写：`presentation/master/layout/theme/slides/notesSlides/media` 部件与关系、`p:cSld/@name` 稳定页/母版/版式/备注 ID、形状/组合/占位符/段落 XML、`descr="labarchive:{json}"` 形状/段落/图表元数据、未知 opaque 部件 preservedParts、显式拒绝检查）、`__init__.py`（`capabilities/open_bytes/serialize_snapshot`）、`README.md`。
5. 新增 `tests/slides/run_tests.py` 薄入口、`tests/slides/README.md`、`tools/slides/run_slides_tests.py`（57 断言：B01–B09、G01_01–09、G02_01–13、G03_01–09、P01–P09、S01–S04、ST01–ST04）。
6. 未修改既有 contracts/core/shell/hosts/其他 editors/adapters/workers/旧证据/正式应用/夹具；未下载/安装依赖；未启动 GUI/Office/WPS/LibreOffice/ImageJ 窗口；未提交/推送；仅更新交接资料 tasks.json/HANDOFF.md/STATUS.md 与本证据目录。

## 2. 自测失败与修正（保留失败记录，未删断言）

1. `SlidesSession._validate_top_level_ids` 与 `select_shapes` 初版把 `slide["shapes"]` 形状字典误当 `sid` 放进字典推导，冒烟时 `TypeError: unhashable type: 'dict'`；改为取 `s["shapeId"]`。
2. 初版 `align_shapes`/`distribute_shapes`/`group_shapes` 在 `_perform_change` 捕获 before 状态之前就修改了形状（冒烟发现撤销会恢复错误状态，group_shapes 还留了未完成占位）；重构为所有修改都在 mutate 闭包内执行，`_perform_change` 才能正确记录 before/after 与撤销粒度。
3. `locate_chart` 初版只看 `source_history` 判断 `versionAvailable`，PPTX 重开后来源历史不在包内导致冻结/动态追溯显示 `false`；改为无历史时以形状内 `graphData/binding` 快照作为可用来源条目（`recordedFrom=chart-snapshot`），重开后 `versionAvailable=true`，重开后发布/刷新仍只更新动态图。
4. 测试首轮 50 PASS / 7 FAIL 的修正：
   - `B04_reference_fixtures_unchanged` 比较阈值写成 ≥6，但 prestate 记录参考文件为 4 项（含 REF S2 baseline/roi/distractor 与 `fixtures/复制预览.pptx`；band-01/02 在 prestate 时路径未收录，已被 protectedTreeHashes 覆盖）；断言阈值改为 ≥4 并保留 0 差异检查（未删除检查）。
   - `B07_no_gui_office_or_helper_processes_started` 初版用 `pgrep -f '...|soffice|...'`，命中了本机既有 WPS Finder 扩展进程 `wpsoffice.app`（`recentfiles`/`WPSFinderMenu`，非本次启动）；改为用 `ps -axo comm=` 精确匹配 `ImageJHelper|/soffice$|powerpnt|Microsoft PowerPoint|OnlyOffice`，排除已有 WPS 系统扩展误报，实际零命中。
   - `G01_07_delete_redo_undo_and_move_undo_redo_keep_ids_notes` 在 `redo_move` 之后才取当前缩略图备注，实际应检查 `undo_move` 后状态；改为在任何 `redo_move` 前捕获 `move_undo_notes`。
   - `G02_11_undo_chain_text_group_align_distribute_restores_each_step` 从 `shape_info()` 返回信封顶层取 `kind`（实际在 `shape` 内），取到 None；改为 `.get("shape", {}).get("kind")`。
   - `G02_12_z_order_reorder_and_undo_preserves_shape_ids` 初始期望误写为 `ord_front[:-2] == ord0[:2]`；按实际 `[sh1,sh2,zb,zc,za]` 与置底 `[zc,sh1,sh2,zb,za]` 精确断言。
   - `G02_13_invalid_edits...` 复用已被重新分组的 `s` 导致错误原因为 `shape_is_grouped` 而非 `too_few_shapes`；改用独立小会话验证不足三项分布与非法对齐错误。
   - `S03_from_snapshot_restores_version_counter...` 在检查时读取的 `version_counter` 已被后续插入操作递增（8/16/2），误判回退；改为在重开后、下一次变更前捕获 `reopen_counter_before`/`reopen15_counter_before`/`legacy_before` 断言，并断言变更后版本 r8/r16/r2。
5. `G03_01` 初稿检查表达式含冗余条件分支，清理为单一明确断言（未放宽：仍逐项核对版本/模式/散列/框/来源/摘要 P 值）。
6. 文档/证据：`editors/slides/README.md` 错误码说明去掉误写的 `roi` 字样；测试/README/ADR/VL 与证据脱敏扫描（见最终 `09-final-check.txt`）。首次 `py_compile` 产生的 `__pycache__` 位于新增目录，最终清理并确认无残留。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `python3 tests/slides/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-G pass=57 fail=0 contractVersion=1.0.0`；A/B 新目录两次复跑去 `ranAt` 后一致，证据 02–07 与最终复跑一致。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`M1 PASS (6/6 steps, 215 assertions)`。
- `python3 tools/arch/check_deps.py`：exit 0、`ARCH CHECK PASS`、0 违规（176 文件/92 py/1 JS-TS、420 imports、109 解析边；layers adapters=23, contracts=51, core=11, editors=31, hosts=10, shell=7, tests=37, workers=6）。
- `check.py --sync`/无参/`--baseline`：均 exit 0（`OK 34 tasks, 104 cases, current MOD-G`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；MOD-G prestate 1142 个受保护既有文件 0 变化；参考夹具/REF 散列 0 变化；git index 空；未提交/推送；无 `__pycache__`/仓库残留状态/备份目录；新增代码/证据脱敏扫描干净；无 GUI/Office/Java helper 进程（本机既有 WPS Finder 扩展进程未启动、不属本卡）。

## 4. 未验与边界

- 真实 PowerPoint/WPS/LibreOffice Impress/ONLYOFFICE 重开、渲染、字体排版未验（未下载/安装/启动任何 Office 引擎）；PPTX 适配器仅标准部件/XML 结构与本套测试的有限子集往返。
- G04 母版/版式/主题编辑、G05 放映/演讲者视图/备注视图、G06 图片裁切/原生表格、G07 动画/切换、G08 媒体/交换、批注/修订/外部链接/宏均未实现；无 GUI/输入法/剪贴板/录屏；无 Windows/Linux、并发、大文件/PLAN 第 27 节 P95 性能门槛。
- `slides.presentation.v1` 为内部初始 schema，未改冻结 contracts；PPTX 重开不携带来源历史，来源追踪基于形状内绑定/摘要/图像快照（`versionAvailable=true`），后续发布/刷新仍只更新动态对象。
- PPTX 参考夹具 `复制预览.pptx` 因含外链图片关系被显式拒绝（`unsupported_capability/external_links`），夹具未改；这是明确有限降级而非静默丢外链。

## 5. 交接与回退

- `tasks.json`：MOD-G 置 REVIEW（owner 我，工单 MOD-G-build-01，evidence 14 项，reviewer 空，current 保持 MOD-G），不置 DONE；MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE；HANDOFF 顶部加 MOD-G 交付条目，STATUS 由 `check.py --sync` 重建。
- 复核：全新临时目录运行 `tests/slides/run_tests.py`（预期 57/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-04、README/WORKLOG；确认无 GUI/Office/helper 进程与夹具/受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/slides/`、`adapters/slide_formats/`、`tests/slides/`、`tools/slides/`、`docs/workstation/evidence/MOD-G/`；恢复 `tasks.json` MOD-G 为 TODO（owner/evidence/blocker/reviewer 清空，resume 还原「验证页、形状和占位的稳定 ID」），删除 HANDOFF 顶部 MOD-G 条目并运行 `check.py --sync`；既有文件/旧证据/正式应用/夹具未改，回退不影响 M1。
