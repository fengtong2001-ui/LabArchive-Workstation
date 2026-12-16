# MOD-B-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-B「WPS 操作配置」第一版内部可用 WPS 三组件配置与能力差异适配器（M3，role 办公，depends MOD-G/MOD-A/MOD-F；scope `WPS 配置和差异适配器`；accept `B01–B03 通过，三组件切换与原软件重开分别取证`；resume `建立工具栏命令映射，不复制存储层`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-B-build-01）
- 前置与接手：确认 MOD-G DONE、MOD-B 状态 TODO、current MOD-B、34 tasks、check.py 与 --baseline 均 0；记录 `00-pre-state.json`（1168 个受保护既有文件散列、冻结 contracts 56 核对、6 个参考夹具/REF 散列、新目录起始不存在），将 MOD-B 置 ACTIVE（owner 我），current 保持 MOD-B；未修改 MOD-G 等既有验收。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04/06/07/08/09/10/11/12/16/26/27/28/29/30 节、PACT-01 1.0.0 冻结契约、MOD-A/F/G 公开接口与能力、SHELL-01 窗格/焦点/IME/keymap/EditorPort、ARCH-01 分层规则（adapters 只能导入 contracts/self + 标准库白名单，不能导入 editors/shell/core/其他适配器；tests 薄入口无第一方导入）。
2. 设计记录写成 `ADR-05-wps-config-adapter.md`：只做 WPS 配置与能力差异适配器（不持有文档数据/不新建存储层），声明三组件工具区/命令/快捷键/能力差异/字体 fallback/外部重开未验矩阵，路由到 MOD-F/MOD-A/MOD-G 公开方法或 SHELL-01 或 WPS shim；明确报告 MOD-F 两处真实缺口（原生段落缩进缺失、样式无字体族字段）并以显式有限降级处理，不修改既有模块。
3. 新增 `adapters/wps_config/envelope.py`（PACT 1.0.0 兼容信封）、`catalog.py`（3 组件：word/sheet/slides；18 工具区 profile；65 命令；33 条能力差异；SHELL-01 默认快捷键参考；字体 fallback 表；外部 WPS 重开未验矩阵；`validate_catalog()` 自检）、`adapter.py`（`WpsConfigAdapter`：配置状态、工具区切换、快捷键解析/自定义/冲突检测、能力差异汇总、字体替换解析、未验外部报告、`sync_active_component`、`execute` 路由、IME 入口守卫、`sheet.quickSum` 公开 get_cell/edit_cell shim、`word.paragraph.indent` 公开 insert_text shim）、`__init__.py`、`README.md`。
4. 新增 `tools/wps/wps_harness.py`：测试/集成层公开端口编排（不在正式层内）。`WordPaneEditor`/`SheetPaneEditor`/`SlidesPaneEditor` 将真实 `DocumentSession`/`GridSession`/`SlidesSession` 适配为 SHELL-01 `EditorPort`；`WpsWorkspaceHarness` 在临时 workdir 用既有 `ProjectStore` 沙盒注册 3 个独立资产快照并 `open_from_store` 打开三个会话，注入 `WorkbenchShell` + `WpsConfigAdapter`，提供 `activate`/`drag_tab`/`layout_rects`/`session_drafts`/`state_summary`。不复制/新建存储层，不写原件。
5. 新增 `tests/wps/run_tests.py` 薄入口（仅标准库 subprocess 调用套件，无第一方导入）+ `tests/wps/README.md`；`tools/wps/run_wps_tests.py` 44 断言（B01–B09、C01–C06、B01_01–09、B02_01–09、B03_01–09、E01–E02）。
6. 未修改既有 contracts/core/shell/hosts/editors/adapters/workers/旧证据/正式应用/夹具；未下载/安装依赖；未启动 GUI/Office/WPS/LibreOffice；未读取/修改用户 WPS 配置/数据；未提交/推送；仅更新交接资料 tasks.json/HANDOFF.md/STATUS.md 与本证据目录。

## 2. 关键行为约定

