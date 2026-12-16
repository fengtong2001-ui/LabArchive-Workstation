# ADR-05 WPS 三组件配置与能力差异适配器（MOD-B）

- 决策编号：ADR-05
- 日期：2026-12-16
- 关联任务：MOD-B「WPS 操作配置」（工单 MOD-B-build-01）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不构成 WPS 实机兼容验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04/06/07/08/09/10/11/12/16/26/27/28/29/30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；MOD-A/MOD-F/MOD-G 公开接口与能力；SHELL-01 焦点/多窗格/会话/IME 边界；ARCH-01 `tools/arch/arch-rules.json`；ADR-02 路线 B 轻量 OOXML 有限降级。
- 证据根：`docs/workstation/evidence/MOD-B/MOD-B-build-01/`。

## 1. 背景与约束

1. MOD-B 要求在既有 MOD-A（表格）、MOD-F（文字）、MOD-G（演示）能力上提供 WPS 风格的独立标签、常用工具区、侧栏、快捷键和文件兼容配置；验收 B01 多组件标签、B02 表格习惯、B03 文字编辑，以及原软件重开分别取证。
2. 边界：纯 Python 3.9 标准库、无新依赖/下载；不启动任何 GUI/Office/WPS/LibreOffice 窗口；绝不复制或新建存储层；不导入其他编辑器内部实现，遵守 ARCH-01；不改 `contracts/` 语义、`core/`、`shell/`、`hosts/`、既有 editors/adapters/workers、旧证据、正式应用源码、分支/索引；发现既有模块真实缺口先报告不擅自改；不提交/推送。
3. WPS Office 12.1.25205 在本机按工单/主人说明存在（专有 GUI-only）；无头边界禁止启动或读取/修改其配置/数据，因此原软件重开不能在本卡实测，必须逐组件如实登记未验。

## 2. 决定

### 2.1 只做配置与差异适配层，不持有文档数据

- 新增 `adapters/wps_config/`（`catalog.py`、`adapter.py`、`envelope.py`、`__init__.py`、`README.md`），纯标准库（`copy`/`hashlib`/`json`）且只导入同目录模块；不导入 `editors/`、`shell/`、`core/`、`hosts/`、`workers/`、其他适配器，不做文件系统 I/O。
- `WpsConfigAdapter` 只持有配置状态：`active_component`、每个组件 `active_toolbar` profile、`shortcut_overrides`、配置事件日志，以及调用方注入的 `sessions` 引用与 `shell` 引用；不保存文档内容、草稿、剪贴板、选区或任何新存储。会话仍是文档唯一所有者；B01 的“保存”通过既有 `ProjectStore` 沙盒草稿经会话 `persist_draft` 完成，`ORIGINAL_WRITE_ENABLED=false`。
- 静态边界测试（B09）用 AST 核对适配器类只赋值上述配置属性，且不出现 `session._`/`shell._` 等私有访问；B05 核对纯标准库、无文件系统/无禁用 token；E02 核对不启动 GUI/不访问 WPS 用户配置。

### 2.2 三组件工具区/命令/快捷键与能力差异声明

- `catalog.py` 声明 3 个组件：`word`（WPS 文字，对应 MOD-F 文档，标签“文字”，6 个 profile）、`sheet`（WPS 表格，对应 MOD-A 网格，标签“表格”，6 个 profile）、`slides`（WPS 演示，对应 MOD-G 演示，标签“演示”，6 个 profile）；共 18 个工具区 profile、65 条命令、33 条能力差异条目。`validate_catalog()` 在导入时验证每个 profile 引用的命令存在且组件匹配、命令能力引用存在、状态枚举合法、组件内快捷键无冲突。
- 每条命令明确：`route` = `mod-f`/`mod-a`/`mod-g`/`shell`/`wps-adapter`/`unsupported`/`external`；`status` = `supported`（路由到既有编辑器公开能力或 SHELL-01）/`limited_degradation`（有限降级）/`wps_specific`（仅 WPS 配置或习惯层）/`unsupported`（显式不支持）/`unverified_external`（原软件重开未验）；并给出 `publicApi`/`capability`/`note`。`capability_diff()` 汇总状态/路由/组件计数与未验矩阵。
- 路由映射摘要：
  - **MOD-F 公开 API**：`word.cursor.set`、`word.insert.text`、`word.paragraph.insert`、`word.style.define/apply/resolve/bold`、`word.page.break`、`word.comment.add`、`word.preview.pagination`（`DocumentSession.layout`）、`word.field.insert`、`word.graph.insert`、`word.dynamic.refresh`。
  - **MOD-A 公开 API**：`sheet.select.cell/range/extend`、`sheet.copy/paste`、`sheet.fill`、`sheet.cell.get/edit/set`。
  - **MOD-G 公开 API**：`slides.insert/duplicate/move/delete`、`slides.notes.set`、`slides.select/align/distribute/group/ungroup/text.set/shape.add`、`slides.chart.paste/publish/refresh/locate`。
  - **SHELL-01**：`common.save/undo/redo/tab.next/tab.prev/pane.close/pane.reopen` 通过 `WorkbenchShell.dispatch_command`；`sync_active_component()` 从当前焦点窗格 `kind` 同步 WPS 活跃组件；IME 组合期间适配器在 `execute()` 入口检查注入 shell 的 `ime.active` 并调用 `shell.suppress("ime_composing", ...)`，因此工具栏/菜单路由命令在组合期间同样被抑制。
  - **WPS 适配层**：`*.toolbar.switch`（只改配置）、`word.paragraph.indent`、`word.font.substitution`、`sheet.quickSum`、`common.about`。
  - **显式不支持**：修订模式、单元格格式/数字格式、宏/VBA、WPS 私有格式 `.wps/.et/.dps`、放映/演讲者视图、动画/切换、母版/版式/主题编辑（对应 G04–G08 当前未实现），统一返回冻结码 `unsupported_capability` 与稳定 `reason`，不静默丢数据。
