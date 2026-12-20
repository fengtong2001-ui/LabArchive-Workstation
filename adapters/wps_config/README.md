# adapters/wps_config（MOD-B WPS 配置与差异适配器）

WPS 三组件（文字/表格/演示）的**配置与差异适配器**，第一版内部无头可用；纯 Python 3.9 标准库，不下载/安装依赖，不启动 GUI/Office/WPS/LibreOffice，不读写用户 WPS 配置/数据，不持有文档存储，只导入同目录模块与标准库（遵守 ARCH-01 `adapters` 层规则；不导入 `editors/`、`shell/`、`core/`、`hosts/`、`workers/`、其他适配器）。

## 模块

| 文件 | 职责 |
|---|---|
| `catalog.py` | 声明数据：3 个组件 `word`/`sheet`/`slides`（WPS 文字/表格/演示）、标签/侧栏/状态栏元数据、6 个工具区 profile/组件（共 18 个 profile）、65 条命令及快捷键、33 条能力差异声明（`supported`/`limited_degradation`/`wps_specific`/`unsupported`/`unverified_external`）、字体 fallback 表、SHELL-01 默认快捷键参考、外部 WPS 重开未验矩阵；`validate_catalog()` 自检引用/冲突。 |
| `adapter.py` | `WpsConfigAdapter`：只持有配置状态（`active_component`、`active_toolbar`、`shortcut_overrides`、事件日志）与注入的会话/SHELL 引用；`execute`/`route_command` 按声明路由到 MOD-F/MOD-A/MOD-G 公开方法、SHELL-01 命令或 WPS 适配层 shim；`switch_toolbar`/`toolbar_state`、`customize_shortcut`/`shortcuts`/`shortcut_conflicts`、`capability_diff`、`font_substitution`、`unverified_external_report`、`describe`、`sync_active_component`。 |
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response`/`canonical_json`/`sha256_hex`。 |
| `__init__.py` | 公共导出。 |

## 路由与差异原则

- 每条命令声明 `component`、`route`（`mod-f`/`mod-a`/`mod-g`/`shell`/`wps-adapter`/`external`/`unsupported`）、`capability`、`status`、`shortcuts` 与 `note`；每条 capability 声明 `provider`、`publicApi`、`status`、`note`。`capability_diff()` 汇总状态/路由/组件计数、外部未验矩阵、字体表与 shell 快捷键冲突。
- **不复制/新建存储层**：适配器不保存文档内容/草稿/剪贴板/选区；`sessions` 只保存调用方注入的会话对象引用，所有读写通过会话公开方法；B01 的草稿保存由既有 `ProjectStore` 沙盒经会话 `persist_draft` 完成，原件写入保持关闭。
- **路由到既有编辑器公开能力**：
  - MOD-F（文字）：`word.cursor.set`/`word.insert.text`（中文/IME 提交）、`word.paragraph.insert`、`word.style.define/apply/resolve/bold`、`word.page.break`、`word.comment.add`、`word.preview.pagination`（`layout()`）、`word.field.insert`、`word.graph.insert`、`word.dynamic.refresh`。
  - MOD-A（表格）：`sheet.select.cell/range/extend`、`sheet.copy/paste`、`sheet.fill`、`sheet.cell.get/edit/set`；`sheet.quickSum` 仅用 `selection_info/get_cell/edit_cell` 公开方法汇总数值并可选在选区下方写入 `=SUM(range)`，不改变选区/偏好。
  - MOD-G（演示）：`slides.insert/duplicate/move/delete`、`slides.notes.set`、`slides.select/align/distribute/group/ungroup/text.set/shape.add`、`slides.chart.paste/publish/refresh/locate`。
  - SHELL-01：`common.save/undo/redo/tab.next/tab.prev/pane.close/pane.reopen` 通过注入的 `WorkbenchShell.dispatch_command`，只作用于当前焦点窗格所属会话；`sync_active_component()` 从焦点窗格 `kind` 同步当前 WPS 组件。IME 组合期间所有 WPS 命令（含工具栏 shim）由适配器先检查 `shell.ime.active` 并调用 `shell.suppress("ime_composing", ...)`，不触发保存/撤销/样式/缩进等操作。
- **WPS 特有/有限降级**：
  - 工具区切换（`*.toolbar.switch`）只改 `active_toolbar[component]` 配置状态，不触碰会话状态、选区、shell keymap 或快捷键偏好；快捷键自定义只保存 WPS 配置覆盖（`keymapApplied=false`）。与 SHELL-01 默认键冲突（`word` 的 `Mod+B` 加粗 ↔ 全局 `panel.toggle`）在 `shortcut_conflicts` 显式中报告为组件级，不覆盖 shell keymap。
  - `word.paragraph.indent`：**既有 MOD-F 真实缺口**——`DocumentSession` 无原生段落缩进属性。适配器不修改 MOD-F，而是用公开 `paragraph_text`/`set_cursor`/`insert_text` 在段首插入 2 个全角空格 `U+3000`（可撤销文本编辑，分页行数可检查），明确标记 `limited_degradation`，不冒充原生段落格式。
  - `word.font.substitution`：**既有 MOD-F 真实缺口**——MOD-F 样式无字体族字段。适配器以声明式 `FONT_FALLBACKS` 表与调用方提供的 `availableFonts` 做可检查的预览级替换解析；未检查真实 OS 字体/未做 WPS 渲染替换，明确标记 `limited_degradation`。
  - `sheet.quick_sum`：WPS 快速求和习惯经 MOD-A 公开方法实现，限制为数值选区扫描与可选 `=SUM` 插入；无格式/筛选/表格启发式。
- **显式不支持**：修订模式、单元格格式、宏/VBA、私有格式 `.wps/.et/.dps`、放映/演讲者视图、动画/切换、母版/版式/主题编辑（G04–G08 未实现，显式返回冻结码 `unsupported_capability`，不静默丢数据）。
- **原软件重开未验**：三组件各有 `*.external.reopen` 命令与 `unverified_external_report()`；本机按工单说明有 WPS Office 12.1.25205（专有 GUI-only），本卡**未启动、未读取/修改其配置/数据、未冒充 WPS 实机验收**，执行命令返回 `unsupported_capability` + `reason=external_wps_unverified` + `feature=external_wps_reopen` 及逐组件未验矩阵。

## 公共接口摘要

- `WpsConfigAdapter(sessions=None, shell=None)`；`attach_session(component, session)`、`attach_shell(shell)`、`activate_component(component)`、`sync_active_component()`、`active_component_info()`。
- `toolbar_state(component=None)`、`switch_toolbar(component, profile)`、`components()`、`commands(command_id=None, component=None)`、`capabilities(component=None)`、`capability_diff()`、`describe()`。
- `shortcuts(component=None)`、`customize_shortcut(component, command_id, combo)`、`reset_shortcut(component, command_id=None)`、`resolve_shortcut(component, combo)`、`shortcut_conflicts(component=None, against_shell=True)`。
- `font_substitution(requested="宋体", available_fonts=None)`、`unverified_external_report()`、`execute(command_id, component=None, **params)`（别名 `route_command`）。

## 集成与未验

- 组合测试层 `tools/wps/wps_harness.py` 用公开端口把真实 `DocumentSession`/`GridSession`/`SlidesSession` 适配为 SHELL-01 `EditorPort` 并挂到 `WorkbenchShell` + `WpsConfigAdapter` 上验证 B01–B03；详细断言见 `tests/wps/README.md` 与证据 `docs/workstation/evidence/MOD-B/MOD-B-build-01/`。
- 未验：真实 WPS Office 12.1.25205 / GUI / 系统 IME 候选窗 / 窗口焦点 / 录屏 / 真实 WPS 工具栏皮肤/快捷键分发、真实字体查找与排版、WPS 私有格式、云文档/登录、打印/PDF 导出、G04–G08、Windows/Linux、性能门槛。
- 本配置适配器不修改既有 `editors/`、`adapters/`、`shell/`、`hosts/`、`contracts/` 或旧证据；既有模块缺口（MOD-F 原生段落缩进与字体族）仅报告并做显式有限降级，未擅自改既有模块。
