"""WPS Office three-component configuration, command maps and capability differences.

Pure configuration data for MOD-B (WPS 操作配置与差异适配器).  This module contains no
document storage and imports only the standard library.  Every command declares whether
it routes to an existing public editor capability (MOD-F/MOD-A/MOD-G), to SHELL-01, to a
WPS adapter-only compatibility shim, or is an explicit limited/unsupported/unverified
difference.  No private editor attribute or storage layer is referenced.
"""
from __future__ import annotations

SCHEMA_VERSION = "wps.config.v1"

COMPONENTS = {
    "word": {
        "id": "word",
        "wpsLabel": "文字",
        "label": "WPS 文字",
        "paneKind": "word",
        "editorModule": "MOD-F",
        "provider": "editors/document",
        "defaultTitle": "文档.docx",
        "defaultProfile": "home",
        "profiles": ["home", "insert", "layout", "review", "view", "wps"],
        "sidebarSections": ["导航", "样式", "属性"],
        "statusBar": ["页码", "字数", "输入状态"],
        "tabLabel": "文字",
    },
    "sheet": {
        "id": "sheet",
        "wpsLabel": "表格",
        "label": "WPS 表格",
        "paneKind": "sheet",
        "editorModule": "MOD-A",
        "provider": "editors/grid",
        "defaultTitle": "工作簿.xlsx",
        "defaultProfile": "home",
        "profiles": ["home", "insert", "formulas", "data", "view", "wps"],
        "sidebarSections": ["公式", "数据", "属性"],
        "statusBar": ["求和", "计数", "选区"],
        "tabLabel": "表格",
    },
    "slides": {
        "id": "slides",
        "wpsLabel": "演示",
        "label": "WPS 演示",
        "paneKind": "slides",
        "editorModule": "MOD-G",
        "provider": "editors/slides",
        "defaultTitle": "演示.pptx",
        "defaultProfile": "home",
        "profiles": ["home", "insert", "design", "transitions", "slideshow", "wps"],
        "sidebarSections": ["缩略图", "版式", "属性"],
        "statusBar": ["页码", "对象数", "备注"],
        "tabLabel": "演示",
    },
}

# Font fallback table used only for WPS preview inspection.  MOD-F styles have no
# font-family property; this table makes substitution checks explicit without touching
# document content or claiming real OS font availability (availability is injected/caller
# supplied in headless tests).
FONT_FALLBACKS = {
    "宋体": ["Songti SC", "PingFang SC", "sans-serif"],
    "SimSun": ["Songti SC", "PingFang SC", "sans-serif"],
    "黑体": ["Heiti SC", "PingFang SC", "sans-serif"],
    "SimHei": ["Heiti SC", "PingFang SC", "sans-serif"],
    "微软雅黑": ["PingFang SC", "Hiragino Sans GB", "sans-serif"],
    "Microsoft YaHei": ["PingFang SC", "Hiragino Sans GB", "sans-serif"],
    "仿宋": ["STFangsong", "Songti SC", "PingFang SC", "sans-serif"],
    "FangSong": ["STFangsong", "Songti SC", "PingFang SC", "sans-serif"],
    "Arial": ["Arial", "Helvetica", "sans-serif"],
    "Calibri": ["Calibri", "Helvetica", "sans-serif"],
}

# SHELL-01 default keymap reference (shell/keymap.py); used to report conflicts without
# importing shell into the adapter layer.
SHELL_DEFAULT_SHORTCUTS = {
    "Mod+S": "file.save",
    "Mod+Z": "edit.undo",
    "Mod+Shift+Z": "edit.redo",
    "Mod+W": "pane.close",
    "Mod+T": "pane.reopen",
    "Ctrl+Tab": "pane.focusNext",
    "Ctrl+Shift+Tab": "pane.focusPrev",
    "Alt+1": "pane.focus1",
    "Alt+2": "pane.focus2",
    "Alt+3": "pane.focus3",
    "Alt+4": "pane.focus4",
    "Alt+Left": "pane.moveLeft",
    "Alt+Right": "pane.moveRight",
    "Mod+Shift+D": "dialog.open",
    "Mod+B": "panel.toggle",
    "Esc": "app.escape",
}