- 工具区切换/自定义快捷键仅改 WPS 配置状态（`active_toolbar`/`shortcut_overrides`），不修改会话、选区、光标、草稿、shell keymap；`shortcut_conflicts()` 只报告与 SHELL-01 默认键语义不同的冲突（`word Mod+B ↔ panel.toggle`），通用保存/撤销/标签快捷键与 shell 同命令不误报。
- `execute` 入口先检查注入 shell 的 `ime.active`，组合期间所有 WPS 命令（含工具栏命令）返回 `suppressed=true, reason=ime_composing`，不触发保存/撤销/样式/缩进等。
- `sheet.quickSum` 只读模式读取选区数值汇总（sum/count/average/min/max/numericCells），不写单元格/不改选区/版本/快照/偏好；`insert=True` 通过 MOD-A 公开 `edit_cell` 在选区下方（或指定 target）写 `=SUM(range)`，保留缓存值并可由 `GridSession.undo/redo` 回退。
- `word.paragraph.indent` 用 MOD-F 公开 `paragraph_text`/`set_cursor`/`insert_text` 在段首插入 `U+3000×2`，状态 `limited_degradation`，记录会改正文文本；`word.font.substitution` 用声明式 fallback 表 + 调用方 `availableFonts` 检查替换，不读系统字体/不做真实 WPS 渲染。
- 外部 WPS 重开三组件均 `verified=false`；命令显式 `unsupported_capability`/`external_wps_unverified`，不伪造实机验收。

## 3. 自测失败与修正（保留失败记录，未放宽断言）

1. 初版 `shortcut_conflicts()` 把 common 保存/撤销/标签快捷键与 SHELL-01 默认键的同语义映射也报成冲突（大量噪声）；修正为仅当 WPS 命令与 SHELL 默认命令语义不同时才报冲突，现仅保留 `word Mod+B (word.style.bold) ↔ panel.toggle`。
2. 初版 `WpsConfigAdapter` 未从 shell 焦点同步活跃组件；新增 `sync_active_component()`（读取 `shell.focused_pane().kind`，无 shell 导入/私有访问），`toolbar_state()`/`active_component_info()`/shell 路由后同步，`common.tab.next/prev` 可驱动三组件切换。
3. 测试首轮 38 PASS / 6 FAIL 的修正：
   - `B05` 禁用 token `"wps.conf"` 误匹配配置 schema 名 `"wps.config.v1"`（假阳性）；移除该过宽 token，保留 `wpsconfig`/`kingsoft`/`/Applications`/`Library/Containers`/`open(` 等真实风险扫描。
   - `C02` 用命令式键 `entries["sheet.quickSum"]` 索引能力差异（能力 id 为 `sheet.quick_sum`）；按能力声明 id 修正测试引用。
   - `B01_02` 期望 word 初始版本 `r1`，但 harness seed 文档在快照前已插入 1 段（`r2`）；改为在操作前捕获初始版本并核对切换前后不变。
   - `B01_06` 在 slides 撤销之后才比较 `session_fingerprint(slides)` 与撤销前值；改为在 sheet 撤销后、slides 撤销前捕获 `slides_after_sheet_undo`/`word_after_sheet_undo` 断言，再独立断言 slides 撤销后 word/sheet 不变。
   - `B01_09` `still_registered` 检查用了 `SlidesSession.session_id`（`wps-slides-pres`）而非窗格会话 id `session-slides`；改用 `h.panes["slides"].session_id`。
   - `B03_01` 断言 MOD-F `layout()` 的 `blockSpans[p_long]["lines"] == 20`，实际 MOD-F 实现记录跨页段最后一段剩余 4 行（既有行为，未改）；改为断言 pageCount=2、p2 1 行、p3 在两页各出现一项，不改 MOD-F。
   - `B03_05` 断言 `"DocumentSession.insert_text" in usesPublicApi`，适配器原字符串为 `MOD-F DocumentSession.set_cursor/insert_text`；更新返回说明为 `MOD-F DocumentSession.set_cursor + DocumentSession.insert_text`（仍如实说明公开 API），不放宽检查。
   - `E02` 误在 `catalog.py` 中查找策略字符串；改为在 `adapter.py` 检查 `headless`/`no WPS/GUI launch`、在 `catalog.py` 检查 `WPS Office` 软件说明。