- 快捷键：WPS 表格 `Alt+=` 快速求和、`Mod+C/Mod+V` 复制粘贴；演示 `Mod+M` 新建页、`Ctrl+D` 复制页、`F5` 放映（显式不支持）；文字 `Mod+B` 加粗；通用 `Mod+S/Mod+Z/Mod+Shift+Z/Ctrl+Tab/Ctrl+Shift+Tab/Mod+W/Mod+T` 与 SHELL-01 对应。快捷键表仅作 WPS 配置解析，`customize_shortcut` 不写 `shell.keymap`（`keymapApplied=false`）。`shortcut_conflicts()` 对与 SHELL-01 默认键语义不同的冲突显式报告：当前只有 `word Mod+B`（加粗）vs `panel.toggle`，保持组件级、不覆盖全局 keymap。

### 2.3 既有模块真实缺口的处理（报告，不擅自改）

1. **MOD-F 段落缩进**：`DocumentSession` 没有原生段落缩进属性/API。为通过 B03 的“段落缩进”可检查性且不修改 MOD-F，`word.paragraph.indent` 作为 `limited_degradation` 使用 MOD-F 公开 `paragraph_text` + `set_cursor(block_id,0)` + `insert_text("　　")` 在段首插入 2 个全角空格（U+3000），形成可撤销文本编辑；`DocumentSession.layout()` 预览行数随宽度变化可核对（测试段落 46→50 单位，行数 1→2）。该实现明确说明不是原生段落格式、会改变正文文本，留待后续修复卡/授权再改 MOD-F。
2. **MOD-F 字体族与替换**：MOD-F 样式模型只有 `fontSize/bold/italic/level/...`，没有 `fontFamily` 或字体回退 API。`word.font.substitution` 作为 `limited_degradation` 仅在 WPS 配置层用声明式 `FONT_FALLBACKS` 表（宋体/黑体/微软雅黑/仿宋/Arial 等）与调用方提供的可用字体集合解析 `requested→resolved/substituted/fallbackChain`；未读取系统字体/未做真实 WPS 字体替换渲染，未改 MOD-F。
3. 上述缺口已写入证据 `05-b03-word-editing-ime.json` 的 `modFGap`、`README.md`、`WORKLOG.md` 与本 ADR；既有 module 文件未修改（prestate 1168 个受保护旧文件散列 0 变化），既有测试（document/grid/slides/m1）继续通过。

### 2.4 B01/B02/B03 的组合方式

