# EXT-G05-build-01 施工记录（WORKLOG）

工单：EXT-G05「PowerPoint 放映、演讲者视图与备注隔离（G05 扩展）」（phase EXT，role 演示，depends MOD-G/EXT-G04/GAP-01；scope「editors/slides、放映与演讲者视图模型（从 GAP-01 子卡 GAP-EXT-powerpoint-G05-macos-arm64 立卡）」；accept「G05 通过：从当前页放映，切至演讲者视图；观众视图不含备注，退出回到原页」；resume「在 editors/slides 增量实现从当前页放映、导航、观众/演讲者双视图（观众视图不含备注）、退出回到原页与不改编辑态/快照兼容（保持 tests/slides 57/0、ext_g04 26/0 与既有回归）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-G05 卡（开工 TODO，owner/evidence 空，current=EXT-G05，46 任务/DONE41/TODO4）、GAP-01 子卡 `GAP-EXT-powerpoint-G05-macos-arm64`（P1，catalogId G05，capability 放映与备注，operation「从当前页放映，切至演讲者视图」，passCondition「观众视图不含备注，退出回到原页」）、`catalog.tsv` G05 行、`contracts/` 1.0.0、`editors/slides/{README,session,design,show?,envelope,imaging,__init__}.py`（G04 后现状）、`tests/slides` 57/0、`tests/ext_g04` 26/0、`tools/slides`、`tools/ext_g04`、`adapters/slide_formats` 只读了解 notes/PPTX 限制。
2. 边界：新增 `editors/slides/show.py`；最小修改 `editors/slides/{session.py,README.md}`（2 个允许文件）；不改 `design.py`/`envelope.py`/`imaging.py`/`__init__.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/prestate、旧测试断言、任何守卫 runner；不提交/推送；无第三方库/下载/安装/联网/GUI/PowerPoint/WPS/LibreOffice/Office/双屏/投影/外部桌面软件/真实文档配置。
3. 置 EXT-G05 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G05-build-01，2026-12-17）），current 保持 EXT-G05；`check.py --sync`/无参/`--baseline` 均 0（OK 46 tasks, 104 cases, current EXT-G05；BASELINE MATCH 122）。
4. 修改任何代码前捕获 `00-pre-state.json`：`protectedTreeFileCount=1654`（排除任务文档 `tasks.json/HANDOFF.md/STATUS.md`、新证据 `docs/workstation/evidence/EXT-G05`、2 个允许 slides 文件；**不排除任何既有守卫**）；`allowedScopeOriginalHashes` 2 文件原散列（README `23398aac…`, session `2f31e448…`）；`authorizedRegressionGuardOriginalHashes={}`（预计无需改守卫）；参考夹具 7；contracts 56 diff []；catalog SHA `0ece6bac…`/104 行；gapCard `GAP-EXT-powerpoint-G05-macos-arm64`；tasksState 46/ACTIVE1/DONE41/TODO4/current EXT-G05；新路径 `show.py`/`tests/ext_g05`/`tools/ext_g05`/新证据改前不存在；branch main/head c0e...（以 00 原文为准）。
5. 守卫判断：G05 仅改既有 2 个 slides 文件且它们仍相对既有 19 个 G04 守卫各自 prestate 变化（仍被既有 `ext_g04_scope` 覆盖）、新增 `show.py` 等不在任何旧 prestate 中；27 个既有 tools 守卫 runner（含 19 个 G04 守卫与 `tools/ext_g04` 自身）全部保持原散列在 prestate 保护内。故无需新增 `ext_g05_scope`、不改任何守卫 runner；B03 验证 prestate 1654 0 差异、2 允许文件变更、27 既有守卫 0 改动且 19 个 G04 守卫标记仍在。

## 2. 实现与设计要点

1. **`editors/slides/show.py`（新增，纯标准库 `copy`）**：`SHOW_VIEWS=("audience","presenter")`、`MAX_TICK_SECONDS=86400`、`ShowError(ValueError)`；`normalize_show_view`、`normalize_show_tick`（非 bool 整数 0..86400）；`G05_PROFILE`（`powerpoint-show-presenter-g05-headless`/EXT-G05/G05/`GAP-EXT-powerpoint-G05-macos-arm64`/notRealDesktopAcceptance true）、`G05_CAPABILITIES` 11 项（supported 6：开始/导航/观众隔离/演讲者视图/退出恢复/瞬态快照 G04 兼容只读保护；limited_degradation 2：单会话逻辑视图无真实双屏渲染、确定性 tick 非墙钟；unsupported 1：真实 PowerPoint/WPS 放映控制台/双屏/原生放映设置；unverified_external 2：真实放映/备注隔离/退出恢复对拍、GUI/双屏/目视验收）、`g05_profile_info`/`g05_capability_report`（summary 6/2/1/2、total 11、3 unsupportedCodes、disclaimer）、`G05_UNVERIFIED_EXTERNAL`（verified false/8 features 全 false/nativeFormats 5 项/policy/softwareStatement/noLaunchStatement/requiredForVerification）、`g05_unverified_external_report`。
2. **`editors/slides/session.py`**：
   - `self.show=None`、`self.show_seq=0`、`self._last_show_exit=None` 瞬态；不进入 `_state`/`_restore`/`to_snapshot`/`export_snapshot`/`from_snapshot`；`start_show` 前校验空演示/参数/未知页/重复活动；从 `selection_slide_id`（有效）否则首或显式页开始，记录 showId/origin/start/current/slideOrder/total/elapsed=0/原始选择；`get_show_state`/`get_show_view` active/inactive 统一结构。
   - 导航 `show_next`/`show_prev`/`show_goto(slide_id|index)`/`show_first`/`show_last` + 别名 `next_slide`/`prev_slide`/`goto_slide`/`first_slide`/`last_slide`；首尾停留 `noChange=true`；非法目标/索引/缺失页稳定 PACT；presenter 模式保持。
   - 观众视图 `get_audience_view`/`audience_view`：`_audience_slide_payload` 通过 `_public_shape` 白名单现场构造 shapes/页面信息/主题/尺寸，不读取 `slide.notes`，无 `notes/notesId/notesText/speakerNotes/nextSlide/elapsedSeconds/timer/speaker` 键；即使 presenter 模式也返回安全 audience payload。
   - 演讲者视图：`set_show_view`/`enter_presenter_view`/`switch_to_presenter`/`enter_audience_view`/`switch_to_audience`；`get_presenter_view`/`presenter_view` 仅 presenter 模式可用，包含当前页安全预览 + 当前 `notesText`（空串）/`notesId` + `nextSlide{slideId,index,slideNumber,title}`（末页 null，不含下一页备注）+ origin/start + `elapsedSeconds`；`tick(seconds=1)` 确定性累计；`exit_show` 恢复 `originSelection`/`selectionSlideId`、清 show、记录 `_last_show_exit`，返回 exited/showId/restored/current/selection 与 inactive 状态；inactive `get_show_state` 保留 restored 原页，get_show_view null。
   - 只读保护：`_show_active_error()` 用于 `_perform_change`、`undo`/`redo`、`select_shapes`/`clear_selection`、`publish_source`/`refresh_dynamic`，返回 `invalid_request/show_active`；所有 G05 API 错误走 `_err` PACT；`g05_capability_report`/`g05_unverified_external_report` 会话方法。
3. **`editors/slides/README.md`**：接口列表加 G05 API 与 show.py；限制段更新为 G05 内部无头已实现、真实放映/控制台/双屏未验；新增 G05 章节（状态瞬态/开始/只读保护/导航边界/观众严格无备注/演讲者视图/退出恢复/能力 6/2/1/2/external false/PPTX 降级）。
4. **测试与证据**：`tests/ext_g05/run_tests.py` 薄入口 + README；`tools/ext_g05/run_ext_g05_tests.py` 22 断言（B01–B04、S01–S03、N01–N02、A01–A02、P01–P02、E01–E02、R01–R03、U01–U02、K01–K02）+ README；输出 02 + 03–10；16 项证据。

## 3. 自测失败与修正（保留记录）

1. **首轮自测在 audience 测试处 TypeError**：`audience_scan` 形参为 `note_markers`，多处调用误写 `notes=`（6 处）导致 `run_audience_tests` 崩溃；修正所有调用为 `note_markers=`，未改变扫描逻辑。
2. **B03 守卫数/标记断言错误**：初稿把 `guard_files` 统计为 28（含新建 `tools/ext_g05/run_ext_g05_tests.py`）并断言所有 runner 都含 `ext_g04_scope`（实际仅 G04 授权 19 个有，7 个其他旧守卫与 ext_g04 本身不含该段名或语义不同）。修正：排除 ext_g05 自身后既有守卫为 27 个；只对固定的 19 个 G04 守卫列表检查 `ext_g04_scope` 标记保留；保留 prestate 1654 全保护 diff=[]/授权哈希空/新路径不存在断言。
3. **S03 未活动 `get_show_view` 期望错误**：初稿把 `get_show_view()` 也放入未活动错误循环，但设计上它返回安全 inactive 结构（active=false/mode=null/showId=null）；修正为单独断言该状态，其他 6 个未活动导航/切视图/观众/演讲者/退出/tick 仍要求 `show_not_active`。
4. **N01 导航边界序列错误**：4 页从 index1 出发，next 两次到 index3，prev 两次到 index1，再 prev 只到 index0 尚未越过首页边界，初稿却期望 `noChange=true`；修正该步为正常移动并追加 `show_first()+show_prev()` 的首页边界 `noChange=true` 断言；同时 presenter 下在末页 `next_slide()` 停留末页 `noChange=true`（初稿误算成回到首页）修正期望并保留模式断言。
5. **R02 版本比较在退出后编辑之后读取**：初稿检查 `s2.presentation_version == ver_g04` 在 `edit_after` 成功之后求值，编辑已使版本 +1；修正为在 `edit_after` 前捕获 `ver_after_exit` 并与之比较，快照比较仍用退出时 `after_snap`。
6. **断言数补齐**：修正后为 21/0；增加 R03（放映中 `export_snapshot` 与基线一致、无 show 键、重开会话 inactive、备注保留并可重新 show1）后达 22/0；未弱化任何原有断言。
7. **既有回归**：修改后 `tests/slides` 57/0、`tests/ext_g04` 26/0 首轮 smoke 通过；最终全部 31 个既有套件逐项结果见 `11-final-check.txt`。

## 4. 验证结果

- `tests/ext_g05`：**22 PASS / 0 FAIL** exit 0（`SUMMARY EXT-G05 pass=22 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 exit0，02 去 `ranAt` 一致，03–10 场景 JSON A/B 逐字节一致且与证据一致、无绝对临时路径；53 条记录错误全部 PACT 1.0.0 `ErrorResponse` Schema 合法（3 code/12 reason，invalid=[]、allCleanJson=true），每次快照/版本/undo-redo/选择/show/show_seq 原子不变；观众视图全页备注标记/键递归扫描零命中，presenter 模式观众视图仍安全；R03 放映中 export 与基线一致且重开 inactive。
- 全部既有套件（最终检查逐项复跑）：`tests/slides` 57/0、`tests/ext_g04` 26/0、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`tests/ext_f06` 27/0、`tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a05` 23/0、`tests/ext_a06` 23/0、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c05` 24/0、`tests/ext_c06` 23/0、`tests/contracts` 97/0、`tests/links` 25/0、`tests/shell` 46/0、`tests/store` 27/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 46 tasks, 104 cases, current EXT-G05；BASELINE MATCH 122）。（完整输出以 `11-final-check.txt` 为准。）
- 边界：`00-pre-state.json` 1654 个受保护旧文件 0 差异；2 个允许 slides 文件实际变更；`authorizedRegressionGuardOriginalHashes={}`；27 个既有守卫 runner（含 19 个 G04 守卫）0 改动；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；其他 45 项任务未改；无 `__pycache__`/仓库残留；git index 空、未提交/推送；无残留测试启动 GUI/PowerPoint/WPS/Office/双屏/外部桌面/打印进程。
- 证据 16 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-g05-tests.json/.txt`、`03-g05-start-navigation.json`、`04-g05-audience-view-no-notes.json`、`05-g05-presenter-view-notes-next.json`、`06-g05-exit-origin-restore.json`、`07-g05-transient-snapshot-compat-errors.json`、`08-g05-unicode-boundary-errors.json`、`09-g05-capabilities-external.json`、`10-boundary-guard.json`、`11-final-check.txt`、`ADR-26-slides-show-presenter-view.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 或任何 GUI/外部桌面软件/双屏/投影/打印机驱动，不读写真实用户演示文稿/配置；真实放映/演讲者控制台/备注显示隔离/退出恢复对拍、完整原生 PPTX 放映设置与 notes-master 部件写盘、动画切换/批注工具、GUI/双屏/目视验收均未验/未实现。
- 仅内部无头单会话逻辑视图：无真实第二屏/全屏窗口/渲染/动效/演示者 UI；`tick` 确定性整数计时非墙钟/无暂停/分页计时；观众视图现场白名单构造无备注/下一页/计时；演讲者视图仅 presenter 模式可读；`show_active` 拒绝编辑/选择/撤销/发布；观众/导出/重开/PPTX 仅保留备注原件与逻辑隔离，未写真实放映设置。
- 未来若再改其他既有 slides 文件或守卫 runner，须按先例改前记录原散列/更新 prestate 与透明 scope 段。

## 6. 交接与回退

- `tasks.json`：EXT-G05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G05-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current 保持 EXT-G05），不置 DONE；其余 45 项任务定义/依赖/状态未改（46 任务，DONE 41、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-G05 条目；`STATUS.md` 由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_g05` 22/0 与 A/B 一致、`tests/slides` 57/0、`tests/ext_g04` 26/0、`tests/document` 47/0、`tests/demo01` 35/0 及全部既有套件/m1/arch/check；抽查 02–11/ADR-26/README/WORKLOG，核对当前选中/显式/默认开始、导航顺序/首尾边界/goto 错误原子、观众视图严格无备注与 presenter 模式安全、演讲者当前备注/下一页/末页 null/tick 确定性、退出恢复原页/选择/重复放映/show_active 只读保护、瞬态快照/旧 15 键/G04 兼容/导出重开 inactive、53 条 PACT 错误与原子、能力 6/2/1/2/external verified=false、PPTX notesSlide 备注隔离与 slide XML 不含备注、守卫 0 改动/prestate 1654/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/slides/show.py`、`tests/ext_g05/`、`tools/ext_g05/`、`docs/workstation/evidence/EXT-G05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；恢复 `tasks.json` EXT-G05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/45 项任务未改，守卫未改无需回退。