4. 测试/编排改为仅调用公开接口：`GridSession.snapshot()` 代替 `.workbook.snapshot_json()`（测试与 harness），slides 页数用 `thumbnails()` 代替 `.slides` 直接属性；`Fake`/harness 均不访问私有属性。
5. 证据/文档：`README` 记录最终回归计数（MOD-F 47/0、MOD-A 56/0、MOD-G 57/0、M1 6/6/215、ARCH 0 违规）；证据脱敏/`__pycache__` 清理见 `09-final-check.txt`。

## 4. 最终结果（以 `09-final-check.txt` 为准）

- `python3 tests/wps/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-B pass=44 fail=0 contractVersion=1.0.0`；A/B 新目录两次复跑去 `ranAt` 后一致，03–07 场景 JSON A/B 一致，证据 02–07 与最终一致。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`M1 PASS (6/6 steps, 215 assertions)`。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0 均 exit 0（既有行为/断言未改）。
- `python3 tools/arch/check_deps.py`：exit 0、`ARCH CHECK PASS`、0 违规（183 文件/97 py/1 JS-TS、436 imports、114 解析边；layers adapters=28, contracts=51, core=11, editors=31, hosts=10, shell=7, tests=39, workers=6）。
- `check.py --sync`/无参/`--baseline`：均 exit 0（`OK 34 tasks, 104 cases, current MOD-B`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；MOD-B prestate 1168 个受保护旧文件 0 变化；参考夹具/REF 6 文件 0 变化；git index 空；未提交/推送；无 `__pycache__`/仓库残留状态/备份目录；新增代码/证据脱敏扫描干净；无 GUI/Office/WPS 主进程/Java helper 进程（本机既有 WPS Finder 扩展进程未启动、不属本卡）。

## 5. 未验与边界

- **原软件重开未验（三组件分别登记）**：WPS Office 12.1.25205 为专有 GUI-only，按工单/主人环境说明存在；本卡未启动、未读取/修改其配置/数据、未做真实 WPS 文字/表格/演示重开取证；`unverified_external_report()` 与 `07-external-wps-reopen-unverified.json` 如实登记 `verified=false` 及补验条件（主人批准的可见窗口/后续阶段隔离副本）。
- 未验：真实 GUI/窗口/焦点/系统输入法候选窗/剪贴板/录屏、真实 WPS 工具栏皮肤/快捷键分发、真实字体查找与替换排版、WPS 私有格式（.wps/.et/.dps）、云文档/登录、打印/PDF 导出、B04–B08、Windows/Linux、并发/大文件/PLAN 第 27 节性能门槛。
- 既有模块缺口（未修改既有模块，仅报告）：MOD-F `DocumentSession` 无原生段落缩进属性（WPS 用公开 `insert_text` 插入两个全角空格作有限降级，会改变正文文本）；MOD-F 样式无字体族字段（字体替换为 WPS 配置级 fallback 表格检查，不读系统字体/不做真实渲染）。
- 本卡未改既有 contracts/core/shell/hosts/editors/adapters/workers/旧证据/正式应用/夹具；未提交/推送。

## 6. 交接与回退

- `tasks.json`：MOD-B 置 REVIEW（owner 我，工单 MOD-B-build-01，evidence 14 项，reviewer 空，current 保持 MOD-B），不置 DONE；MOD-G/MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE；HANDOFF 顶部加 MOD-B 交付条目，STATUS 由 `check.py --sync` 重建。
- 复核：全新临时目录运行 `tests/wps/run_tests.py`（预期 44/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-05、README/WORKLOG；确认无 GUI/Office/WPS 进程与夹具/受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `adapters/wps_config/`、`tests/wps/`、`tools/wps/`、`docs/workstation/evidence/MOD-B/`；恢复 `tasks.json` MOD-B 为 TODO（owner/evidence/blocker/reviewer 清空，resume 还原「建立工具栏命令映射，不复制存储层」），删除 HANDOFF 顶部 MOD-B 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响 M1。