- 组合只发生在测试/集成层 `tools/wps/wps_harness.py`（不在正式层内，纯无头）：把真实 `DocumentSession`/`GridSession`/`SlidesSession` 经公开方法包装成 SHELL-01 `EditorPort` 窗格（`WordPaneEditor`/`SheetPaneEditor`/`SlidesPaneEditor`），注入 `WorkbenchShell` 与 `WpsConfigAdapter`；三个初始快照分别登记到既有 `ProjectStore` 沙盒的 3 个独立 asset，`open_from_store` 打开为独立会话。
- **B01**：三标签同时打开为 `pane-word`/`pane-sheet`/`pane-slides`；标签切换用 `common.tab.next/prev`（SHELL-01 `pane.focusNext/Prev`）或 `focus_pane`+同步，保留 word 光标、sheet 选区、slides 对象选择与焦点可见；拖动标题 `begin_title_drag/drop_title_drag` 调序并用 `PaneLayout.rects(mode="grid", columns=2)`/`horizontal` 核对无头分屏矩形；编辑后 `edit.undo/redo` 只改当前焦点会话；`file.save` 只写当前焦点会话的 `ProjectStore` 沙盒草稿；工具栏切换/自定义快捷键不影响会话/顺序/焦点/草稿/shell keymap。
- **B02**：`adapter.execute("sheet.select.range"/"select.extend"/"copy"/"paste"/"fill"/"cell.edit"/"quickSum"/"toolbar.switch")` 路由到 `GridSession` 公开方法；`quickSum` 只读 `selection_info`/`get_cell` 汇总（或 `insert=True` 时通过 `edit_cell` 写 `=SUM(range)`），不改变选区/快照/操作偏好；工具栏 profile 状态与 GridSession 状态完全分离。
- **B03**：IME 守卫由 `WorkbenchShell` + 适配器入口双层检查：`ime_start`/`ime_update` 期间 `file.save`、`Mod+S`、`Mod+Z`、`word.paragraph.indent`、`word.style.apply`、`word.page.break`、`type_text` 全部 `suppressed=true, reason=ime_composing`，文档/版本/撤销栈/保存计数不变；`ime_commit("中文输入")` 一次插入并占一步撤销，`edit.undo`/`redo` 可逆；`ime_cancel` 丢弃 buffer 不改文档。样式/分页预览直接调用 MOD-F `set_paragraph_style`/`define_style`/`resolve_style`/`layout`；`word.preview.pagination` 返回与 `DocumentSession.layout()` 完全一致的分页结构。

### 2.5 原软件重开未验登记

- `unverified_external_report()` 给出三组件逐项矩阵：`verified=false`、`reason=headless_boundary_forbids_launching_gui_wps_or_reading_user_config`、说明 WPS Office 12.1.25205（按工单/主人环境说明存在，专有 GUI-only；本卡未启动/未检查）、需要的验证条件（主人批准的可见窗口/后续阶段在隔离副本上人工/录屏核对重开无修复提示、格式/样式/字体表现）与当前证据边界（只证明无头内部子集，不等价 WPS 实机）。
- `word.external.reopen`/`sheet.external.reopen`/`slides.external.reopen` 显式 `unsupported_capability` + `reason=external_wps_unverified` + `feature=external_wps_reopen` + 附带矩阵，不伪造成功。
- 边界测试 B06 核对无 WPS 主进程/GUI/Office 进程被拉起（系统既有 WPS Finder 扩展进程不属本卡）；E02 核对代码无 `subprocess`/`/Applications`/`Library/Containers`/`kingsoft`/`open(` 等。

## 3. 影响对象、兼容、未验与回退

- 新增：`adapters/wps_config/`（5 文件）、`tests/wps/`（入口+README）、`tools/wps/`（`run_wps_tests.py`、`wps_harness.py`）、`docs/workstation/evidence/MOD-B/MOD-B-build-01/`；修改：`docs/workstation/tasks.json`（MOD-B 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 兼容：不改 `contracts/`（56 冻结文件 0 差异）与既有编辑器/适配器/shell/hosts/workers/旧证据/正式应用/夹具；`wps.config.v1` 为内部初始配置 schema，后续增补 WPS 能力按本模块增量扩展并补测试；错误统一 PACT 1.0.0 `ErrorResponse`。
- 未验：真实 WPS Office 12.1.25205 文字/表格/演示分别重开、GUI 窗口/系统输入法/剪贴板/录屏、真实 WPS 工具栏皮肤与快捷键事件分发、真实字体查找/替换排版、WPS 私有格式、云文档/登录、打印/PDF 导出、B04–B08、Windows/Linux、并发与性能门槛；MOD-F 原生段落缩进与字体族缺失仍为既有模块缺口（本卡仅报告并有限降级）。
- 回退：删除新增 `adapters/wps_config/`、`tests/wps/`、`tools/wps/`、`docs/workstation/evidence/MOD-B/`；恢复 `tasks.json` MOD-B 为 TODO（owner=`""`、evidence=[]、blocker=`""`、reviewer=`""`、resume 还原「建立工具栏命令映射，不复制存储层」），删除 HANDOFF 顶部 MOD-B 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响 M1 与既有验收。
- 升级/补验触发：主人给可见窗口或后续阶段批准隔离副本实机核对时，另建证据卡按三组件分别补 WPS 真实重开/导出取证，不覆盖本卡未验记录；若后续批准修改 MOD-F 增加原生缩进/字体族，再替换本卡两个有限降级 shim 并补旧消费者回归。