# Capability difference declarations: provider route, public API/port, status and gaps.
# status vocabulary: supported | limited_degradation | wps_specific |
#                    unsupported | unverified_external
CAPABILITIES = {
    "common.focus_save_undo": {
        "component": "common", "label": "标签/焦点/当前文件保存撤销",
        "route": "shell", "provider": "SHELL-01",
        "publicApi": "WorkbenchShell.open_pane/focus_pane/dispatch_command(file.save/edit.undo/edit.redo)",
        "status": "supported",
        "note": "保存/撤销只作用于当前焦点窗格所属会话；WPS 标签与分屏复用 SHELL-01 窗格/焦点模型",
    },
    "word.chinese_input": {
        "component": "word", "label": "中文输入与 IME 组合守卫",
        "route": "mod-f", "provider": "MOD-F",
        "publicApi": "DocumentSession.set_cursor/insert_text + SHELL-01 ime_start/update/commit",
        "status": "supported",
        "note": "组合更新不修改文档；组合期间命令被抑制；提交只插入一次并可一步撤销",
    },
    "word.paragraph_indent": {
        "component": "word", "label": "段落首行缩进",
        "route": "wps-adapter", "provider": "MOD-F public API + WPS shim",
        "publicApi": "DocumentSession.paragraph_text/set_cursor/insert_text",
        "status": "limited_degradation",
        "note": "MOD-F 没有原生段落缩进属性；WPS 兼容层在段首用公开 insert_text 插入 2 个全角空格（U+3000）作为有限降级，会改变文本且可撤销，不是原生段落格式；既有模块缺口未擅自修改",
    },
    "word.style": {
        "component": "word", "label": "段落样式",
        "route": "mod-f", "provider": "MOD-F",
        "publicApi": "DocumentSession.define_style/set_paragraph_style/resolve_style",
        "status": "supported",
        "note": "样式继承 basedOn 与 resolve_style 走 MOD-F 公开能力",
    },
    "word.pagination_preview": {
        "component": "word", "label": "分页预览",
        "route": "mod-f", "provider": "MOD-F",
        "publicApi": "DocumentSession.layout",
        "status": "limited_degradation",
        "note": "MOD-F 确定性行数估算分页预览；不是真实 Word 排版引擎",
    },
    "word.font_substitution": {
        "component": "word", "label": "字体替换检查",
        "route": "wps-adapter", "provider": "WPS config",
        "publicApi": "WpsConfigAdapter.font_substitution/resolve_font + injected availableFonts",
        "status": "limited_degradation",
        "note": "MOD-F 样式无字体族字段；WPS 层用声明式 fallback 表做可检查的预览级替换；真实系统字体匹配/替换未验",
    },
    "word.review_comments": {
        "component": "word", "label": "批注（段落级）",
        "route": "mod-f", "provider": "MOD-F",
        "publicApi": "DocumentSession.add_comment",
        "status": "supported",
        "note": "仅段落级批注；非完整修订审阅",
    },
    "word.tracked_changes": {
        "component": "word", "label": "修订模式",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "MOD-F 不支持修订记录；DOCX 适配器显式拒绝 tracked changes；不静默启用",
    },
    "word.fields_graphs": {
        "component": "word", "label": "动态/冻结字段与图",
        "route": "mod-f", "provider": "MOD-F",
        "publicApi": "DocumentSession.insert_field/insert_graph/publish_source/refresh_dynamic",
        "status": "supported",
        "note": "字段/图以普通 JSON 绑定传入；动态刷新、冻结副本走 MOD-F 原有约定",
    },
    "word.toolbar_profiles": {
        "component": "word", "label": "文字工具区配置",
        "route": "wps-adapter", "provider": "WPS config",
        "publicApi": "WpsConfigAdapter.switch_toolbar/toolbar_state",
        "status": "wps_specific",
        "note": "只改 WPS 配置状态，不修改 MOD-F 文档状态或快捷键偏好",
    },
    "word.external_wps_reopen": {
        "component": "word", "label": "原软件（WPS 文字）重开校验",
        "route": "external", "provider": "WPS Office GUI-only",
        "publicApi": "未启动/未验证",
        "status": "unverified_external",
        "note": "本机 WPS 为专有 GUI-only 应用；无头边界禁止启动 GUI/读取用户配置；未实测，等主人给窗口或后续阶段补",
    },
    "word.macros": {
        "component": "word", "label": "宏/VBA",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "不执行宏，不下载/嵌入宏引擎",
    },
    "word.private_formats": {
        "component": "word", "label": "WPS 私有格式（.wps）",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "未实现私有格式导入/写回；仅保留既有 DOCX 轻量适配器边界",
    },
    "sheet.selection": {
        "component": "sheet", "label": "框选/单元格/扩展选区",
        "route": "mod-a", "provider": "MOD-A",
        "publicApi": "GridSession.select_cell/select_range/extend_selection_to/selection_info",
        "status": "supported",
        "note": "选区由 GridSession 持有；WPS 工具栏切换不改变选区",
    },
    "sheet.clipboard": {
        "component": "sheet", "label": "矩形复制/粘贴",
        "route": "mod-a", "provider": "MOD-A",
        "publicApi": "GridSession.copy_selection/paste_clipboard",
        "status": "supported",
        "note": "保留类型、公式平移与空源清理；不新建剪贴板存储层",
    },
    "sheet.fill": {
        "component": "sheet", "label": "填充",
        "route": "mod-a", "provider": "MOD-A",
        "publicApi": "GridSession.fill_range",
        "status": "supported",
        "note": "相对/绝对引用平移走 MOD-A 公开能力",
    },
    "sheet.cells": {
        "component": "sheet", "label": "单元格读取/编辑/公式",
        "route": "mod-a", "provider": "MOD-A",
        "publicApi": "GridSession.get_cell/edit_cell/set_cell_value",
        "status": "supported",
        "note": "公式子集与缓存重算由 MOD-A 负责",
    },
    "sheet.quick_sum": {
        "component": "sheet", "label": "快速求和 / 自动求和",
        "route": "wps-adapter", "provider": "MOD-A public API + WPS shim",
        "publicApi": "GridSession.selection_info/get_cell/edit_cell",
        "status": "limited_degradation",
        "note": "WPS 习惯层只读取选区数值并汇总；可选在选区下方写入 =SUM(range)，完全通过 MOD-A 公开操作；不改变选区/操作偏好，不实现全部格式或筛选启发式",
    },
    "sheet.toolbar_profiles": {
        "component": "sheet", "label": "表格工具区配置",
        "route": "wps-adapter", "provider": "WPS config",
        "publicApi": "WpsConfigAdapter.switch_toolbar/toolbar_state/customize_shortcut",
        "status": "wps_specific",
        "note": "只改 WPS 配置状态；不修改 MOD-A 状态或快捷键偏好",
    },
    "sheet.cell_formatting": {
        "component": "sheet", "label": "单元格格式/数字格式",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "MOD-A 当前无样式/格式模型；显式不支持，不假造格式写入",
    },
    "sheet.macros": {
        "component": "sheet", "label": "宏/VBA",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "不执行宏",
    },
    "sheet.external_wps_reopen": {
        "component": "sheet", "label": "原软件（WPS 表格）重开校验",
        "route": "external", "provider": "WPS Office GUI-only",
        "publicApi": "未启动/未验证",
        "status": "unverified_external",
        "note": "未启动 WPS/未读取用户配置；无头边界无法实测，等主人窗口/后续阶段",
    },
    "sheet.private_formats": {
        "component": "sheet", "label": "WPS 私有格式（.et）",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "未实现 .et 导入/写回；仅既有 XLSX 轻量适配器",
    },
    "slides.page_management": {
        "component": "slides", "label": "页插入/复制/移动/删除与撤销",
        "route": "mod-g", "provider": "MOD-G",
        "publicApi": "SlidesSession.insert_slide/duplicate_slide/move_slide/delete_slide/undo",
        "status": "supported",
        "note": "稳定页/形状/占位符 ID 与撤销粒度由 MOD-G 负责",
    },
    "slides.objects": {
        "component": "slides", "label": "对象选择/对齐/分布/组合/文本",
        "route": "mod-g", "provider": "MOD-G",
        "publicApi": "SlidesSession.select_shapes/align_shapes/distribute_shapes/group_shapes/text editing",
        "status": "supported",
        "note": "通过 MOD-G 公开操作；WPS 仅配置工具区入口",
    },
    "slides.structure": {
        "component": "slides", "label": "备注/占位符/母版结构",
        "route": "mod-g", "provider": "MOD-G",
        "publicApi": "SlidesSession.set_notes/structure",
        "status": "supported",
        "note": "基本备注/占位符/母版结构由 MOD-G 持有",
    },
    "slides.charts": {
        "component": "slides", "label": "动态/冻结科研图表",
        "route": "mod-g", "provider": "MOD-G",
        "publicApi": "SlidesSession.paste_chart/publish_source/refresh_dynamic/locate_chart",
        "status": "supported",
        "note": "动态刷新/冻结保持/来源追溯全部走 MOD-G 公开能力",
    },
    "slides.toolbar_profiles": {
        "component": "slides", "label": "演示工具区配置",
        "route": "wps-adapter", "provider": "WPS config",
        "publicApi": "WpsConfigAdapter.switch_toolbar/toolbar_state",
        "status": "wps_specific",
        "note": "只改 WPS 配置状态，不修改 MOD-G 会话或快捷键偏好",
    },
    "slides.slideshow": {
        "component": "slides", "label": "放映/演讲者视图",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "MOD-G 当前未实现 G05 放映/演讲者视图（无 GUI）",
    },
    "slides.animations": {
        "component": "slides", "label": "动画与切换",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "MOD-G 当前未实现 G07，PPTX 适配器也显式拒绝动画/切换",
    },
    "slides.master_theme": {
        "component": "slides", "label": "母版/版式/主题编辑",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "MOD-G 仅保留母版/版式基本结构，未实现 G04 编辑",
    },
    "slides.external_wps_reopen": {
        "component": "slides", "label": "原软件（WPS 演示）重开校验",
        "route": "external", "provider": "WPS Office GUI-only",
        "publicApi": "未启动/未验证",
        "status": "unverified_external",
        "note": "未启动 WPS/未读取用户配置；无头边界无法实测，等主人窗口/后续阶段",
    },
    "slides.private_formats": {
        "component": "slides", "label": "WPS 私有格式（.dps）",
        "route": "unsupported", "provider": "—",
        "publicApi": "—",
        "status": "unsupported",
        "note": "未实现 .dps 导入/写回；仅既有 PPTX 轻量适配器",
    },
}

