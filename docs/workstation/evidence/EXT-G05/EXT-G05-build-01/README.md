# EXT-G05-build-01 证据入口（PowerPoint 放映、演讲者视图与备注隔离 / G05 扩展）

工单：EXT-G05「PowerPoint 放映、演讲者视图与备注隔离（G05 扩展）」（phase EXT，role 演示，depends MOD-G/EXT-G04/GAP-01；scope“editors/slides、放映与演讲者视图模型（从 GAP-01 子卡 GAP-EXT-powerpoint-G05-macos-arm64 立卡）”；accept“G05 通过：从当前页放映，切至演讲者视图；观众视图不含备注，退出回到原页”；resume“在 editors/slides 增量实现从当前页放映、导航、观众/演讲者双视图（观众视图不含备注）、退出回到原页与不改编辑态/快照兼容（保持 tests/slides 57/0、ext_g04 26/0 与既有回归）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-G05-build-01）。

路线：在既有 `editors/slides/` 增量实现内部无头 G05：新增 `editors/slides/show.py`（纯标准库 `copy`：show 视图/tick 参数校验、`G05_PROFILE`/11 项能力报告 6/2/1/2/外部未验报告 verified=false 8 features all false）；最小修改 `editors/slides/session.py`（瞬态 show 状态、start_show 从当前选中/首个/显式页、导航 next/prev/goto/first/last 及别名与边界、观众视图白名单构造严格不含备注、演讲者视图当前备注/notesId/nextSlide/切换模式/tick、退出恢复原页与选择、重复放映、放映期只读保护 show_active、瞬态快照/旧 15 键/G04 兼容、PACT 原子错误）与 `editors/slides/README.md`。既有 `show.py` 外的 `design.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、旧测试断言、全部既有守卫 runner 均未改（19 个 G04 守卫既有的 `ext_g04_scope` 仍精确覆盖 2 个实际变更 slides 文件，无需新增守卫段；`authorizedRegressionGuardOriginalHashes={}`）。新增 `tests/ext_g05`/`tools/ext_g05` 与 16 项证据。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/PowerPoint/WPS/LibreOffice/Office/双屏/投影/外部桌面软件/打印机/真实用户演示文稿或配置访问；测试只在全新临时 `--workdir`/`--out-dir`。设计与规则见 [ADR-26-slides-show-presenter-view.md](ADR-26-slides-show-presenter-view.md)；施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g05/run_tests.py --workdir "$TMP/w-g05" --out-dir "$TMP/o-g05"     # 22/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"        # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g04/run_tests.py --workdir "$TMP/w-g04" --out-dir "$TMP/o-g04"     # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"    # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"        # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f04/run_tests.py --workdir "$TMP/w-f04" --out-dir "$TMP/o-f04"     # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f05/run_tests.py --workdir "$TMP/w-f05" --out-dir "$TMP/o-f05"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f06/run_tests.py --workdir "$TMP/w-f06" --out-dir "$TMP/o-f06"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"      # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea4" --out-dir "$TMP/o-ea4"     # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a05/run_tests.py --workdir "$TMP/w-ea5" --out-dir "$TMP/o-ea5"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-ea6" --out-dir "$TMP/o-ea6"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-pri" --out-dir "$TMP/o-pri"       # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-ec4" --out-dir "$TMP/o-ec4"     # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py --workdir "$TMP/w-ec5" --out-dir "$TMP/o-ec5"     # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-ec6" --out-dir "$TMP/o-ec6"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-con"                           # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-lnk"                               # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-sh" --out-dir "$TMP/o-sh"         # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"         # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"       # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"         # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"  # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-pl" --out-dir "$TMP/o-pl"         # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"        # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-sta" --out-dir "$TMP/o-sta"  # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"      # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"        # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"        # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"     # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"         # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fio" --out-dir "$TMP/o-fio"      # 31/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"               # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                     # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。G05 未下载/安装依赖、未联网、未启动任何 GUI/PowerPoint/WPS/LibreOffice/Office/打印机/双屏/投影/外部桌面软件、未读写真实用户文档/配置；合成数据与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/slides/show.py`（新增）；`editors/slides/{session.py,README.md}`（最小修改，2 个允许文件）；`design.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats` 未改；既有全部守卫 runner 未改。
- 测试：`tests/ext_g05/run_tests.py`（仅标准库薄入口）+ `tests/ext_g05/README.md`；`tools/ext_g05/run_ext_g05_tests.py`（22 断言：B01–B04、S01–S03、N01–N02、A01–A02、P01–P02、E01–E02、R01–R03、U01–U02、K01–K02）+ `tools/ext_g05/README.md`。
- 守卫：无需透明同步；19 个 G04 守卫既有 `ext_g04_scope` 精确覆盖 2 个 slides 文件；27 个既有守卫 runner（含 ext_g04）全部保持原散列在 prestate 保护内。
- 交接：`tasks.json` EXT-G05 置 REVIEW（owner 我、evidence 16 项、reviewer/blocker 空、current 保持 EXT-G05；46 任务，DONE 41、REVIEW 1、TODO 4；其余 45 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 开始放映（显式/当前选中/默认/错误/重复） | 显式中间页 `start_show(ids[1])`：`showId=show1`、`mode=view=audience`、`origin/start=ids[1]`、`originIndex/startIndex=1`、`currentIndex=1`、`slideNumber=2`、`totalSlides=3`、`slideOrder=ids`、`elapsedSeconds=0`，快照/version/undo/selection 不变；`select_shapes` 在第二页后无参 `start_show()` 从第二页开始，退出恢复选择；无选择从第一页；显式从第三页；空演示 `show_no_slides`、缺失页 `slide_not_found`、非法参数 `invalid_show_start`、已放映 `show_already_active`、未活动视图/导航/退出/tick `show_not_active` 全 PACT 原子；退出后再映生成 show2/show3 | `03-g05-start-navigation.json`、S01–S03 |
| 2. 放映导航与边界 | 4 页 start index1：next→2→3，末页 next `noChange=true` 停 3；prev→2→1→0，首页 prev `noChange=true` 停 0；`show_last/first` 别名及重复边界 `noChange`；`goto_slide(slide_id)`/`show_goto(index)` 与同目标 `noChange`；presenter 模式导航保持 presenter；8 类非法 goto（无参/双参/坏 id/缺失/负越界/大越界/bool/字符串 index）原子；`move_slide` 后下一轮 `show2` 的 `slideOrder` 为新顺序并导航正确；导航不改快照/版本/撤销/选择 | `03-g05-start-navigation.json`、N01–N02 |
| 3. 观众视图严格不含备注（核心验收） | 当前页观众视图含 slideId/index/slideNumber/total/layout/master/尺寸 4:3/theme2 与 G04 同步后的可见 shapes（标题文本、x=123456 本地覆盖、颜色 #FF0000、字体 PingFang SC Semibold、body 文本）；递归键扫描无 notes/notesId/notesText/speakerNotes/nextSlide/elapsedSeconds/timer/speaker；全部 4 页（含空备注、300 字符长备注、中文、emoji、唯一标记）的备注文本在任何页面观众视图 JSON/任意字符串中零命中；不同页可见文本/页码正确；presenter 模式下观众视图仍安全无备注/下一页/计时 | `04-g05-audience-view-no-notes.json`、A01–A02 |
| 4. 演讲者视图（备注/下一页/模式/计时） | 默认 audience 下 `get_presenter_view` 拒绝 `show_not_presenter_view`；`enter_presenter_view`/`switch_to_presenter` 后 state/view mode=presenter；presenter 首屏当前 `notesText/notesId` 精确、当前页 shapes 安全、nextSlide `{slideId,index,slideNumber,title}`；导航第二页 notesText/nextSlide 更新，末页 nextSlide=null；presenter 状态不泄露其他页备注；切回 audience 后 presenter 再次拒绝；`tick()` 确定性 0→1→6（`tick(0)` 不变），仅 presenter/state 显示 elapsedSeconds，观众视图无计时；非法 tick/视图错误原子且 elapsed/模式不变 | `05-g05-presenter-view-notes-next.json`、P01–P02 |
| 5. 退出回到原页/恢复选择/重复放映/只读保护 | 从选中第二页无参开始→导航到第 4 页→切 presenter→tick→exit：`active=false/mode=view=showId=null/exited=true/exitedShowId=show1/origin=restored=current=ids[1]/index1/slideNumber2`，selection 恢复、快照/version/undo 不变；`get_show_state` inactive 保留 restored/current，`get_show_view` null；非活动 exit `show_not_active`；再映 `show2` 从第三页、`show3` 从第四页并恢复原选择；显式从第二页无选择 start：10 类编辑/选择/undo/redo/publish/refresh/theme 均 `show_active` 且快照/放映态/版本/undo 不变；退出后 set_notes 成功并 undo 成功 | `06-g05-exit-origin-restore.json`、E01–E02 |
| 6. 瞬态快照/旧兼容/G04 兼容/导出重开 | 放映前/中/导航/切视图/tick/退出 `to_snapshot`、`snapshot_json`、`export_snapshot` 逐字段一致；快照无 show 键、未用 G04 旧 15 键、使用 G04 `design` 不变；`from_snapshot` 重开会话 inactive 并可重新 show1，重开快照相同；放映中 export 与基线一致且重开 inactive/备注保留/可再映；G04 主题 theme2/多母版/图文版式/本地覆盖（x=222222、#00AAFF、宋体放映）/仅标题版式孤儿 `orphan=true` 与 4:3 尺寸在观众和演讲者视图正确呈现，退出/重开不改 `design`/版式/形状/备注/版本 | `07-g05-transient-snapshot-compat-errors.json`、R01–R03 |
| 7. Unicode/空/长备注/确定性/错误语料 | 中文/emoji 标题与备注、357 字符长备注、空备注 `notesText=""`、JSON clean；两轮独立同参会话观众/演讲者视图一致；单页 next/prev 均 `noChange=true`、presenter next=null、exit 回 0 页；U02 汇总 53 条记录错误（3 code/12 reason）全部 PACT 1.0.0 ErrorResponse Schema 合法、allCleanJson=true、每次快照/版本/撤销栈/选择/放映态/show_seq 原子不变 | `08-g05-unicode-boundary-errors.json`、U01–U02、B03 |
| 8. 能力差异/外部未验/PPTX 降级 | `g05_capability_report()` profile `powerpoint-show-presenter-g05-headless`、task EXT-G05/catalogId G05/gapCardId `GAP-EXT-powerpoint-g05-macos-arm64`、11 项 summary 6/2/1/2、unsupportedCodes 3 项、copy 隔离；外部报告 `verified=false`、8 features 全 false、未下载/安装/启动声明与 nativeFormats 5 项；含 G04+备注导出 `serialize_snapshot` 两次字节/散列一致 warnings=[]，parts 含 slides+notesSlide1/2，备注唯一标记在 notesSlide XML 不在 slide XML；`open_bytes` 重开无 show、会话 inactive、观众视图仍无备注 | `09-g05-capabilities-external.json`、K01–K02 |
| 9. 边界/守卫/全量回归 | prestate 1654 受保护旧文件 0 差异；2 允许 slides 文件实际变更；`authorizedRegressionGuardOriginalHashes={}`；27 个既有守卫 runner（含 19 个 G04 守卫 `ext_g04_scope` 标记保留）0 改动；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；其余 45 任务未改；全部既有套件/m1/arch/check 结果见 `11-final-check.txt` | `00-pre-state.json`、`10-boundary-guard.json`、`11-final-check.txt` |

