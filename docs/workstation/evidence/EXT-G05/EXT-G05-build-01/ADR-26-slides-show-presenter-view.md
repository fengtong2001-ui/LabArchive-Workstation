# ADR-26　PowerPoint 放映、演讲者视图与备注隔离（EXT-G05）

- 工单：EXT-G05「PowerPoint 放映、演讲者视图与备注隔离（G05 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G05-build-01，2026-12-17）
- 范围：`editors/slides`（新增 `show.py`；最小修改 `session.py`/`README.md`）；`design.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、旧测试断言、全部既有守卫 runner 均未改（无需新增守卫透明段）。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

GAP-01 子卡 `GAP-EXT-powerpoint-G05-macos-arm64`（catalogId `G05`，P1）要求“从当前页放映，切至演讲者视图；观众视图不含备注，退出回到原页”。MOD-G/G04 已具备页、占位符、主题/多母版/多版式、备注 `notes.text/notesId`、快照/undo，但无放映状态机、观众/演讲者视图、备注隔离与退出恢复。本卡在纯标准库、无头、无真实 PowerPoint/WPS/GUI/双屏条件下增量实现确定性放映/导航/双逻辑视图/备注隔离/退出恢复/瞬态快照兼容/只读保护/能力差异与外部未验报告，保持 `tests/slides` 57/0、`tests/ext_g04` 26/0、demo02/demo03 与旧快照/PPTX 适配器兼容。

## 2. 关键决定

### D1. 瞬态放映状态与生命周期

- 会话新增瞬态 `self.show=None`、`self.show_seq=0`、`self._last_show_exit=None`；不进入 `to_snapshot()`/`export_snapshot()`/`from_snapshot`/`_state`/`_restore`/undo 栈，不改变 `presentation_version`、`slides`、备注、主题/版式/页面尺寸/选择（启动时保存 `originSelection`/`originSelectionSlideId` 并在退出恢复）。重开会话 `self.show=None`，`get_show_state().active=false`。
- `start_show(from_slide_id=None)`：空演示 `validation_failed/show_no_slides`；显式非空字符串且存在（非法类型/空 `invalid_show_start`，不存在 `not_found/slide_not_found`）；未给时优先有效 `selection_slide_id`，否则第一页。记录 `showId="show%d" % show_seq`（同会话单调 `show1/show2/...`，重开快照后会话新计数器重新 show1）、`active=true`、`mode="audience"`、`originSlideId/originIndex`、`startSlideId/startIndex`、`currentSlideId/currentIndex`、`slideOrder`（开始时顺序快照）、`totalSlides`、`elapsedSeconds=0`，并保存 `originSelection/originSelectionSlideId`。已放映再次 start 拒绝 `invalid_request/show_already_active`，不重置任何字段。
- 放映期间只读：`_perform_change` 顶部拦截所有经它执行的编辑（页/形状/文本/备注/主题/母版/版式/覆盖/尺寸等），`select_shapes`/`clear_selection`、`undo`/`redo`、`publish_source`/`refresh_dynamic` 也直接返回 `invalid_request/show_active`；均不产生版本/撤销栈/快照/放映态变化。只读查询与 G05 导航/视图/计时/退出允许。退出后编辑、选择、撤销重做恢复可用。

### D2. 导航、顺序与边界

- `show_next()`/`show_prev()`/`show_goto(slide_id=None,index=None)`/`show_first()`/`show_last()` 及别名 `next_slide`/`prev_slide`/`goto_slide`/`first_slide`/`last_slide` 均基于 `show.slideOrder`（放映中禁止编辑；下一次放映取当时的页顺序，`move_slide` 后生效）。
- `next` 在末页、`prev` 在首页停留并返回 `noChange=true`；`show_goto` 必须恰给 slideId 或 0 基 index（均缺/都给出 `invalid_show_target`，slideId 非空串校验，index 非 bool 整数否则 `invalid_show_index`，越界 `show_index_out_of_range`，未知 slideId `not_found/slide_not_found`，存在但不在放映顺序 `show_target_not_found`）；同目标返回 `noChange=true`。全部导航不改模式（presenter 保持 presenter）、内容、版本、快照、撤销栈、选择。
- 未活动时导航/切换视图/观众/演讲者/退出/tick 统一 `invalid_request/show_not_active`；`get_show_state`/`get_show_view` 未活动时仍返回安全 inactive 结构。

### D3. 观众视图（严格不含备注）

- `get_audience_view()`/`audience_view()` 每次按 `show.currentSlideId` 现场构造全新纯 JSON，不复制 `self.slides` 页对象：键仅 `sessionId`（信封）/`active=true`/`mode="audience"`/`view="audience"`/`showId`/`slideId`/`index`/`slideNumber`/`totalSlides`/`layoutId`/`masterId`/`slideWidth`/`slideHeight`/`themeId`/`shapes`。`shapes` 由 `_public_shape` 构造（含 zIndex/几何/段落文本/有效 G04 样式/本地覆盖/孤儿标记/组合子形状），不引用 `slide.notes`，不包含 `notes/notesId/notesText/speakerNotes/nextSlide/elapsedSeconds/timer/speaker` 等键，不包含演讲者专用下一页/计时数据。即使 `show.mode=="presenter"`，观众视图仍返回同一安全结构与 `mode="audience"`，不泄露备注。

### D4. 演讲者视图、模式切换与确定性计时

- 默认 start 后 `mode="audience"`；`set_show_view("audience"|"presenter")`（非法 `invalid_show_view`；同模式 `noChange=true`；别名 `enter_presenter_view`/`switch_to_presenter`/`enter_audience_view`/`switch_to_audience`）只更新 `show.mode`；`get_show_state()`/`get_show_view()` 返回 active/mode/view/showId/origin/start/current/slideNumber/total/slideOrder/elapsedSeconds；退出后 mode/view/showId 清空。
- `get_presenter_view()`/`presenter_view()` 仅在 active 且 `mode=="presenter"` 时可用；audience 模式返回 `invalid_request/show_not_presenter_view`。presenter payload 包含当前页观众安全预览（与 `_audience_slide_payload` 相同形状/页面键）+ 当前页 `notesText`（空备注为 `""`）与 `notesId` + `nextSlide`（非末页为 `{slideId,index,slideNumber,title}`，末页 `null`；不包含下一页备注）+ `originSlideId/originIndex/startSlideId/startIndex` + `elapsedSeconds`。备注文本只出现在 presenter 视图当前页 `notesText`，不出现在观众视图/快照/其他页预览。
- `tick(seconds=1)` 仅在 active 时可调用；整数 0..86400 非 bool（否则 `invalid_show_tick`）；仅递增 `show.elapsedSeconds`，不读系统时钟/随机/墙钟，不写快照/版本/撤销栈；观众视图不含计时，presenter/state 显示。

### D5. 退出回原页、恢复选择与重复放映

- `exit_show()` 非活动返回 `show_not_active`；成功恢复启动时保存的 `originSelection`/`originSelectionSlideId`（无选区时保持空/None），清除 `self.show` 并记录 `_last_show_exit={showId,originSlideId,originIndex}`。返回 `active=false`、`mode/view/showId=null`、`exited=true`、`exitedShowId`、`originSlideId/originIndex`、`restoredSlideId/restoredIndex`（原页）、`currentSlideId/currentIndex/slideNumber`（原页）、`selection/selectionSlideId`；随后 `get_show_state()` inactive 且保留 restored/current 原页信息，`get_show_view()` mode/view/showId null。退出不改快照/版本/撤销栈/内容/备注；再次 start 生成 `show2/show3` 且可换起点；单页 next/prev 均 `noChange=true`。

### D6. 瞬态快照、旧兼容与 G04 联动

- 放映前/中/导航/切换/tick/退出 `to_snapshot()`、`snapshot_json()`、`export_snapshot()` 逐字段/字节一致；快照无 `show/showId` 等下划线键，未用 G04 仍精确旧 15 键，使用 G04 时 `design`/母版/版式/本地覆盖/孤儿/尺寸不变；`from_snapshot` 重开会话 inactive 且可重新 `show1`。
- 观众/演讲者视图读取 G04 同步后的有效形状：主题色/字体继承、版式几何、本地覆盖、孤儿 `orphan/orphanReason`、页面尺寸（4:3）一致；放映/退出不改 `design` 或 G04 状态；`tests/slides` 旧行为全部保持。

### D7. 错误与原子性

- 所有 G05 错误走 `_err` 返回 PACT 1.0.0 `ErrorResponse`（冻结 code `validation_failed`/`not_found`/`invalid_request`，稳定 reason 如 `show_no_slides`/`show_already_active`/`show_not_active`/`invalid_show_start`/`slide_not_found`/`invalid_show_target`/`invalid_show_index`/`show_index_out_of_range`/`show_target_not_found`/`invalid_show_view`/`show_not_presenter_view`/`invalid_show_tick`/`show_active`）。错误前后校验快照、版本、undo/redo 栈、`show` 深度状态、`show_seq`、选择、`_last_show_exit` 完全一致。U02 语料 53 条错误（3 code/12 reason）全部 Schema 合法、JSON clean、原子。

### D8. 能力差异与外部未验

- `show.py` 提供 `G05_PROFILE`（profileId `powerpoint-show-presenter-g05-headless`、task `EXT-G05`、catalogId `G05`、gapCardId `GAP-EXT-powerpoint-G05-macos-arm64`、`notRealDesktopAcceptance=true`）、`G05_CAPABILITIES` 11 项：`supported=6`（开始/导航边界/观众严格备注隔离/演讲者当前备注下一页模式切换/退出恢复重复放映/瞬态快照 G04 只读保护）、`limited_degradation=2`（单会话逻辑视图无真实双屏窗口投影渲染动效；确定性 tick 非墙钟）、`unsupported=1`（真实 PowerPoint/WPS 放映控制台、双屏、原生放映设置部件）、`unverified_external=2`（真实 PowerPoint/WPS 放映/备注隔离/退出恢复对拍；真实 GUI/双屏/目视验收）；`unsupportedCodes` 3 项；`g05_capability_report()`/`g05_profile_info()` copy 隔离。
- `G05_UNVERIFIED_EXTERNAL`/`g05_unverified_external_report()`：`verified=false`，8 features（PowerPoint/WPS 放映导航、演讲者控制台、观众备注隔离、双屏/投影、原生 PPTX 放映设置回写、目视验收）全 false，policy/softwareStatement/noLaunchStatement/requiredForVerification 声明未下载/安装/启动任何桌面软件/GUI/双屏/投影/显示驱动，未读写真实演示文稿/配置；nativeFormats `[".pptx",".ppsx",".ppt",".dps",".odp"]`。

### D9. PPTX 适配器与备注兼容

- `adapters/slide_formats` 未改：快照/导出无 show 状态，旧最小母版/版式/主题/notesSlide 部件保持；K02 验证含 G04+备注的导出 `serialize_snapshot` 两次字节/散列一致、warnings=[]、parts 含 slides+notesSlide；备注唯一标记仅存在于 `ppt/notesSlides/notesSlide*.xml` 而不在 `ppt/slides/slide*.xml`；`open_bytes` 重开无 show 字段且会话 inactive，观众视图仍不含备注。真实放映/双屏/演讲者控制台及原生幻灯片放映设置/notes-master 部件写盘未实现/未验，已登记 unsupported/unverified。

### D10. 边界与守卫（无需修改守卫）

- 改代码前捕获 `00-pre-state.json`：`protectedTreeFileCount=1654`（排除任务文档 `tasks.json/HANDOFF.md/STATUS.md`、新证据 `docs/workstation/evidence/EXT-G05`、2 个允许修改既有 `editors/slides/{README.md,session.py}`；不排除任何既有守卫）；`allowedScopeOriginalHashes` 2 文件原散列；`authorizedRegressionGuardOriginalHashes={}`；参考夹具 7、contracts 56、catalog SHA `0ece6bac…`/104 行、G04→G05 任务 46/current EXT-G05/DONE41/TODO4、gapCard `GAP-EXT-powerpoint-G05-macos-arm64`、新路径 `show.py`/`tests/ext_g05`/`tools/ext_g05` 改前不存在。
- G05 仅改 2 个已有 slides 文件（仍相对既有 19 个 G04 守卫各自 prestate 实际变化且被其 `ext_g04_scope` 精确覆盖）并新增 `show.py`/tests/tools；全部 27 个既有 tools 守卫 runner（含 19 个带 `ext_g04_scope` 的 G04 守卫、ext_g04 及 7 个其他守卫）保持原散列在 prestate 保护内 0 差异，故未改任何守卫 runner、未新增 `ext_g05_scope`，`authorizedRegressionGuardOriginalHashes` 为空。`tests/ext_g05` B03 验证 prestate 1654 受保护旧文件 0 差异、2 允许文件实际变更、27 既有守卫 0 改动且 19 个 G04 守卫 `ext_g04_scope` 标记保留、参考夹具/contracts/catalog/gap/tasks/新路径边界。

## 3. 备选方案与否决理由

1. **把放映态写入快照/撤销栈**：否决。放映是瞬态播放状态；写入会破坏旧 15 键/G04 design/重开 inactive/快照逐字段一致要求；采用会话瞬态属性、不参与序列化与 undo。
2. **演讲者备注与页码/计时只存在 presenter 视图，但演讲者视图在 audience 模式也可查询**：否决。为保证“备注只出现在演讲者视图”强隔离，`get_presenter_view` 在 audience 模式直接拒绝 `show_not_presenter_view`；观众视图在任意模式均现场构造无备注安全结构。
3. **观众视图直接返回 `_public_slide(slide)` 后删除 notes 键**：否决。易漏字段/未来扩展泄露；改为从白名单现场构造，并用递归键名扫描+全部页备注字符串标记扫描验证。
4. **导航越界抛错或循环**：否决。采用停留并 `noChange=true`，明确且不产生错误；非法输入/越界 goto 仍返回稳定错误。
5. **放映期间允许编辑并在退出恢复**：否决。会引入冲突/顺序/备注/主题同步复杂度；采用只读保护 `show_active`，退出后编辑正常。
6. **使用系统时钟计时/随机 showId**：否决。A/B 输出不确定；采用 `tick(seconds)` 显式整数累计与 `show_seq` 确定性 showId。

## 4. 后果与限制

- 正面：纯标准库、确定性、无墙钟/随机/文件系统/GUI；观众备注严格隔离（页/键/字符串/PPTX XML 全链路验证）；退出恢复/重复放映/只读保护/旧快照与 G04 兼容闭环；旧测试与守卫零改动。
- 限制：单会话逻辑视图，无真实双屏/窗口/渲染/转场/激光笔/演示者控制台；tick 无墙钟精度/暂停/分页计时；无真实放映设置/notes-master 原生部件；PPTX 仅序列化备注部件且观众视图不读备注；真实外部重开/放映/备注隔离/退出恢复未验。
- 回退：删除 `editors/slides/show.py`、`tests/ext_g05/`、`tools/ext_g05/`、`docs/workstation/evidence/EXT-G05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；恢复 `tasks.json` EXT-G05 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/45 项任务未改，守卫未改无需回退。