COMMANDS = {
    # common shell-routed commands
    "common.save": {
        "component": "common", "label": "保存当前文件", "route": "shell",
        "shellCommand": "file.save", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Mod+S", "scope": "global"}], "status": "supported",
        "note": "只保存当前焦点窗格所属会话（ProjectStore 沙盒草稿，原件写入关闭）",
    },
    "common.undo": {
        "component": "common", "label": "撤销", "route": "shell",
        "shellCommand": "edit.undo", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Mod+Z", "scope": "global"}], "status": "supported",
        "note": "只作用于当前焦点会话",
    },
    "common.redo": {
        "component": "common", "label": "重做", "route": "shell",
        "shellCommand": "edit.redo", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Mod+Shift+Z", "scope": "global"}], "status": "supported",
        "note": "只作用于当前焦点会话",
    },
    "common.tab.next": {
        "component": "common", "label": "下一个标签", "route": "shell",
        "shellCommand": "pane.focusNext", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Ctrl+Tab", "scope": "global"}], "status": "supported",
        "note": "聚焦下一标签/分屏窗格，保留各自光标/焦点",
    },
    "common.tab.prev": {
        "component": "common", "label": "上一个标签", "route": "shell",
        "shellCommand": "pane.focusPrev", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Ctrl+Shift+Tab", "scope": "global"}], "status": "supported",
        "note": "聚焦上一标签/分屏窗格",
    },
    "common.pane.close": {
        "component": "common", "label": "关闭标签窗格", "route": "shell",
        "shellCommand": "pane.close", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Mod+W", "scope": "global"}], "status": "supported",
        "note": "关闭窗格不丢会话；可用 Mod+T 重开",
    },
    "common.pane.reopen": {
        "component": "common", "label": "重开标签窗格", "route": "shell",
        "shellCommand": "pane.reopen", "capability": "common.focus_save_undo",
        "shortcuts": [{"combo": "Mod+T", "scope": "global"}], "status": "supported",
        "note": "重开最近关闭会话",
    },
    "common.about": {
        "component": "common", "label": "关于 WPS 兼容层", "route": "wps-adapter",
        "capability": "common.focus_save_undo", "shortcuts": [], "status": "wps_specific",
        "note": "返回配置版本/能力摘要，不执行文档操作",
    },

    # word commands
    "word.insert.text": {
        "component": "word", "label": "插入文本/中文输入", "route": "mod-f",
        "method": "insert_text", "capability": "word.chinese_input",
        "shortcuts": [], "status": "supported",
        "note": "可先给 blockId/offset 设置光标；IME 组合由 SHELL-01 守卫",
    },
    "word.cursor.set": {
        "component": "word", "label": "设置文档光标", "route": "mod-f",
        "method": "set_cursor", "capability": "word.chinese_input",
        "shortcuts": [], "status": "supported", "note": "设置段落/偏移光标",
    },
    "word.paragraph.insert": {
        "component": "word", "label": "插入段落", "route": "mod-f",
        "method": "insert_paragraph", "capability": "word.style",
        "shortcuts": [], "status": "supported", "note": "可指定样式、位置、分页前分页",
    },
    "word.paragraph.indent": {
        "component": "word", "label": "段落首行缩进", "route": "wps-adapter",
        "capability": "word.paragraph_indent", "shortcuts": [],
        "status": "limited_degradation",
        "note": "通过 MOD-F 公开 insert_text 在段首插入 2 个全角空格；非原生缩进",
    },
    "word.style.define": {
        "component": "word", "label": "定义样式", "route": "mod-f",
        "method": "define_style", "capability": "word.style",
        "shortcuts": [], "status": "supported", "note": "样式继承 basedOn",
    },
    "word.style.apply": {
        "component": "word", "label": "应用样式", "route": "mod-f",
        "method": "set_paragraph_style", "capability": "word.style",
        "shortcuts": [], "status": "supported", "note": "给段落应用已有/自定义样式",
    },
    "word.style.resolve": {
        "component": "word", "label": "解析样式", "route": "mod-f",
        "method": "resolve_style", "capability": "word.style",
        "shortcuts": [], "status": "supported", "note": "查看 basedOn 链合并后的样式属性",
    },
    "word.style.bold": {
        "component": "word", "label": "加粗", "route": "mod-f",
        "method": "apply_bold_style", "capability": "word.style",
        "shortcuts": [{"combo": "Mod+B", "scope": "component"}],
        "status": "supported",
        "note": "定义并应用 WpsStrong 粗体样式；组件级快捷键 Mod+B 与 SHELL-01 全局 panel.toggle 冲突（只在 WPS 组件内声明，不覆盖 shell keymap）",
    },
    "word.page.break": {
        "component": "word", "label": "插入分页符", "route": "mod-f",
        "method": "insert_page_break", "capability": "word.pagination_preview",
        "shortcuts": [], "status": "supported", "note": "分页预览通过 MOD-F layout 检查",
    },
    "word.comment.add": {
        "component": "word", "label": "插入批注", "route": "mod-f",
        "method": "add_comment", "capability": "word.review_comments",
        "shortcuts": [], "status": "supported", "note": "段落级批注",
    },
    "word.track.changes": {
        "component": "word", "label": "修订模式", "route": "unsupported",
        "capability": "word.tracked_changes", "shortcuts": [], "status": "unsupported",
        "reason": "tracked_changes_unsupported",
        "note": "MOD-F 无修订记录；显式不支持",
    },
    "word.preview.pagination": {
        "component": "word", "label": "分页预览", "route": "mod-f",
        "method": "layout", "capability": "word.pagination_preview",
        "shortcuts": [], "status": "supported",
        "note": "返回 MOD-F 分页预览 pageCount/pages/blockSpans/tableSplits",
    },
    "word.font.substitution": {
        "component": "word", "label": "字体替换检查", "route": "wps-adapter",
        "capability": "word.font_substitution", "shortcuts": [],
        "status": "limited_degradation",
        "note": "声明式 fallback 表 + 调用方可用字体集合检查；不读取系统字体/配置",
    },
    "word.field.insert": {
        "component": "word", "label": "插入动态/冻结字段", "route": "mod-f",
        "method": "insert_field", "capability": "word.fields_graphs",
        "shortcuts": [], "status": "supported", "note": "绑定以普通 JSON 字典传入",
    },
    "word.graph.insert": {
        "component": "word", "label": "插入动态/冻结图", "route": "mod-f",
        "method": "insert_graph", "capability": "word.fields_graphs",
        "shortcuts": [], "status": "supported", "note": "图绑定以普通 JSON 字典传入",
    },
    "word.dynamic.refresh": {
        "component": "word", "label": "刷新动态字段/图", "route": "mod-f",
        "method": "refresh_dynamic", "capability": "word.fields_graphs",
        "shortcuts": [], "status": "supported", "note": "只刷新动态对象，冻结对象不变",
    },
    "word.toolbar.switch": {
        "component": "word", "label": "切换文字工具区", "route": "wps-adapter",
        "capability": "word.toolbar_profiles", "shortcuts": [], "status": "wps_specific",
        "note": "仅 WPS 配置状态",
    },
    "word.external.reopen": {
        "component": "word", "label": "在 WPS 文字中重开校验", "route": "external",
        "capability": "word.external_wps_reopen", "shortcuts": [],
        "status": "unverified_external", "reason": "external_wps_unverified",
        "note": "不启动 WPS，不冒充实机验收",
    },
    "word.macro.run": {
        "component": "word", "label": "运行宏", "route": "unsupported",
        "capability": "word.macros", "shortcuts": [], "status": "unsupported",
        "reason": "macros_unsupported", "note": "不执行宏",
    },
    "word.private.open": {
        "component": "word", "label": "打开 .wps 私有格式", "route": "unsupported",
        "capability": "word.private_formats", "shortcuts": [], "status": "unsupported",
        "reason": "wps_private_format_unsupported", "note": "不实现私有格式",
    },

    # sheet commands
    "sheet.select.cell": {
        "component": "sheet", "label": "选择单元格", "route": "mod-a",
        "method": "select_cell", "capability": "sheet.selection",
        "shortcuts": [], "status": "supported", "note": "调用 GridSession.select_cell",
    },
    "sheet.select.range": {
        "component": "sheet", "label": "框选范围", "route": "mod-a",
        "method": "select_range", "capability": "sheet.selection",
        "shortcuts": [], "status": "supported", "note": "调用 GridSession.select_range",
    },
    "sheet.select.extend": {
        "component": "sheet", "label": "扩展选区", "route": "mod-a",
        "method": "extend_selection_to", "capability": "sheet.selection",
        "shortcuts": [], "status": "supported", "note": "Shift 扩展选区公开操作",
    },
    "sheet.copy": {
        "component": "sheet", "label": "复制选区", "route": "mod-a",
        "method": "copy_selection", "capability": "sheet.clipboard",
        "shortcuts": [{"combo": "Mod+C", "scope": "component"}],
        "status": "supported", "note": "GridSession 内部剪贴板，无新增存储层",
    },
    "sheet.paste": {
        "component": "sheet", "label": "粘贴", "route": "mod-a",
        "method": "paste_clipboard", "capability": "sheet.clipboard",
        "shortcuts": [{"combo": "Mod+V", "scope": "component"}],
        "status": "supported", "note": "保留类型/公式平移/空源清理",
    },
    "sheet.fill": {
        "component": "sheet", "label": "填充", "route": "mod-a",
        "method": "fill_range", "capability": "sheet.fill",
        "shortcuts": [], "status": "supported", "note": "上下/左右填充",
    },
    "sheet.cell.edit": {
        "component": "sheet", "label": "编辑单元格文本/公式", "route": "mod-a",
        "method": "edit_cell", "capability": "sheet.cells",
        "shortcuts": [], "status": "supported", "note": "公式缓存重算由 MOD-A 完成",
    },
    "sheet.cell.set": {
        "component": "sheet", "label": "设置单元格值", "route": "mod-a",
        "method": "set_cell_value", "capability": "sheet.cells",
        "shortcuts": [], "status": "supported", "note": "保留类型语义",
    },
    "sheet.cell.get": {
        "component": "sheet", "label": "读取单元格", "route": "mod-a",
        "method": "get_cell", "capability": "sheet.cells",
        "shortcuts": [], "status": "supported", "note": "读取记录/类型/有效值/公式",
    },
    "sheet.quickSum": {
        "component": "sheet", "label": "快速求和/自动求和", "route": "wps-adapter",
        "capability": "sheet.quick_sum",
        "shortcuts": [{"combo": "Alt+=", "scope": "component"}],
        "status": "limited_degradation",
        "note": "读取选区数值汇总；可选写入 =SUM(range)；不改选区/操作偏好",
    },
    "sheet.toolbar.switch": {
        "component": "sheet", "label": "切换表格工具区", "route": "wps-adapter",
        "capability": "sheet.toolbar_profiles", "shortcuts": [],
        "status": "wps_specific", "note": "仅 WPS 配置状态，不触碰 GridSession",
    },
    "sheet.format.cell": {
        "component": "sheet", "label": "单元格格式", "route": "unsupported",
        "capability": "sheet.cell_formatting", "shortcuts": [],
        "status": "unsupported", "reason": "cell_formatting_unsupported",
        "note": "MOD-A 无格式模型；显式不支持",
    },
    "sheet.macro.run": {
        "component": "sheet", "label": "运行宏", "route": "unsupported",
        "capability": "sheet.macros", "shortcuts": [
            {"combo": "Alt+F8", "scope": "component"}],
        "status": "unsupported", "reason": "macros_unsupported", "note": "不执行宏",
    },
    "sheet.external.reopen": {
        "component": "sheet", "label": "在 WPS 表格中重开校验", "route": "external",
        "capability": "sheet.external_wps_reopen", "shortcuts": [],
        "status": "unverified_external", "reason": "external_wps_unverified",
        "note": "不启动 WPS，不冒充实机验收",
    },
    "sheet.private.open": {
        "component": "sheet", "label": "打开 .et 私有格式", "route": "unsupported",
        "capability": "sheet.private_formats", "shortcuts": [],
        "status": "unsupported", "reason": "wps_private_format_unsupported",
        "note": "不实现私有格式",
    },

    # slides commands
    "slides.insert": {
        "component": "slides", "label": "新建幻灯片", "route": "mod-g",
        "method": "insert_slide", "capability": "slides.page_management",
        "shortcuts": [{"combo": "Mod+M", "scope": "component"}],
        "status": "supported", "note": "调用 SlidesSession.insert_slide",
    },
    "slides.duplicate": {
        "component": "slides", "label": "复制幻灯片", "route": "mod-g",
        "method": "duplicate_slide", "capability": "slides.page_management",
        "shortcuts": [{"combo": "Ctrl+D", "scope": "component"}],
        "status": "supported", "note": "新页/形状/占位符/备注 ID",
    },
    "slides.move": {
        "component": "slides", "label": "移动幻灯片", "route": "mod-g",
        "method": "move_slide", "capability": "slides.page_management",
        "shortcuts": [], "status": "supported", "note": "拖动/换序",
    },
    "slides.delete": {
        "component": "slides", "label": "删除幻灯片", "route": "mod-g",
        "method": "delete_slide", "capability": "slides.page_management",
        "shortcuts": [], "status": "supported", "note": "至少保留一页",
    },
    "slides.notes.set": {
        "component": "slides", "label": "设置备注", "route": "mod-g",
        "method": "set_notes", "capability": "slides.structure",
        "shortcuts": [], "status": "supported", "note": "备注跟随页",
    },
    "slides.select": {
        "component": "slides", "label": "选择对象", "route": "mod-g",
        "method": "select_shapes", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "多选/加选/减选/切换",
    },
    "slides.align": {
        "component": "slides", "label": "对齐", "route": "mod-g",
        "method": "align_shapes", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "左/中/右/上/中/下",
    },
    "slides.distribute": {
        "component": "slides", "label": "分布", "route": "mod-g",
        "method": "distribute_shapes", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "水平/垂直等间距",
    },
    "slides.group": {
        "component": "slides", "label": "组合", "route": "mod-g",
        "method": "group_shapes", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "组/子形状独立 ID",
    },
    "slides.ungroup": {
        "component": "slides", "label": "取消组合", "route": "mod-g",
        "method": "ungroup_shape", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "恢复顶层顺序",
    },
    "slides.text.set": {
        "component": "slides", "label": "编辑文本", "route": "mod-g",
        "method": "set_paragraph_text", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "保留段落 ID/样式/组合",
    },
    "slides.shape.add": {
        "component": "slides", "label": "插入文本框/形状", "route": "mod-g",
        "method": "add_shape", "capability": "slides.objects",
        "shortcuts": [], "status": "supported", "note": "文本框/基本形状",
    },
    "slides.chart.paste": {
        "component": "slides", "label": "粘贴科研图表", "route": "mod-g",
        "method": "paste_chart", "capability": "slides.charts",
        "shortcuts": [], "status": "supported", "note": "动态/冻结普通图绑定",
    },
    "slides.chart.publish": {
        "component": "slides", "label": "发布图表来源", "route": "mod-g",
        "method": "publish_source", "capability": "slides.charts",
        "shortcuts": [], "status": "supported", "note": "只标动态图 stale",
    },
    "slides.chart.refresh": {
        "component": "slides", "label": "刷新动态图表", "route": "mod-g",
        "method": "refresh_dynamic", "capability": "slides.charts",
        "shortcuts": [], "status": "supported", "note": "动态刷新，冻结保持",
    },
    "slides.chart.locate": {
        "component": "slides", "label": "追溯图表来源", "route": "mod-g",
        "method": "locate_chart", "capability": "slides.charts",
        "shortcuts": [], "status": "supported", "note": "定位来源版本/frozenAtVersion",
    },
    "slides.toolbar.switch": {
        "component": "slides", "label": "切换演示工具区", "route": "wps-adapter",
        "capability": "slides.toolbar_profiles", "shortcuts": [],
        "status": "wps_specific", "note": "仅 WPS 配置状态",
    },
    "slides.present": {
        "component": "slides", "label": "从头/当前页放映", "route": "unsupported",
        "capability": "slides.slideshow",
        "shortcuts": [{"combo": "F5", "scope": "component"}],
        "status": "unsupported", "reason": "slideshow_unsupported",
        "note": "无 GUI；MOD-G 未实现 G05",
    },
    "slides.transition.add": {
        "component": "slides", "label": "动画/切换", "route": "unsupported",
        "capability": "slides.animations", "shortcuts": [],
        "status": "unsupported", "reason": "animations_unsupported",
        "note": "MOD-G 未实现 G07",
    },
    "slides.master.edit": {
        "component": "slides", "label": "母版/版式/主题编辑", "route": "unsupported",
        "capability": "slides.master_theme", "shortcuts": [],
        "status": "unsupported", "reason": "master_theme_editing_unsupported",
        "note": "MOD-G 仅保留基本结构，未实现 G04",
    },
    "slides.external.reopen": {
        "component": "slides", "label": "在 WPS 演示中重开校验", "route": "external",
        "capability": "slides.external_wps_reopen", "shortcuts": [],
        "status": "unverified_external", "reason": "external_wps_unverified",
        "note": "不启动 WPS，不冒充实机验收",
    },
    "slides.private.open": {
        "component": "slides", "label": "打开 .dps 私有格式", "route": "unsupported",
        "capability": "slides.private_formats", "shortcuts": [],
        "status": "unsupported", "reason": "wps_private_format_unsupported",
        "note": "不实现私有格式",
    },
}

