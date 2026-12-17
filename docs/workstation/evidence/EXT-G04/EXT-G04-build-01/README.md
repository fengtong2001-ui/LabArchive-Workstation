# EXT-G04-build-01 证据入口（PowerPoint 主题、母版、版式与占位符 / G04 扩展）

工单：EXT-G04「PowerPoint 主题、母版、版式与占位符（G04 扩展）」（phase EXT，role 演示，depends MOD-G/GAP-01；scope“editors/slides、母版版式主题模型（从 GAP-01 子卡 GAP-EXT-powerpoint-G04-macos-arm64 立卡）”；accept“G04 通过：更换主题、版式和占位符；局部覆盖样式和页面比例保留”；resume“在 editors/slides 增量实现主题切换、多母版/版式、占位符编辑与局部覆盖样式/页面比例保留及快照重开一致（保持 tests/slides 57/0 与既有回归；守卫透明同步）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-G04-build-01）。

路线：在既有 `editors/slides/` 增量实现内部无头 G04：新增 `editors/slides/design.py`（纯标准库 `copy`/`re`：主题定义规范化/默认样式/占位符定义校验/本地覆盖校验/严格 `design` 快照校验/G04 能力与外部未验报告）；最小修改 `editors/slides/session.py`（主题注册/应用/继承、多母版/多版式 CRUD、版式切换占位符映射与孤儿保留、本地覆盖/有效样式/重置、页面尺寸、可选 `design` 快照/严格校验/撤销重做、PACT 原子错误）与 `editors/slides/README.md`。既有 `__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、旧测试断言与其余 24 个守卫 runner 未改；19 个受影响守卫 runner 仅按 prestate 透明追加 `ext_g04_scope` 段（断言 ID/计数/行为逻辑不变；`authorizedRegressionGuardOriginalHashes` 19 项）。新增 `tests/ext_g04`/`tools/ext_g04` 与 16 项证据。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/PowerPoint/WPS/LibreOffice/外部桌面软件/打印机/真实用户文稿或配置访问；测试只在全新临时 `--workdir`/`--out-dir`。设计与规则见 [ADR-25-slides-theme-master-layout.md](ADR-25-slides-theme-master-layout.md)；施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g04/run_tests.py --workdir "$TMP/w-g04" --out-dir "$TMP/o-g04"     # 26/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"        # 57/0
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

前置：`构建/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。F06/G04 均未下载/安装依赖、未联网、未启动任何 GUI/PowerPoint/WPS/LibreOffice/Office/打印机/外部桌面软件、未读写真实用户文档/配置；合成数据与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/slides/design.py`（新增）；`editors/slides/{session.py,README.md}`（最小修改，2 个允许文件）；`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats` 未改。
- 测试：`tests/ext_g04/run_tests.py`（仅标准库薄入口）+ `tests/ext_g04/README.md`；`tools/ext_g04/run_ext_g04_tests.py`（26 断言：B01–B04、T01–T03、M01–M03、L01–L03、P01–P03、R01–R02、S01–S04、U01–U02、A01–A02）+ `tools/ext_g04/README.md`。
- 守卫透明同步：19 个受影响守卫 runner（`demo02,demo03,events,ext_a04,ext_a05,ext_a06,ext_c04,ext_c05,ext_c06,ext_f04,ext_f05,ext_f06,gap,migrate,plots,references,statistics,vector,wps`）各追加 `ext_g04_scope` 段（闭包逐 prestate 计算：17 个为 2 个 slides 文件，`ext_f05` 为 19 个、`ext_f06` 为 20 个文件）；其余 24 个守卫 runner（含 `tools/slides`）未改；断言 ID/计数/逻辑不变。
- 交接：`tasks.json` EXT-G04 置 REVIEW（owner 我、evidence 16 项、reviewer/blocker 空、current 保持 EXT-G04；45 任务，DONE 40、REVIEW 1、TODO 4；其余 44 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 主题定义/注册/切换、继承与局部覆盖保留；非法原子 | 内置 `theme1`/`theme2`；自定义 `theme-qing`（Unicode 名称/字体/颜色含 accent3 规范化大写）注册/查询/重复/冲突/非法 18 类错误全部 PACT 原子；全局主题 `theme2` 更新母版 `theme`、版式占位符样式、占位符形状与非占位文本形状颜色/字体；已有本地颜色/字号/字体的文本框保留覆盖并继承主题字体；新增形状继承主题字体/显式颜色覆盖；按页 `apply_theme("theme1", slide_id=b)` 仅影响第二页而母版保持演示主题；`theme-cn` 自定义主题在富文档生效；局部覆盖跨全局主题切换保留，frame 单独重置/全部重置逐项恢复版式/主题默认 | `03-g04-themes-inheritance.json`、T01–T03 |
| 2. 多母版、多版式与稳定 ID/校验/删除规则 | `master2` 自动母版（新 `ph-def-*` title/body）、`master-lab` 显式母版（title/picture、alignment center、picture 继承字体）、`master-copy` 克隆（新 ID）改名、删除 auto/copy 后新自动 `master3` 不复用；`layout-lab` 自动 `layout2`、`layout-copy` 克隆到 master1 新 placeholder IDs、改名删除、使用中 `layout-lab` 删除 `layout_in_use`、使用中母版删除 `master_in_use`；默认 `master1`/`layout1` 保护；15+14 类非法名称/ID/占位符类型/idx/几何/样式/引用错误全部原子 | `04-g04-masters-layouts.json`、M01–M02、B03 |
| 3. 版式切换映射/不串页/缺占位符/新占位符/类型错配 | 图文版式切换保留 title/body shapeId/phId/paraId/文本，新 picture 实例化（新 sh5/ph5），第二页完全不变；无 picture 版式保留图片文本/ID 并 `orphan=true`+`layout_placeholder_missing`，孤儿 reset 拒绝 `placeholder_not_in_layout`，切回自动重挂接清除孤儿；紧凑版式映射已有三占位符、保留 title 本地 x/颜色/字号/对齐覆盖，第二页独立创建不同 picture ID，编辑甲页标题不影响乙页；类型错配版式（picture idx1/body idx2）不按 idx 误配 title，丙页 title 保留为孤儿、body 映射、picture 新建 | `05-g04-layout-switch-placeholders.json`、L01–L03 |
| 4. 占位符文本/几何/样式本地覆盖、有效样式区分、重置、页面比例 | 占位符文本保留 `para1`；全量 `localOverrides` frame/style(5 键)/alignment/fill/line 与 `inherited/effective` 完整区分，`get_effective_style` 一致；部分二次覆盖合并保留；body 独立覆盖；主题切回 `theme1` 后覆盖保留，reset frame 恢复版式默认几何、reset all 恢复主题默认样式/对齐/清空 fill/line 并移除 `localOverrides`（再次 reset `noChange`）；title/body/picture 多占位符两页 6 个唯一 shape/ph 与独立文本；13+3+5 类非法覆盖/占位符/引用错误原子；16:9/4:3 在主题/母版/版式切换中保留，`set_slide_size` 显式变更入 undo/redo 并反映快照/导出，8 类非法尺寸原子 | `06-g04-local-overrides-page-ratio.json`、P01–P03、R01–R02 |
| 5. 快照/旧形状/严格校验/重开继续/撤销重做 | 未用 G04 快照精确 15 键无 `design`、默认母版/版式/形状逐字段旧形状、export 12 键无 `design`、旧快照重开一致；首次 `apply_theme` 追加 `design`（`slides.design.v1`），undo 移除/redo 恢复；富文档（theme-cn 自定义主题+`theme2` 按页主题、2 页+新页、3 母版、3 版式含孤儿、title/body 本地覆盖、4:3、备注、textbox、frozen chart）重开快照/版本/计数器/design/母版/版式/文本/覆盖/孤儿/图表逐项一致并可继续插入/编辑/重置/按页主题/再次重开一致；63 类畸形 design/主题/母版/版式/页/占位符/孤儿/本地覆盖/计数器/类型错配结构全部 `ValueError` 拒绝且输入不变；15 步 G04 操作逐步 undo/redo 内容精确恢复，空 undo/redo 与非法尺寸错误原子 | `07-g04-snapshot-undo-compat.json`、S01–S04 |
| 6. Unicode/边界/错误语料 PACT Schema | 中文/emoji 主题名、字体、版式名、占位符文本、颜色小写规范化、重开一致；themeId 64/name100/font120/master·layout name100/layoutId64/placeholderId64/idx1000/frame 0..100000000/fontSize400/override fontFamily120 边界接受；101/121/65/0/1001/100000001/负值/400.1 全部原子拒绝；119 条记录错误（3 code/45 reason）全部 PACT 1.0.0 `ErrorResponse` Schema 合法、allCleanJson=true、每次状态/版本/撤销栈不变；审计 12 类额外错误通过 | `08-g04-unicode-boundary-errors.json`、U01–U02 |
| 7. 能力差异/外部未验/PPTX 降级 | `g04_capability_report()` profile `powerpoint-theme-master-layout-g04-headless`、task EXT-G04/catalogId G04/gapCardId `GAP-EXT-powerpoint-G04-macos-arm64`、11 项（supported 6/limited_degradation 2/unsupported 1/unverified_external 2）、unsupportedCodes 3 项、copy 隔离；外部报告 `verified=false`、8 features 全 false、未下载/安装/启动声明齐全、copy 隔离；G04 富快照（自定义母版/版式/主题/本地覆盖/4:3）`serialize_snapshot` 两次字节/散列一致、parts 含 theme1+slideMaster1/2+slideLayout1/2+slides+notes、warnings=[]，`open_bytes` 重开无 `design` 旧形状快照（2 master/2 layout、标题 x=200000/颜色 #FF0000/文本保留、无 fontFamily）、`from_snapshot` 可读 | `09-g04-capabilities-external.json`、A01–A02 |
| 8. 守卫/边界/全量回归 | prestate 1614 个受保护旧文件 0 差异；2 个允许 slides 文件实际变更；19 个授权守卫 runner 实际变更且逐 prestate `ext_g04_scope` 闭包核对无漏项；其余 24 守卫未改；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全部现有套件/m1/arch/check 结果见 `11-final-check.txt` | `00-pre-state.json`、`10-boundary-guard.json`、`11-final-check.txt` |

## 证据文件（16 个）

`00-pre-state.json`（改代码前捕获：受保护旧文件 1614、允许 slides 2 文件原散列、19 个授权守卫原散列、夹具 7、contracts 56、catalog SHA/104、F06→G04 任务状态 45/current EXT-G04/DONE40/TODO4、gapCard、新路径改前不存在）；`01-env-and-files.txt`；`02-ext-g04-tests.json` + `.txt`；`03-g04-themes-inheritance.json`；`04-g04-masters-layouts.json`；`05-g04-layout-switch-placeholders.json`；`06-g04-local-overrides-page-ratio.json`；`07-g04-snapshot-undo-compat.json`；`08-g04-unicode-boundary-errors.json`；`09-g04-capabilities-external.json`；`10-boundary-guard.json`；`11-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-25-slides-theme-master-layout.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 主题/母版/版式/占位符交互与渲染、模板主题/字体嵌入/复杂效果、完整原生 OOXML 主题/母版/版式/占位符部件写盘与重开对拍、GUI/目视验收均未验；未下载/安装/启动任何桌面软件/GUI/打印机驱动，未读写真实用户演示文稿/配置。能力报告标 `limited_degradation`/`unsupported`/`unverified_external`，外部报告 `verified=false`。
- 限制：仅内部无头模型；文本样式 5 键；固定 placeholder 类型 title/body/picture；无复杂主题效果/字体嵌入/母版多级继承/智能版式/动画；版式缺占位符保留为孤儿（不删除/不拒绝）；孤儿不可重置；PPTX 适配器未改，最小多母版/版式/主题部件可写但 `design` 主题库/按页主题/`localOverrides` 区分/孤儿/`fontFamily` 不回写，重开为旧形状快照；真实外部能力未验。
- 交接/独立复核：`tasks.json` EXT-G04 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G04-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current=EXT-G04；45 任务，DONE 40、REVIEW 1、TODO 4）。复核请按上方命令全新临时目录串行复跑 `tests/ext_g04`（26/0、A/B 与证据一致）、`tests/slides` 57/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/document` 47/0、`tests/ext_f04` 26/0、`tests/ext_f05` 27/0、`tests/ext_f06` 27/0 及全部既有套件/m1/arch/check 三模式；抽查 02–11、ADR-25、README/WORKLOG，重点核对主题继承/局部覆盖保留、多母版/多版式与 ID 校验/删除规则、版式切换映射/孤儿/类型错配/不串页、有效样式/重置、页面比例、旧快照 15 键/可选 design/63 类畸形拒绝/重开继续/15 步 undo-redo、119 条 PACT 错误与原子、能力 6/2/1/2/external verified=false、PPTX 降级与 19 个守卫 scope 闭包；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/slides/design.py`、`tests/ext_g04/`、`tools/ext_g04/`、`docs/workstation/evidence/EXT-G04/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 19 个守卫 runner（或恢复改前版本）；恢复 `tasks.json` EXT-G04 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/44 项任务未改。