## 证据文件（16 个）

`00-pre-state.json`（改代码前捕获：protectedTree 1654、允许 slides 2 文件原散列、19 个 G04 守卫与其余守卫均在保护内、authorizedRegressionGuardOriginalHashes 空、夹具 7、contracts 56、catalog SHA/104、G04→G05 任务 46/current EXT-G05/DONE41/TODO4、gapCard、新路径改前不存在）；`01-env-and-files.txt`；`02-ext-g05-tests.json` + `.txt`；`03-g05-start-navigation.json`；`04-g05-audience-view-no-notes.json`；`05-g05-presenter-view-notes-next.json`；`06-g05-exit-origin-restore.json`；`07-g05-transient-snapshot-compat-errors.json`；`08-g05-unicode-boundary-errors.json`；`09-g05-capabilities-external.json`；`10-boundary-guard.json`；`11-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-26-slides-show-presenter-view.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 放映、演讲者控制台/双屏投影输出、备注显示隔离、退出恢复对拍、完整原生 PPTX 放映设置/notes-master 部件写盘、动画切换/批注工具、真实 GUI/双屏/目视验收均未验；未下载/安装/启动任何桌面软件/GUI/双屏/投影/显示驱动/打印机，未读写真实用户演示文稿/配置。能力报告 6/2/1/2、外部报告 `verified=false`。
- 限制：单会话逻辑视图；无真实第二屏/全屏窗口/渲染/转场/激光笔/演讲者控制台 UI；`tick` 确定性整数计时非墙钟；无逐页计时/暂停/排练计时；观众视图白名单构造不含 notes/nextSlide/计时；演讲者视图仅 presenter 模式可读；`show_active` 期间拒绝编辑/选择/undo/redo/发布刷新；PPTX 适配器未改，仅保持备注部件与旧往返，不写放映设置或真实演讲者视图。
- 交接/独立复核：`tasks.json` EXT-G05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G05-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current=EXT-G05；46 任务，DONE 41、REVIEW 1、TODO 4）。复核请按上方命令全新临时目录串行复跑 `tests/ext_g05`（22/0、A/B 与证据一致）、`tests/slides` 57/0、`tests/ext_g04` 26/0、`tests/document` 47/0、`tests/demo01` 35/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`tests/ext_f06` 27/0 及全部既有套件/m1/arch/check 三模式；抽查 02–11、ADR-26、README/WORKLOG，重点核对从当前选中/显式页开始、导航顺序/首尾边界/goto 错误原子、观众视图键与全页备注标记零泄露（含 presenter 模式下）、演讲者当前备注/下一页/末页 null/模式切换与 tick 确定性、退出恢复原页/选择/重复放映与 `show_active` 只读保护、瞬态快照/旧 15 键/G04 兼容/导出重开 inactive、53 条 PACT 错误与原子、能力 6/2/1/2/external verified=false、PPTX notesSlide 备注隔离与 slide XML 不含备注、守卫 0 改动/prestate 1654 与夹具/contracts/catalog 0 变化/无残留；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/slides/show.py`、`tests/ext_g05/`、`tools/ext_g05/`、`docs/workstation/evidence/EXT-G05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；恢复 `tasks.json` EXT-G05 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/45 项任务未改，守卫未改无需回退。