# Toolbar/ribbon profiles per component: ordered groups and command ids.
TOOLBAR_PROFILES = {
    "word": {
        "home": {
            "label": "开始",
            "groups": [
                {"id": "edit", "label": "编辑", "commands": ["common.undo", "common.redo", "common.save"]},
                {"id": "text", "label": "文字", "commands": ["word.insert.text", "word.style.bold", "word.paragraph.indent"]},
                {"id": "styles", "label": "样式", "commands": ["word.style.apply", "word.style.define", "word.style.resolve"]},
                {"id": "tools", "label": "检查", "commands": ["word.preview.pagination", "word.font.substitution"]},
            ],
        },
        "insert": {
            "label": "插入",
            "groups": [
                {"id": "pages", "label": "页面", "commands": ["word.page.break"]},
                {"id": "blocks", "label": "字段与图", "commands": ["word.field.insert", "word.graph.insert"]},
                {"id": "review", "label": "批注", "commands": ["word.comment.add"]},
            ],
        },
        "layout": {
            "label": "布局",
            "groups": [
                {"id": "page", "label": "页面", "commands": ["word.page.break", "word.preview.pagination"]},
                {"id": "format", "label": "段落与字体", "commands": ["word.paragraph.indent", "word.font.substitution"]},
            ],
        },
        "review": {
            "label": "审阅",
            "groups": [
                {"id": "comments", "label": "批注", "commands": ["word.comment.add"]},
                {"id": "changes", "label": "修订", "commands": ["word.track.changes"]},
                {"id": "refresh", "label": "动态对象", "commands": ["word.dynamic.refresh"]},
            ],
        },
        "view": {
            "label": "视图",
            "groups": [
                {"id": "preview", "label": "预览", "commands": ["word.preview.pagination", "word.font.substitution"]},
                {"id": "window", "label": "窗口", "commands": ["common.tab.next", "common.tab.prev", "common.pane.close"]},
            ],
        },
        "wps": {
            "label": "WPS 兼容",
            "groups": [
                {"id": "compat", "label": "兼容与差异", "commands": ["word.external.reopen", "word.private.open", "word.macro.run"]},
                {"id": "config", "label": "工具区", "commands": ["word.toolbar.switch"]},
            ],
        },
    },
    "sheet": {
        "home": {
            "label": "开始",
            "groups": [
                {"id": "edit", "label": "编辑", "commands": ["common.undo", "common.redo", "common.save"]},
                {"id": "clipboard", "label": "剪贴板", "commands": ["sheet.copy", "sheet.paste"]},
                {"id": "cells", "label": "单元格", "commands": ["sheet.select.cell", "sheet.select.range", "sheet.cell.edit"]},
                {"id": "tools", "label": "工具", "commands": ["sheet.quickSum", "sheet.fill"]},
            ],
        },
        "insert": {
            "label": "插入",
            "groups": [
                {"id": "cells", "label": "单元格", "commands": ["sheet.cell.set", "sheet.fill"]},
                {"id": "config", "label": "工具区", "commands": ["sheet.toolbar.switch"]},
            ],
        },
        "formulas": {
            "label": "公式",
            "groups": [
                {"id": "function", "label": "函数", "commands": ["sheet.quickSum", "sheet.cell.edit"]},
                {"id": "selection", "label": "选区", "commands": ["sheet.select.range", "sheet.select.extend"]},
            ],
        },
        "data": {
            "label": "数据",
            "groups": [
                {"id": "range", "label": "范围", "commands": ["sheet.select.range", "sheet.fill", "sheet.cell.get"]},
                {"id": "config", "label": "工具区", "commands": ["sheet.toolbar.switch"]},
            ],
        },
        "view": {
            "label": "视图",
            "groups": [
                {"id": "window", "label": "窗口", "commands": ["common.tab.next", "common.tab.prev", "common.pane.close"]},
                {"id": "config", "label": "工具区", "commands": ["sheet.toolbar.switch"]},
            ],
        },
        "wps": {
            "label": "WPS 兼容",
            "groups": [
                {"id": "compat", "label": "兼容与差异", "commands": ["sheet.external.reopen", "sheet.private.open", "sheet.macro.run", "sheet.format.cell"]},
                {"id": "config", "label": "工具区", "commands": ["sheet.toolbar.switch"]},
            ],
        },
    },
    "slides": {
        "home": {
            "label": "开始",
            "groups": [
                {"id": "slides", "label": "幻灯片", "commands": ["slides.insert", "slides.duplicate", "slides.move", "slides.delete"]},
                {"id": "objects", "label": "对象", "commands": ["slides.select", "slides.align", "slides.distribute", "slides.group", "slides.ungroup"]},
                {"id": "text", "label": "文本", "commands": ["slides.text.set"]},
                {"id": "charts", "label": "科研图表", "commands": ["slides.chart.paste", "slides.chart.refresh", "slides.chart.locate"]},
            ],
        },
        "insert": {
            "label": "插入",
            "groups": [
                {"id": "slides", "label": "幻灯片", "commands": ["slides.insert", "slides.shape.add"]},
                {"id": "charts", "label": "图表", "commands": ["slides.chart.paste"]},
                {"id": "notes", "label": "备注", "commands": ["slides.notes.set"]},
            ],
        },
        "design": {
            "label": "设计",
            "groups": [
                {"id": "theme", "label": "母版与主题", "commands": ["slides.master.edit", "slides.toolbar.switch"]},
            ],
        },
        "transitions": {
            "label": "切换",
            "groups": [
                {"id": "animation", "label": "动画与切换", "commands": ["slides.transition.add", "slides.present"]},
            ],
        },
        "slideshow": {
            "label": "放映",
            "groups": [
                {"id": "show", "label": "放映", "commands": ["slides.present"]},
            ],
        },
        "wps": {
            "label": "WPS 兼容",
            "groups": [
                {"id": "compat", "label": "兼容与差异", "commands": ["slides.external.reopen", "slides.private.open"]},
                {"id": "config", "label": "工具区", "commands": ["slides.toolbar.switch"]},
            ],
        },
    },
}

