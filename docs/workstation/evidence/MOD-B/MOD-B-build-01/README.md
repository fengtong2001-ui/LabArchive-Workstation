# MOD-B-build-01 证据入口（WPS 操作配置与差异适配器）

工单：MOD-B「WPS 操作配置」第一版内部可用 WPS 三组件配置与能力差异适配器（M3，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：**REVIEW，待独立复核；非 DONE。**
路线：新增 `adapters/wps_config/`（纯标准库配置与差异适配器：3 组件工具区/65 命令/快捷键/33 条能力差异/字体 fallback/显式不支持/原软件重开未验矩阵；不复制或新建存储层、不导入其他编辑器内部实现）+ 测试层 `tools/wps/wps_harness.py` 用公开端口把真实 MOD-F/MOD-A/MOD-G 会话挂到 SHELL-01 `WorkbenchShell` 与 `WpsConfigAdapter` 上验证 B01–B03；未启动 GUI/Office/WPS/LibreOffice 窗口，未读取/修改用户 WPS 配置/数据，未下载/安装依赖，未修改既有模块/契约/旧证据/夹具，未提交/推送。详见 `ADR-05-wps-config-adapter.md`。

## 复验命令（仓库根，全新空临时目录）

```sh
python3 tests/wps/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out   # 预期 44 PASS / 0 FAIL，exit 0
python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out       # 既有 6/6、215 断言
python3 tools/arch/check_deps.py                                               # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖需要准备；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录（`WpsWorkspaceHarness` 的 ProjectStore 沙盒与快照都在 workdir 下）；不读取真实用户 WPS 配置或实验数据。

## 交付位置

- `adapters/wps_config/`：`catalog.py`（3 组件/18 工具区 profile/65 命令/33 条能力差异/快捷键/字体 fallback/未验矩阵，`validate_catalog()` 自检）、`adapter.py`（`WpsConfigAdapter`：只持有配置状态与会话/shell 引用；`execute` 路由、工具区/快捷键配置、`capability_diff`、`font_substitution`、`unverified_external_report`、`sync_active_component`）、`envelope.py`、`__init__.py`、`README.md`。
- `tests/wps/run_tests.py`（薄入口，无第一方导入）+ `tests/wps/README.md`。
- `tools/wps/run_wps_tests.py`（44 断言套件）+ `tools/wps/wps_harness.py`（测试/集成层公开端口编排：`WordPaneEditor`/`SheetPaneEditor`/`SlidesPaneEditor` + `WpsWorkspaceHarness`，用既有 `ProjectStore` 沙盒草稿，不新建存储层）。
- 本证据目录 `docs/workstation/evidence/MOD-B/MOD-B-build-01/`（14 个文件）。
- `tasks.json`（MOD-B REVIEW/owner/evidence/resume、current=MOD-B，34 tasks）、`HANDOFF.md` 顶部 MOD-B 交付条目、`STATUS.md`（`check.py --sync` 重建）。

## 验收映射（B01–B03 通过；三组件切换与原软件重开分别取证）

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **B01 多组件标签（文字/表格/演示）** | 三标签同时打开：`pane-word`/`pane-sheet`/`pane-slides` 分别绑定 `session-word`/`session-sheet`/`session-slides`，各自真实 `DocumentSession`/`GridSession`/`SlidesSession` 挂在 3 个独立 `ProjectStore` 资产沙盒上（`ORIGINAL_WRITE_ENABLED=false`），初始 focus `pane-word` 可见、WPS 活跃组件 `word`、word 光标 `(p1,3)`、sheet 选区 `A1`、slides 未选。标签切换（`common.tab.next/prev`→`pane.focusNext/Prev` + `sync_active_component` 与直接 `focus_pane`）保留 word 光标 `(p1,4)`、sheet 选区 `B2:B4`、slides 选中 `sh1`、焦点可见；拖动 slides 标签到索引 0 得顺序 `[pane-slides,pane-word,pane-sheet]`，无头 `grid(2列)` 分屏矩形为 `pane-slides(0,0,720,450)`、`pane-word(720,0,720,450)`、`pane-sheet(0,450,720,450)`（均非负/非零），`horizontal` 矩形 480 宽，拖动/分屏前后会话指纹、光标、选区与订阅计数 1 不变，拖回原序。编辑隔离：word 插入“甲”、sheet B2 `1→10`、slides 新增一页，各只改自身会话；焦点在 word 撤销只回退 word（sheet B2=10、slides 2 页保持）；焦点在 sheet 撤销使 B2 `→1`（选区仍 `B2:B4`）且 word/slides 不变、重做回 10；焦点在 slides 撤销恢复 1 页且 word/sheet 不变。保存隔离：焦点 word `common.save` 只把 word 的 ProjectStore 草稿 `draftRev 0→1`（sheet/slides 仍 0）；焦点 sheet 用 `Mod+S`（`file.save`）只把 sheet `0→1`（word 1/slides 0）；焦点 slides 保存只把 slides `0→1`，三资产 `draftHash` 各异，响应 `sessionId` 对应焦点会话，`ORIGINAL_WRITE_ENABLED=false`。工具区切换 word/sheet/slides 不改变会话指纹/顺序/焦点/草稿/shell keymap/快捷键偏好；自定义 sheet 快捷键跨工具区切换保留。关闭 slides 标签窗格不丢会话（`session-slides` 仍在注册表），`pane.reopen` 重开新窗格 `pane-1` 绑定原 `session-slides`，slides 页数/版本/选区保持。 | `03-b01-multi-component-tabs.json`、`B01_01`–`B01_09` |
| **B02 表格习惯（走 MOD-A 公开操作）** | WPS `sheet` 工具区 `home→data→formulas→home` 切换只改 `active_toolbar["sheet"]`，`GridSession` 选区/版本/快照/摘要前后完全相同；`sheet.select.range B2:B4` 走 `select_range` 得 `{Sheet1, anchor:B2, focus:B4, range:B2:B4}` 且不改版本/快照；`select.extend B5`→`B2:B5` 再回 `B2:B4`。快速求和：只读 `sheet.quickSum` 对 B2:B4(10,20,30) 返回 `sum=60,count=3,average=20.0,min=10,max=30,numericCells=[B2/B3/B4],skippedNonNumeric=0`、不写单元格/不改选区/版本/快照/`inserted=null`；`quickSum(insert=True)` 经 MOD-A 公开 `edit_cell` 在 B5 写 `=SUM(B2:B4)`（`value=60,valueType=number,cachedValue=60,revision=g10`），选区仍 `B2:B4`、B2/B3/B4 不变；`GridSession.undo()/redo()` 可撤销到 B5 空并重做回 60（选区保持）。复制/粘贴：`sheet.copy`（`Sheet1!B2:B4`, 3×1）→`sheet.select.cell C2`→`sheet.paste`（`Sheet1!C2:C4`）得 C2/C3/C4=10/20/30 number，源不变、B5=60。填充：D2 `=SUM(B2:B3)` 经 `sheet.fill D2:D3` 得 D2=30、D3 公式平移为 `=SUM(B3:B4)` 值 50。非数值选区 A1:A4 `quickSum(insert=True)` 显式 `validation_failed/no_numeric_cells` Schema 合法；随后切到 `wps` 工具区 GridSession 选区/版本/快照仍不变。 | `04-b02-sheet-habits.json`、`B02_01`–`B02_09` |
| **B03 文字编辑（走 MOD-F 公开能力）** | 通过 `DocumentSession.insert_paragraph` 建立 4 段（空段、46 ASCII、480 中文、样式段），`layout()` pageCount=2、p2 1 行、p3 跨 2 页；IME 组合 `zhong`+`wen` 期间 7 个动作（`file.save`、`Mod+S`、`Mod+Z`、`word.paragraph.indent`、`word.style.apply`、`word.page.break`、`type_text`）全部 `suppressed=true,reason=ime_composing`，文档快照/版本 r5/undo 栈 4/保存计数不变、buffer `zhongwen`；`ime_commit("中文输入")` 一次插入（r5→r6、undo 栈 4→5、光标 `(p1,4)`、正文“中文输入”），`edit.undo` 清空、`edit.redo` 恢复；`ime_cancel` 丢弃 buffer 不改文档/版本/undo 栈。段落缩进（**MOD-F 缺原生缩进，显式有限降级**）：`word.paragraph.indent(chars=2)` 通过公开 `set_cursor`+`insert_text` 在段首插入 `U+3000×2`，文本 46→50 显示单位，`layout` 该段行数 1→2，状态 `limited_degradation`；撤销恢复原文/1 行、重做恢复缩进/2 行。样式/分页：`word.style.apply Heading1` 解析链 `Normal→Heading1`（fontSize16/bold/keepWithNext）；`word.style.define WpsBody`（based_on Normal, fontSize12.5, italic）并应用；`word.preview.pagination` 的 `pageCount/pages/blockSpans` 与 `DocumentSession.layout()` 逐字段一致（pageCount 2，`MOD-F deterministic line estimate`）；`word.page.break` 使分页 2→3，`layout` 预览一致，撤销回 2。字体替换（**MOD-F 样式无 fontFamily，显式配置级预览检查**）：6 组检查——宋体+`{Songti SC,PingFang SC}`→`Songti SC`（substituted=true）、仅 `{PingFang SC}`→`PingFang SC`、`{宋体}`→不替换、空集合→`sans-serif`、未知字体+`{PingFang SC}`→`PingFang SC`（declaredKnown=false）、未提供可用集合→`availabilityCheck=unverified_headless_no_os_font_inspection`；全过程文档快照/版本/undo 栈不变，确认 MOD-F `resolve_style("Normal")` 无 `fontFamily` 字段。word 工具区 `layout→wps→home` 切换不改文档/光标/undo/快捷键/keymap；`word Mod+B` 与 SHELL-01 `panel.toggle` 的组件级冲突显式报告。 | `05-b03-word-editing-ime.json`、`B03_01`–`B03_09` |
| **配置、能力差异、快捷键与字体表** | `validate_catalog()`：3 组件、65 命令、33 能力、18 profile、0 错误；能力差异计数 `supported=13, limited_degradation=4, unsupported=10, wps_specific=3, unverified_external=3`；路由包含 `mod-f`(5)、`mod-a`(4)、`mod-g`(4)、`shell`(1)、`wps-adapter`(6)、`unsupported`(10)、`external`(3)。差异条目明确：`sheet.quick_sum`/`word.paragraph_indent`/`word.font_substitution`/`word.pagination_preview` 为有限降级，`word.chinese_input`/`word.style`→MOD-F、`sheet.selection`/`clipboard`/`fill`/`cells`→MOD-A、`slides.page_management`/`objects`/`structure`/`charts`→MOD-G，工具区为 WPS 特有，修订/单元格格式/宏/私有格式/放映/动画/母版为不支持，三组件原软件重开为未验。快捷键解析 `Mod+S→common.save`、`Alt+=→sheet.quickSum`、`Mod+M→slides.insert`；`shortcut_conflicts` 仅 `word Mod+B(word.style.bold) ↔ shell panel.toggle`；自定义 `sheet.quickSum=Alt+Shift+=` 后旧 `Alt+=` 返回 `not_found/shortcut_not_bound`，`keymapApplied=false`，切换工具区后快捷键偏好与 shell keymap 均保持；字体 fallback 表含宋体/黑体/微软雅黑/仿宋/Arial 等及通用 sans-serif。10 类不支持特性/格式命令统一返回 `unsupported_capability` + 明确 reason + Schema 合法 ErrorResponse。 | `06-config-capability-diff.json`、`C01`–`C06`、`B08` |
| **原软件重开分别取证（未验）** | `unverified_external_report()`：`verified=false`，策略 `headless boundary: no WPS/GUI launch, no WPS user config/data read or write, no real WPS reopen claimed`，软件说明 WPS Office 12.1.25205（按工单/主人环境说明存在，专有 GUI-only；本卡未启动/未检查），逐组件 word/sheet/slides 均 `verified=false`、`reason=headless_boundary_forbids_launching_gui_wps_or_reading_user_config`、给出需要的验证条件（主人批准的可见窗口/后续阶段）与当前证据边界；三组件 `*.external.reopen` 命令均显式 `unsupported_capability` + `reason=external_wps_unverified` + `feature=external_wps_reopen` + 附带未验矩阵 + Schema 合法，不伪造成功。本卡未启动 WPS/任何 GUI/Office 进程、未读取/修改用户 WPS 配置/数据；B06 核对无 WPS 主进程/GUI/Office/Java 进程；E02 静态扫描确认无 GUI/子进程/用户配置访问 token。 | `07-external-wps-reopen-unverified.json`、`E01`–`E02`、`B06` |
| **ADR-05 与边界/回归** | `ADR-05-wps-config-adapter.md` 记录配置适配器决定、路由矩阵、能力差异、MOD-F 两处真实缺口与有限降级、B01–B03 组合方式、原软件未验与回退。边界：`adapters/wps_config` 纯标准库/无文件系统/无 `editors/shell/core/adapters` 导入/无 GUI/用户配置访问；适配器类仅持有 8 个配置状态属性、不访问会话私有属性；冻结 contracts 56 文件 0 差异；MOD-B prestate 1168 个受保护旧文件 0 变化；6 个参考夹具/REF 散列 0 变化；git index 空；未提交/推送；`tests/wps` 44/0 exit 0（A/B 去 `ranAt` 一致）；`tests/m1` 6/6、215 断言；既有 `tests/document`、`tests/grid`、`tests/slides` 回归通过（既有行为/断言未改）；`tools/arch/check_deps.py` 0 违规（183 文件/97 py/1 JS-TS、436 imports、114 解析边；layers adapters=28, contracts=51, core=11, editors=31, hosts=10, shell=7, tests=39, workers=6）；`check.py` 三模式 0（OK 34 tasks, 104 cases, current MOD-B；BASELINE MATCH 122）。 | `ADR-05-wps-config-adapter.md`、`08-boundary-static.json`、`09-final-check.txt`、`B01`–`B09` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/任务状态（MOD-G DONE、MOD-B TODO、current MOD-B、34 tasks）、冻结 contracts 56 核对、1168 个受保护既有文件散列、6 个参考夹具/REF 散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增代码与 README 的 SHA-256/大小、无下载/无新依赖/无 GUI/Office/WPS 启动说明 |
| `02-wps-tests.txt` / `.json` | `tests/wps/run_tests.py` 全新 workdir/out-dir 完整输出与结果（**44 PASS / 0 FAIL**） |
| `03-b01-multi-component-tabs.json` | B01 三组件标签、光标/选区/焦点保持、拖动分屏矩形、逐组件编辑/撤销/保存隔离、工具栏隔离、关闭重开明细 |
| `04-b02-sheet-habits.json` | B02 工具区切换隔离、框选/扩展、快速求和只读与插入 `=SUM` 公式/撤销重做、复制粘贴、填充公式平移、错误路径明细 |
| `05-b03-word-editing-ime.json` | B03 IME 组合抑制/提交/取消、段落缩进有限 shim 与分页行数、样式定义/应用/解析、分页预览、字体替换 6 组检查、MOD-F 缺口登记 |
| `06-config-capability-diff.json` | 3 组件/18 profile/65 命令/33 能力差异/快捷键/字体表/校验与差异汇总的完整配置数据 |
| `07-external-wps-reopen-unverified.json` | 三组件原软件重开未验矩阵、外部重开命令显式拒绝结果、无 GUI/用户配置访问扫描 |
| `08-boundary-static.json` | B01–B09 边界静态断言结果、适配器配置摘要 |
| `ADR-05-wps-config-adapter.md` | ADR-05「WPS 三组件配置与能力差异适配器」（决定/路由/缺口/未验/回退） |
| `09-final-check.txt` | 最终收尾校验：tests/wps A/B、M1、既有 document/grid/slides 回归、ARCH、check.py 三模式、git、冻结契约/受保护/参考散列、进程/残留/脱敏扫描、证据散列、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（设计、实现、自测失败与修正、最终结果、未验/交接回退） |

## 关键结果与边界

- `tests/wps` 44/0 exit 0；B01–B03 通过，三组件切换与原软件重开分别取证（原软件重开三组件均如实标未验，无伪造 WPS 实机验收）；工具区切换/自定义快捷键不影响既有编辑器与 SHELL-01 keymap/会话状态。
- `adapters/wps_config` 纯标准库配置与差异适配器：不持有文档存储、不导入其他编辑器内部实现；命令/工具区/快捷键/能力差异显式声明；MOD-A/MOD-F/MOD-G 公开接口通过注入会话调用。
- 发现既有模块真实缺口（未修改既有模块）：MOD-F 无原生段落缩进属性（用公开 `insert_text` 插入两个全角空格作 `limited_degradation`，已说明会改文本）；MOD-F 样式无字体族字段（字体替换为 WPS 配置级 fallback 表检查，不读系统字体、不做真实 WPS 渲染）。
- **未验**：真实 WPS Office 12.1.25205 文字/表格/演示分别重开、GUI/窗口/系统输入法候选窗/剪贴板/录屏、真实 WPS 工具栏皮肤与快捷键分发、真实字体查找与排版、WPS 私有格式（.wps/.et/.dps）、云文档/登录、打印/PDF 导出、B04–B08、Windows/Linux、并发/大文件/PLAN 第 27 节性能门槛；无真实平台窗口/系统 IME/网络。

## 交接与回退

- `tasks.json`：MOD-B 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-B-build-01，evidence 14 项，reviewer 空），`current` 保持 MOD-B；不置 DONE；MOD-G/MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE。HANDOFF 顶部已加 MOD-B 交付条目，STATUS 已 `--sync`。
- 复核建议：全新临时目录运行 `python3 tests/wps/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 44/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-05、README/WORKLOG，确认无 GUI/Office/WPS 进程与参考夹具/受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：将 `tasks.json` MOD-B 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「建立工具栏命令映射，不复制存储层」），删除 HANDOFF 顶部 MOD-B 条目并运行 `check.py --sync`；删除新增 `adapters/wps_config/`、`tests/wps/`、`tools/wps/`、`docs/workstation/evidence/MOD-B/`；既有契约/模块/旧证据/正式应用/夹具未改，回退不影响 M1 与既有验收。