UNVERIFIED_EXTERNAL = {
    "word": {
        "component": "word", "wpsLabel": "WPS 文字", "softwareNote": "本机按工单/主人环境说明有 WPS Office 12.1.25205（专有 GUI-only）；本卡未启动、未读取其配置/数据",
        "verified": False, "reason": "headless_boundary_forbids_launching_gui_wps_or_reading_user_config",
        "requiredForVerification": "主人批准的可见窗口/后续阶段，在隔离副本上人工/录屏核对 DOCX 打开无修复提示、分页/样式/字体替换表现",
        "currentEvidence": "轻量 OOXML 结构/内部快照测试仅证明无头内部子集，不等价于 WPS 实机重开",
    },
    "sheet": {
        "component": "sheet", "wpsLabel": "WPS 表格", "softwareNote": "WPS Office 12.1.25205 未启动、未读取配置/数据",
        "verified": False, "reason": "headless_boundary_forbids_launching_gui_wps_or_reading_user_config",
        "requiredForVerification": "主人批准的可见窗口/后续阶段，在隔离副本上核对 XLSX 打开、选区/粘贴/自动求和表现",
        "currentEvidence": "MOD-A 网格公开操作与 WPS 兼容层无头测试，不等价于 WPS 实机",
    },
    "slides": {
        "component": "slides", "wpsLabel": "WPS 演示", "softwareNote": "WPS Office 12.1.25205 未启动、未读取配置/数据",
        "verified": False, "reason": "headless_boundary_forbids_launching_gui_wps_or_reading_user_config",
        "requiredForVerification": "主人批准的可见窗口/后续阶段，在隔离副本上核对 PPTX 打开、动态/冻结图与版式表现",
        "currentEvidence": "MOD-G 无头测试与轻量 PPTX 结构检查，不等价于 WPS 实机",
    },
}


def component_of(command_id):
    return COMMANDS.get(command_id, {}).get("component")


def commands_for(component=None):
    if component is None:
        return dict(COMMANDS)
    return {cid: dict(desc) for cid, desc in COMMANDS.items()
            if desc["component"] in (component, "common")}


def shortcut_map(component, overrides=None):
    """Effective WPS shortcut map for a component (component + global commands)."""
    result = {}
    for cid, desc in COMMANDS.items():
        if desc["component"] not in (component, "common"):
            continue
        for item in desc.get("shortcuts") or []:
            combo = item["combo"]
            scope = item.get("scope", "component")
            if scope == "global" or desc["component"] == component:
                result[combo] = cid
    if overrides:
        # overrides: {command_id: combo} replaces any previous combo for that command
        for cid, combo in overrides.items():
            if cid not in COMMANDS or COMMANDS[cid]["component"] not in (component, "common"):
                continue
            for old in [c for c, c2 in result.items() if c2 == cid]:
                del result[old]
            result[combo] = cid
    return result


def validate_catalog():
    errors = []
    for cid, desc in COMMANDS.items():
        cap = desc.get("capability")
        if cap not in CAPABILITIES:
            errors.append("command %s references unknown capability %s" % (cid, cap))
        comp = desc.get("component")
        if comp not in ("common",) and comp not in COMPONENTS:
            errors.append("command %s has unknown component %s" % (cid, comp))
        if cap in CAPABILITIES and comp != "common" and CAPABILITIES[cap]["component"] != comp:
            errors.append("command %s component %s differs from capability %s component %s"
                          % (cid, comp, cap, CAPABILITIES[cap]["component"]))
        if desc.get("route") == "shell" and not desc.get("shellCommand"):
            errors.append("shell command %s missing shellCommand" % cid)
        if desc.get("status") not in ("supported", "limited_degradation", "wps_specific",
                                      "unsupported", "unverified_external"):
            errors.append("command %s has invalid status %r" % (cid, desc.get("status")))
    for comp, profiles in TOOLBAR_PROFILES.items():
        if comp not in COMPONENTS:
            errors.append("unknown profile component %s" % comp)
            continue
        for pid, profile in profiles.items():
            if not profile.get("groups"):
                errors.append("profile %s/%s has no groups" % (comp, pid))
            for group in profile.get("groups") or []:
                for cid in group.get("commands") or []:
                    if cid not in COMMANDS:
                        errors.append("profile %s/%s references unknown command %s" % (comp, pid, cid))
                    elif COMMANDS[cid]["component"] not in (comp, "common"):
                        errors.append("profile %s/%s uses command %s from %s"
                                      % (comp, pid, cid, COMMANDS[cid]["component"]))
        for pid in COMPONENTS[comp]["profiles"]:
            if pid not in profiles:
                errors.append("component %s missing declared profile %s" % (comp, pid))
    for comp in COMPONENTS:
        smap = shortcut_map(comp)
        # within one component effective map is already keyed by combo; detect duplicate
        # command shortcuts from catalog definitions explicitly
        seen = {}
        for cid, desc in COMMANDS.items():
            if desc["component"] not in (comp, "common"):
                continue
            for item in desc.get("shortcuts") or []:
                combo = item["combo"]
                if combo in seen and seen[combo] != cid:
                    errors.append("shortcut conflict in %s: %s vs %s at %s"
                                  % (comp, seen[combo], cid, combo))
                seen[combo] = cid
        for combo in smap:
            pass
    return {"ok": not errors, "errors": errors,
            "schemaVersion": SCHEMA_VERSION,
            "componentCount": len(COMPONENTS), "commandCount": len(COMMANDS),
            "capabilityCount": len(CAPABILITIES),
            "profileCount": sum(len(v) for v in TOOLBAR_PROFILES.values())}


VALIDATION = validate_catalog()
