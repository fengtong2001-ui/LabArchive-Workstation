"""Curated, read-only catalog assessments derived from existing reviewed evidence.

Only the 104 seed rows in docs/workstation/catalog.tsv are assessed.  Every
assessment cites repository-relative evidence paths that the report builder
verifies before emitting anything.  A row is counted as passed only when its
catalog pass condition is met by reviewed assertions in the documented internal
scope and no essential sub-capability is limited-degradation/unverified/missing.
"""
from __future__ import annotations

MA = "docs/workstation/evidence/MOD-A/MOD-A-build-01/"
MB = "docs/workstation/evidence/MOD-B/MOD-B-build-01/"
MC = "docs/workstation/evidence/MOD-C/MOD-C-build-01/"
MD = "docs/workstation/evidence/MOD-D/MOD-D-build-01/"
ME = "docs/workstation/evidence/MOD-E/MOD-E-build-01/"
MF = "docs/workstation/evidence/MOD-F/MOD-F-build-01/"
MG = "docs/workstation/evidence/MOD-G/MOD-G-build-01/"
MH = "docs/workstation/evidence/MOD-H/MOD-H-build-01/"
MI = "docs/workstation/evidence/MOD-I/MOD-I-build-01/"
MJ = "docs/workstation/evidence/MOD-J/MOD-J-build-01/"
MK = "docs/workstation/evidence/MOD-K/MOD-K-build-01/"

T_GRID = ("tests/grid/README.md", "tools/grid/run_grid_tests.py")
T_PRISM = ("tests/prism/README.md", "tools/prism/run_prism_tests.py")
T_IMAGE = ("tests/image/README.md", "tools/image/run_image_tests.py")
T_PLOTS = ("tests/plots/README.md", "tools/plots/run_plots_tests.py")
T_DOC = ("tests/document/README.md", "tools/document/run_document_tests.py")
T_SLIDES = ("tests/slides/README.md", "tools/slides/run_slides_tests.py")
T_EVENTS = ("tests/events/README.md", "tools/events/run_events_tests.py")
T_STATS = ("tests/statistics/README.md", "tools/statistics/run_statistics_tests.py")
T_REFS = ("tests/references/README.md", "tools/references/run_references_tests.py")
T_VEC = ("tests/vector/README.md", "tools/vector/run_vector_tests.py")


def _e(status, evidence, gap, limitations=(), unverified=(), deps=(),
       extra_acceptance=()):
    return {
        "status": status,
        "evidence": list(evidence),
        "gap": gap,
        "limitations": list(limitations),
        "unverifiedItems": list(unverified),
        "dependencies": list(deps),
        "extraAcceptance": list(extra_acceptance),
    }


ASSESSMENTS = {}

# ---------------------------------------------------------------- MOD-A Excel
ASSESSMENTS.update({
    "A01": _e(
        "passed_within_documented_scope",
        [MA + "03-a01-selection-edit.json", MA + "09-final-check.txt"] + list(T_GRID),
        "内部无头表格断言通过（A01_01–12）：双击编辑/Shift 扩选/粘贴矩形仅改目标区域、文本编号 0007 不转数字、撤销恢复。",
        ["无真实 GUI/Excel/WPS 窗口交互、系统输入法、剪贴板与录屏；内部无头表格模型范围。"],
        ["真实 Microsoft Excel/WPS 界面、输入法、剪贴板与人工验收录屏未验。"]),
    "A02": _e(
        "passed_within_documented_scope",
        [MA + "04-a02-formula-fill.json", MA + "09-final-check.txt"] + list(T_GRID),
        "内部断言通过（A02_01–11）：相对/混合/绝对引用填充、公式文本与缓存值分离、重算一次、本地环具体路径拒绝。",
        ["公式仅标准库子集函数；无数组/跨表本地引用/样式/透视/图表；非完整电子表格引擎。"],
        ["真实 Microsoft Excel/WPS 公式引擎互操作与重开未验。"]),
    "A03": _e(
        "passed_within_documented_scope",
        [MA + "05-a03-crossfile.json", MA + "09-final-check.txt",
         "core/links/README.md"] + list(T_GRID),
        "内部断言通过（A03_01–08）：通过 LINK-01 端口建立 source cell→target formula 边、跨窗格框选、改源更新一次、撤销恢复、跨文件环具体路径回滚。",
        ["仅单层源单元格/源公式→目标公式单元格同步；无多级派生链、后台队列/取消/进度；不写真实工作簿。",],
        ["真实 Excel/WPS 跨工作簿链接与重开未验。"]),
    "A04": _e(
        "not_implemented",
        [MA + "README.md", "editors/grid/README.md", "adapters/grid_formats/README.md"],
        "筛选与多列排序未实现：editors/grid README 明确不支持筛选/排序；本卡未运行 A04 用例。",
        ["无筛选隐藏/清除、排序稳定身份/公式跟随实现。"],
        ["筛选排序行为与真实 Excel/WPS 对拍未验。"], ["MOD-A"]),
    "A05": _e(
        "not_implemented",
        [MA + "README.md", "editors/grid/README.md", "adapters/grid_formats/README.md"],
        "样式、冻结窗格、分页与打印未实现：grid 模型无单元格样式/视图/打印模型；xlsx 适配器对样式/合并/冻结等显式 unsupported_capability。",
        ["无边框/数值格式/冻结窗格/分页/打印区域模型。"],
        ["重开后样式/视图/打印一致性与真实 Excel/WPS 未验。"], ["MOD-A"]),
    "A06": _e(
        "not_implemented",
        [MA + "README.md", "editors/grid/README.md"],
        "透视表与图表未实现：grid README 明确不支持图表/透视；无分组汇总、样本追加刷新与系列引用模型。",
        ["无 pivot/chart 模型与联动刷新。"],
        ["真实 Excel/WPS 透视与图表刷新未验。"], ["MOD-A"]),
    "A07": _e(
        "not_implemented",
        [MA + "README.md", "editors/grid/README.md"],
        "数据工具（分列、去重、校验、条件格式）未实现，未运行 A07 用例。",
        ["无受影响行预览/取消语义、条件格式模型。"],
        ["真实 Excel/WPS 数据工具行为未验。"], ["MOD-A"]),
    "A08": _e(
        "not_implemented",
        [MA + "README.md", "editors/grid/README.md", "adapters/grid_formats/README.md"],
        "高级工作簿（动态数组、外部连接、宏）未实现：xlsx 适配器对宏 vbaProject/外部连接/数组公式/未知样式部件显式拒绝；无宏执行。",
        ["仅基本公式子集与有限 xlsx 部件；不支持动态数组/连接/宏。"],
        ["真实 Excel 动态数组/外部连接/宏工作簿往返未验。"], ["MOD-A"]),
})

# ---------------------------------------------------------------- MOD-B WPS
ASSESSMENTS.update({
    "B01": _e(
        "passed_within_documented_scope",
        [MB + "03-b01-multi-component-tabs.json", MB + "09-final-check.txt",
         "adapters/wps_config/README.md", "tests/wps/README.md",
         "tools/wps/run_wps_tests.py"],
        "B01_01–09 通过：文字/表格/演示三组件标签并用真实会话经 SHELL-01/WorkbenchShell 挂载，切换保留各自光标/选区/焦点，拖分屏，编辑/撤销/保存仅作用于焦点文件，关闭重开保持会话。",
        ["无头壳层/适配器组合，不是真实 WPS GUI；不读写用户 WPS 配置/数据。"],
        ["真实 WPS 12.1.25205 窗口、标签拖拽、系统输入法与录屏未验。"]),
    "B02": _e(
        "partial",
        [MB + "04-b02-sheet-habits.json", "adapters/wps_config/README.md",
         "tests/wps/README.md"],
        "选区/框选扩展、复制粘贴矩形、公式填充经 MOD-A 公开接口通过；但快速求和 sheet.quick_sum 声明为 limited_degradation（仅数值选区扫描与可选 =SUM，无格式/启发式），单元格格式 sheet.cell_formatting 显式 unsupported，故 B02 不计通过。",
        ["快速求和仅有限降级；无单元格格式/筛选启发式/表格工具区样式。"],
        ["真实 WPS 表格工具区/格式与快捷键分发未验。"], ["MOD-A"],
        ["为快速求和补齐格式/条件/筛选规则或明确受控范围并逐项断言；真实 WPS 表格副本人工复核。"]),
    "B03": _e(
        "partial",
        [MB + "05-b03-word-editing-ime.json", "adapters/wps_config/README.md",
         "tests/wps/README.md"],
        "IME 组合抑制/提交/取消、样式定义应用、分页预览与字体 fallback 检查已测；但段落缩进 word.paragraph_indent 为全角空格 shim，word.pagination_preview/word.font_substitution 均为 limited_degradation（MOD-F 无原生缩进与 fontFamily），故 B03 不计通过。",
        ["无原生段落缩进/字体族属性；分页为确定性行数估算；字体替换仅配置级检查。"],
        ["真实 WPS/系统 IME 候选窗、中文排版与真实字体渲染未验。"], ["MOD-F"],
        ["在 MOD-F 增加原生段落缩进与字体族/替换模型或明确降级契约及独立断言；真实 WPS/IME 人工复核。"]),
    "B04": _e(
        "partial",
        [MB + "README.md", "adapters/wps_config/README.md", "editors/slides/README.md"],
        "MOD-G 提供页面插入/复制/拖动/备注与对象编辑（G01–G02），但 WPS B04 无独立组合断言，且版式切换/母版主题编辑（slides.master_theme）显式 unsupported，占位符版式切换未实现。",
        ["仅共享 SlidesSession 基础编辑；无版式/母版/主题切换。"],
        ["WPS 演示真实重开、版式切换与缩略图/备注核对未验。"], ["MOD-B", "MOD-G"],
        ["实现版式切换与占位符编辑并新增 B04 组合断言；真实 WPS 演示副本重开复核。"]),
    "B05": _e(
        "partial",
        [MB + "README.md", "demo/s1/README.md", "demo/s2/README.md",
         "demo/s3/README.md", "core/links/README.md"],
        "已有 LINK-01 引用/冻结协议、S1 表格→文档动态字段/图及 S3/S4 同源组版/引文用例；但 WPS 专属“表格粘贴链接至文字与演示，一次改数同时影响两个动态对象”未形成/运行 B05 用例，无法按 B05 通过。",
        ["通用链接与 S1/S4 场景存在，非 WPS B05 专属验证。"],
        ["WPS 文字+演示两动态对象同批刷新与真实重开未验。"], ["MOD-A", "MOD-F", "MOD-G", "LINK-01"],
        ["新增 B05 组合夹具：表格选区粘贴链接到文字和演示两对象，改源一次仅两动态对象同批刷新并有撤销/冻结隔离；真实 WPS 重开复核。"]),
    "B06": _e(
        "unverified",
        [MB + "07-external-wps-reopen-unverified.json", "adapters/wps_config/README.md",
         "adapters/doc_formats/README.md", "adapters/grid_formats/README.md",
         "adapters/slide_formats/README.md"],
        "DOCX/XLSX/PPTX 仅有内部 OOXML 子集适配器往返（且受各自部件/元素拒绝矩阵限制），真实 WPS 重开无修复提示/未编辑部件保持未验证：wps_config 外部报告 verified=false，三组件 *.external.reopen 显式 unsupported_capability/external_wps_unverified。",
        ["内部 DOCX/XLSX/PPTX 轻量适配器非真实 WPS 兼容性验证。"],
        ["真实 WPS 文字/表格/演示重开 DOCX/XLSX/PPTX 且无修复提示未验。"], ["MOD-B", "MOD-F", "MOD-A", "MOD-G"],
        ["在批准的隔离桌面会话以真实 WPS 打开三格式合成副本，记录修复提示/未编辑部件/差异与回退。"]),
    "B07": _e(
        "not_implemented",
        [MB + "README.md", "adapters/wps_config/README.md"],
        "WPS 私有格式（.wps/.et/.dps）导入编辑/写回未实现：wps_config 显式 wps_private_format_unsupported。",
        ["无专有格式解析或转换损失/只读展示模型。"],
        ["WPS/ET/DPS 各方向真实往返未验。"], ["MOD-B"]),
    "B08": _e(
        "not_implemented",
        [MB + "README.md", "adapters/wps_config/README.md"],
        "模板、打印、PDF 导出、批量另存与中文字体核对未实现，明确的 GUI-only/外部依赖范围未启动。",
        ["无模板套用/打印/PDF/批量导出管线。"],
        ["真实 WPS 打印/PDF/模板与字体输出未验。"], ["MOD-B"]),
})

# ---------------------------------------------------------------- MOD-C Prism
ASSESSMENTS.update({
    "C01": _e(
        "passed_within_documented_scope",
        [MC + "04-c01-column-exclusion.json", MC + "09-final-check.txt"] + list(T_PRISM),
        "内部断言通过（C01_01–07）：Column 表粘贴两列、排除格保留值/标志、空值可区分且不可排除、重开保留标志/空值、包含恢复。",
        ["仅独立双样本 Column 表无头模型；无 Grouped/XY/重复子列。"],
        ["真实 GraphPad Prism 界面/重开未验。"]),
    "C02": _e(
        "partial",
        [MC + "05-c02-ttest-parameters.json", MC + "README.md",
         MC + "08-ref01-baseline-compare.txt", "workers/stats/README.md"],
        "等方差与 Welch 的 t、df、P 对照 REF-01/PLAN 独立基准通过；但 Welch 置信区间无独立参考基准，仅做有限性与区间包含差值结构核对并登记未验（Q01_06），不满足“t、df、P 和区间逐项独立基准”，故 C02 不计通过。",
        ["Welch CI 缺独立数值基准；仅独立双样本双侧 t 检验（等方差/Welch），无其他检验。"],
        ["Welch 置信区间独立基准未验；真实 Prism 结果面板对拍未验。"], ["MOD-C"],
        ["从独立参考生成 Welch CI 数值基准并断言；真实 Prism 同参数输出对照。"]),
    "C03": _e(
        "passed_within_documented_scope",
        [MC + "06-c03-graph-version-style.json", MC + "09-final-check.txt"] + list(T_PRISM),
        "内部断言通过（C03_01–09）：两系列图点形/颜色/线宽样式、改数结果与图同 resultVersion、冻结副本不变、撤销重做保持样式、结构化 result/graph 输出。",
        ["仅两系列无头图模型与结构化 JSON；无真实渲染画布/导出。"],
        ["真实 Prism 图表渲染与界面交互未验。"]),
    "C04": _e(
        "not_implemented",
        [MC + "README.md", "editors/prism/README.md"],
        "Grouped、XY、重复值子列未实现；无分组/子列映射/配对错位拒绝模型。",
        ["仅 Column 表；未实现分组/子列/配对。"],
        ["真实 Prism 分组表与子列对拍未验。"], ["MOD-C"]),
    "C05": _e(
        "not_implemented",
        [MC + "README.md", "editors/prism/README.md", "workers/stats/README.md"],
        "方差分析、单/双因素与多重比较未实现；workers/stats 仅独立双样本 t 检验。",
        ["无 ANOVA/多重比较/校正方法。"],
        ["真实 Prism 方差分析与多重比较基准未验。"], ["MOD-C", "workers/stats"]),
    "C06": _e(
        "not_implemented",
        [MC + "README.md", "editors/prism/README.md"],
        "多图组合、误差线、显著性标记与 SVG 导出未实现；无 SVG/矢量导出管线。",
        ["无布局组合/误差线/显著性标记/SVG 渲染。"],
        ["真实 Prism 版式导出与矢量放大清晰度未验。"], ["MOD-C"]),
    "C07": _e(
        "not_implemented",
        [MC + "README.md", "editors/prism/README.md"],
        "非线性曲线拟合（初值、约束、权重、收敛诊断）未实现。",
        ["无曲线拟合与参数区间/收敛模型。"],
        ["真实 Prism 非线性拟合与基准未验。"], ["MOD-C"]),
    "C08": _e(
        "not_implemented",
        [MC + "README.md", "editors/prism/README.md"],
        "生存分析（时间、删失、分组、风险集与检验）未实现。",
        ["无生存分析模型。"],
        ["真实 Prism 生存分析与基准未验。"], ["MOD-C"]),
})

# ------------------------------------------------------------ MOD-D ImageJ
IMAGEJ_COMMON = [MD + "README.md", "tests/image/README.md", MD + "ADR-03-image-engine.md"]
for cid, title, ev, gap, limit, unv in [
    ("D01", "像素与显示",
     MD + "03-d01-display-vs-pixels.json",
     "ImageJ1 1.54p headless helper 实测（imagej-classic 内部配置档）：16 位灰阶打开、显示窗口/亮度/对比度/旋转后显示预览变化而原始像素散列与版本不变、reset_display 复原、改原始像素与显示分离。",
     "内部 imagej-classic 配置档（8 位显示输出），非真实 ImageJ.app GUI；无彩色/多通道显示。",
     "真实 ImageJ.app 1.53 桌面界面/GUI/插件/录屏与彩色图像未验。"),
    ("D02", "区域测量",
     MD + "04-d02-roi-measurements.json",
     "ImageJ1 1.54p headless helper 实测（imagej-classic 配置档）：2×2 合成图全图/子区 ROI 面积、均值、标准差、IntDen/RawIntDen 与 REF-01 S2 独立基准及手算一致；结果行含 ImageJ ResultsTable 列；locate_result 反查原图/版本/ROI。",
     "仅灰阶 8/16 位矩形/椭圆 ROI 内部测量；无 GUI 选区交互/录屏。",
     "真实 ImageJ.app 桌面 ROI 交互、椭圆/多边形界面与插件未验。"),
    ("D03", "标定与单位",
     MD + "05-d03-calibration-profiles.json",
     "ImageJ1 1.54p headless helper 实测（imagej-classic 配置档）：像素宽高标定/物理面积换算、显示旋转与显示窗口不改测量、旧结果行保留旧标定；非 0 frame/channel 显式拒绝。",
     "imagej-classic 为内部配置档（8 位显示输出、无 frame/channel）；非真实 ImageJ 桌面。",
     "真实 ImageJ.app 桌面标定对话框/单位与实际重开未验。"),
]:
    ASSESSMENTS[cid + "-ImageJ"] = _e(
        "passed_within_documented_scope",
        [ev, MD + "09-final-check.txt", MD + "07-adapter-ref01-check.json"] + list(T_IMAGE),
        gap, [limit], [unv])

ASSESSMENTS.update({
    "D01-Fiji": _e(
        "partial",
        [MD + "03-d01-display-vs-pixels.json", "editors/image/README.md",
         MD + "09-final-check.txt"] + list(T_IMAGE),
        "内部 fiji 配置档（16 位显示输出）共享同一 ImageJ1 helper 并通过 D01_fiji 断言；但 referenceKind=internal-profile，真实 Fiji 未安装/未启动，不能作为 Fiji 产品实机通过，故不计通过。",
        ["fiji 仅为内部配置档（16 位显示输出），非 Fiji 应用/插件环境。"],
        ["真实 Fiji 桌面安装/启动/界面/插件/保存未验。"], ["MOD-D"],
        ["在批准的隔离环境安装/启动真实 Fiji，复跑 16 位显示、窗口调整与原始像素不变断言。"]),
    "D02-Fiji": _e(
        "partial",
        [MD + "04-d02-roi-measurements.json", "editors/image/README.md",
         MD + "09-final-check.txt"] + list(T_IMAGE),
        "内部 fiji 配置档通过 2×2 全图/子区 ROI 手算断言（共享 ImageJ1 helper）；真实 Fiji 未安装/未验，产品级不计通过。",
        ["fiji 仅为内部配置档，非真实 Fiji 运行。"],
        ["真实 Fiji ROI 工具、结果表与重开未验。"], ["MOD-D"],
        ["真实 Fiji 中建立/测量 ROI 并核对结果表与独立基准。"]),
    "D03-Fiji": _e(
        "partial",
        [MD + "05-d03-calibration-profiles.json", "editors/image/README.md",
         MD + "09-final-check.txt"] + list(T_IMAGE),
        "内部 fiji 配置档通过标定/旋转/物理面积断言，并仅以元数据方式支持 frame/channel（不实现真实堆栈像素切换）；真实 Fiji 未安装/未验，产品级不计通过。",
        ["fiji 内部配置档仅记录 frame/channel 元数据；真实 Fiji 环境未验。"],
        ["真实 Fiji 标定、堆栈维度与结果表未验。"], ["MOD-D"],
        ["真实 Fiji 中复核标定/旋转测量与堆栈维度元数据。"]),
    "D04-ImageJ": _e(
        "not_implemented",
        [MD + "README.md", "editors/image/README.md"] + list(T_IMAGE),
        "ImageJ 通道与堆栈切换未实现：imagej-classic 仅默认 frame=0/channel=0，非 0 显式 unsupported_capability；无跨帧像素加载与选区复制防串图。",
        ["无真实堆栈像素加载/通道切换/跨帧复制选区。"],
        ["真实 ImageJ 堆栈/通道切换与结果维度未验。"], ["MOD-D"]),
    "D04-Fiji": _e(
        "partial",
        [MD + "05-d03-calibration-profiles.json", "editors/image/README.md",
         "tests/image/README.md"],
        "fiji 内部配置档支持记录非负 frame/channel 索引并随 ROI 结果行/locate_result 保存（set_stack_position(2,1) 断言通过）；但明确不实现真实堆栈像素加载、跨帧切图或复制选区防串图，且真实 Fiji 未验，故 D04 不计通过。",
        ["仅 frame/channel 元数据；无真实多帧图像/跨帧选区复制。"],
        ["真实 Fiji 堆栈加载/通道切换/跨帧复制未验。"], ["MOD-D"],
        ["实现真实多帧/通道像素加载与跨帧选区复制测试，并以真实 Fiji 复核。"]),
    "D05-ImageJ": _e(
        "partial",
        [MD + "README.md", "tests/image/README.md", "tools/image/run_image_tests.py",
         "adapters/imagej/README.md"],
        "helper P03 验证 ImageJ 阈值 100–255 像素统计与 ParticleAnalyzer 颗粒分析，但编辑器会话无阈值上下限预览、派生图层提交/撤销工作流，D05 不计通过。",
        ["无阈值掩膜编辑会话/派生图层/撤销集成。"],
        ["真实 ImageJ 阈值交互、掩膜提交与结果复核未验。"], ["MOD-D"],
        ["实现阈值上下限预览、派生图层提交/撤销与边界像素计数断言。"]),
    "D05-Fiji": _e(
        "partial",
        [MD + "README.md", "tests/image/README.md", "tools/image/run_image_tests.py",
         "adapters/imagej/README.md"],
        "helper P03 有阈值与颗粒分析能力，但无阈值掩膜提交派生图层/撤销工作流；真实 Fiji 未安装/未验，D05 不计通过。",
        ["无阈值掩膜编辑工作流；fiji 配置仅内部模拟。"],
        ["真实 Fiji 阈值/掩膜与撤销未验。"], ["MOD-D"],
        ["同 ImageJ 实现掩膜工作流，并在真实 Fiji 中验证掩膜边界与撤销。"]),
    "D06-ImageJ": _e(
        "not_implemented",
        [MD + "README.md", "editors/image/README.md", "adapters/imagej/README.md"],
        "批处理（同名目录处理链、取消与来源追踪）未实现；无批处理队列/取消/输出目录模型。",
        ["无批处理/取消/来源报表。"],
        ["真实 ImageJ/Fiji 批处理与取消行为未验。"], ["MOD-D"]),
    "D06-Fiji": _e(
        "not_implemented",
        [MD + "README.md", "editors/image/README.md", "adapters/imagej/README.md"],
        "Fiji 批处理/宏队列/取消与来源追踪未实现。",
        ["无批处理/取消/来源报表。"],
        ["真实 Fiji 批处理、宏与取消行为未验。"], ["MOD-D"]),
    "D07-ImageJ": _e(
        "not_implemented",
        [MD + "README.md", "adapters/imagej/README.md"],
        "宏与插件评估未实现：适配器明确不执行宏/未知脚本，无插件版本评估/缺失插件提示模型；仅具备安全拒绝。",
        ["不执行未知脚本；无插件/脚本评估与版本诊断。"],
        ["真实 ImageJ 宏/插件兼容与缺失报告未验。"], ["MOD-D"]),
    "D07-Fiji": _e(
        "not_implemented",
        [MD + "README.md", "adapters/imagej/README.md", "editors/image/README.md"],
        "Fiji 插件/宏评估与受控参数执行未实现；不执行未知脚本，真实 Fiji 未安装。",
        ["无插件评估/脚本参数执行；真实 Fiji 未验。"],
        ["真实 Fiji 插件/宏与版本依赖未验。"], ["MOD-D"]),
    "D08-ImageJ": _e(
        "not_implemented",
        [MD + "README.md", "editors/image/README.md", "adapters/imagej/README.md"],
        "复合组图（合并通道、标尺、标注、历史与分辨率缩放导出）未实现。",
        ["无复合图版/标尺/标注/导出管线。"],
        ["真实 ImageJ 复合图版与标尺导出未验。"], ["MOD-D"]),
    "D08-Fiji": _e(
        "not_implemented",
        [MD + "README.md", "editors/image/README.md", "adapters/imagej/README.md"],
        "Fiji 复合组图/合并通道/标尺标注导出未实现。",
        ["无复合图版/标尺/标注/导出管线。"],
        ["真实 Fiji 复合图版与标尺导出未验。"], ["MOD-D"]),
})

# ---------------------------------------------------------------- MOD-E Origin
ASSESSMENTS.update({
    "E01": _e(
        "passed_within_documented_scope",
        [ME + "03-e01-column-roles.json", ME + "09-final-check.txt"] + list(T_PLOTS),
        "内部断言通过（E01_01–03）：MOD-A 合成列声明 X/Y/误差稳定 fieldId，列重排/移动不改字段 ID、角色、数据或曲线绑定；被用字段改角色显式拒绝。",
        ["无头模型与确定性字段 ID；无真实 Origin GUI/工程。"],
        ["真实 Origin/OriginPro 列角色界面与原生工程重开未验。"]),
    "E02": _e(
        "passed_within_documented_scope",
        [ME + "04-e02-layer-axis-editing.json", ME + "09-final-check.txt"] + list(T_PLOTS),
        "内部断言通过（E02_01–03）：轴范围/刻度/单位/标题与曲线样式/图例编辑为独立撤销步骤，原数据与拟合记录不变；多轴/多图层基础隔离与非法参数显式错误。",
        ["多轴/多图层基础容器；无共享轴联动/模板/三维。"],
        ["真实 Origin 坐标轴/曲线编辑界面与重开未验。"]),
    "E03": _e(
        "passed_within_documented_scope",
        [ME + "05-e03-linear-fit.json", ME + "09-final-check.txt"] + list(T_PLOTS),
        "内部断言通过（E03_01–06）：x=0,1,2 y=1,3,5 斜率 2/截距 1/残差≈0；拟合记录/引擎版本/inputDigest/残差表/拟合曲线；样式编辑不重算，手算加权与排除用例一致。",
        ["仅确定性线性最小二乘子集；无原生 Origin 引擎对照。"],
        ["真实 Origin 拟合引擎与原生 .opj/.opju 往返未验。"]),
    "E04": _e(
        "not_implemented",
        [ME + "README.md", "editors/plots/README.md", "editors/plots/profiles.py"],
        "多图叠加/共享 X 轴联动未实现（profiles 显式 unsupported）；仅单绘图区多图层基础隔离。",
        ["无共享轴同步/组合图层联动。"],
        ["真实 Origin 多图叠加与共享轴联动未验。"], ["MOD-E"]),
    "E05": _e(
        "not_implemented",
        [ME + "README.md", "editors/plots/README.md", "editors/plots/profiles.py"],
        "矩阵图、热图和等高线未实现（显式 unsupported）。",
        ["无矩阵/热图/等高线模型。"],
        ["真实 Origin 矩阵图与空值/色标行为未验。"], ["MOD-E"]),
    "E06": _e(
        "partial",
        [ME + "05-e03-linear-fit.json", "editors/plots/README.md",
         "editors/plots/profiles.py", "workers/plots/README.md"],
        "支持线性最小二乘子集：正权重、闭区间 xRange、逐点排除原因、完整残差表与拟合记录；但 profiles 明确 E06 为 limited_degradation（仅线性拟合，不含非线性/多项式/鲁棒/置信带），故 E06 不计通过。",
        ["仅线性最小二乘有限降级；无非线性/多项式/鲁棒/置信区间。"],
        ["真实 Origin 完整拟合操作/权重/约束/置信带对照未验。"], ["MOD-E", "workers/plots"],
        ["实现非线性/多项式/鲁棒与置信带拟合或收敛基准并对照独立参考；真实 Origin 样本复核。"]),
    "E07": _e(
        "not_implemented",
        [ME + "README.md", "editors/plots/README.md", "editors/plots/profiles.py"],
        "图模板保存与批量应用未实现（显式 unsupported）。",
        ["无模板/批图与重绑映射模型。"],
        ["真实 Origin 模板套用与批量图未验。"], ["MOD-E"]),
    "E08": _e(
        "not_implemented",
        [ME + "README.md", "editors/plots/README.md", "editors/plots/profiles.py"],
        "三维曲面与原生 Origin 工程交换未实现，真实 Origin/GUI 未验。",
        ["无 3D/矩阵/原生工程读写。"],
        ["真实 Origin 三维与 .opj/.opju 往返未验。"], ["MOD-E"]),
})

# ---------------------------------------------------------------- MOD-F Word
ASSESSMENTS.update({
    "F01": _e(
        "passed_within_documented_scope",
        [MF + "03-f01-text-style-pagination.json", MF + "09-final-check.txt"] + list(T_DOC),
        "内部断言通过（F01_01–09）：中文输入、光标/样式继承链/环拒绝、段落顺序、keepWithNext 标题、跨页复制粘贴保留样式与分页、撤销恢复、删除带批注段落清理批注。",
        ["无头文档模型与确定性行数/分页估算；非真实排版引擎。"],
        ["真实 Microsoft Word/WPS 界面、输入法与渲染排版未验。"]),
    "F02": _e(
        "passed_within_documented_scope",
        [MF + "04-f02-dynamic-fields.json", MF + "09-final-check.txt"] + list(T_DOC),
        "内部断言通过（F02_01–07）：S1 P 值动态字段 11 位精度显示、来源 Raw!B2:B4/输入版本/参数定位、改源 stale 不显示旧值冒充新值、refresh 更新、冻结字段不变、快照重开与再次更新后定位保持。",
        ["DOCX 导出为可见文本而非 Word 复杂域代码（显式降级）；无真实 Word 重开。"],
        ["真实 Word/WPS DOCX 重开、复杂域/书签交互与排版未验。"]),
    "F03": _e(
        "passed_within_documented_scope",
        [MF + "05-f03-graph-images.json", MF + "09-final-check.txt"] + list(T_DOC),
        "内部断言通过（F03_01–07）：动态图与冻结副本分离、改源 stale/refresh 只更新动态图并保持冻结原 PNG/版本、图注/书签/版本可追溯、DOCX 导出两份可见 PNG 且重读哈希一致。",
        ["PNG 为确定性合成统计图；DOCX 只含静态 PNG/无 Word 图表对象；外部 Word 未验。"],
        ["真实 Word/WPS 图表对象、重开渲染与编辑未验。"]),
    "F04": _e(
        "partial",
        [MF + "README.md", "editors/document/README.md", "adapters/doc_formats/README.md"],
        "仅有单一 header1 页眉部件、显式分页块与行数分页估算；无分节、页脚、页码、横向页面，DOCX 适配器不完整支持节/页眉页脚/外部重开，故 F04 不计通过。",
        ["无分节/页脚/页码/横向节模型；页眉仅单部件。"],
        ["真实 Word 分节/页眉页脚/页码/横向页面重开未验。"], ["MOD-F"],
        ["扩展 DocumentSession 与 DOCX 部件支持分节/页眉页脚/页码/横向节并断言重开；真实 Word 复核。"]),
    "F05": _e(
        "partial",
        [MF + "03-f01-text-style-pagination.json", "editors/document/README.md",
         "adapters/doc_formats/README.md"],
        "仅支持单条段落级批注 add_comment；无修订模式/接受拒绝/回复/作者范围管理，DOCX 修订元素显式 unsupported_capability，故 F05 不计通过。",
        ["批注仅段落级/无回复；无修订追踪与接受/拒绝。"],
        ["真实 Word 修订/批注/审阅窗格重开未验。"], ["MOD-F"],
        ["实现批注回复/范围与修订追踪/接受拒绝及 DOCX 部件往返；真实 Word 审阅复核。"]),
    "F06": _e(
        "partial",
        [MF + "05-f03-graph-images.json", "editors/document/README.md",
         "demo/s2/README.md", "editors/references/README.md"],
        "图注/书签与 MOD-J CitationPort 引文展示段落可用；但无 Word 自动目录(TOC)、交叉引用自动更新与原生引文域，故 F06 不计通过。",
        ["无 TOC/交叉引用生成更新；引文为 CitationPort 段落有限降级。"],
        ["真实 Word 引文域/目录/交叉引用重排更新未验。"], ["MOD-F", "MOD-J"],
        ["实现稳定段落的目录/交叉引用/引文锚点与重排更新，并验证 DOCX 往返；真实 Word 复核。"]),
    "F07": _e(
        "not_implemented",
        [MF + "README.md", "editors/document/README.md", "adapters/doc_formats/README.md"],
        "复杂排版（嵌套表格、浮动对象、脚注、公式）未实现；适配器对嵌套表格/脚注等显式拒绝。",
        ["仅段落/内联图/矩形表格/单页眉等基础模型。"],
        ["真实 Word 复杂排版与渲染差异量化未验。"], ["MOD-F"]),
    "F08": _e(
        "not_implemented",
        [MF + "README.md", "adapters/doc_formats/README.md"],
        "长文处理、全字段刷新与 PDF 导出未实现；无 PDF 导出器/长文分页与性能/内存基准。",
        ["无 PDF/长文/批量刷新管线。"],
        ["真实长论文打开/刷新/导出 PDF 与无丢页未验。"], ["MOD-F"]),
})

# --------------------------------------------------------- MOD-G PowerPoint
ASSESSMENTS.update({
    "G01": _e(
        "passed_within_documented_scope",
        [MG + "03-g01-page-management.json", MG + "09-final-check.txt"] + list(T_SLIDES),
        "内部断言通过（G01_01–09）：插入/复制/拖动换序/删除与撤销重做保持稳定页/形状/段落/备注 ID 与缩略图/备注跟随，非法索引与最后一页删除显式错误。",
        ["无头演示模型；无真实 GUI 缩略图渲染/放映。"],
        ["真实 PowerPoint/WPS 界面、缩略图拖动与重开未验。"]),
    "G02": _e(
        "passed_within_documented_scope",
        [MG + "04-g02-object-editing.json", MG + "09-final-check.txt"] + list(T_SLIDES),
        "内部断言通过（G02_01–13）：多选/对齐/分布整数 EMU 精确、组合/取消组合稳定 groupId 与子形状、文本编辑保留段落 ID/样式/几何/层级、逐步撤销重做与 z-order。",
        ["仅文本框/基本形状/组合；无真实画布/渲染/输入法。"],
        ["真实 PowerPoint 对象编辑与撤销粒度人工对拍未验。"]),
    "G03": _e(
        "passed_within_documented_scope",
        [MG + "05-g03-charts-dynamic-frozen.json", MG + "09-final-check.txt"] + list(T_SLIDES),
        "内部断言通过（G03_01–09）：同一 Prism 图粘贴为动态/冻结对象，改源只标动态 stale，refresh 仅更新动态内容/PNG/版本并保持外框/顺序，冻结保持原版本/哈希，locate_chart 可追溯。",
        ["合成 PNG 图表与内部绑定模型；无 PowerPoint 图表对象/外部重开。"],
        ["真实 PowerPoint 图表/图片重开与渲染未验。"]),
    "G04": _e(
        "not_implemented",
        [MG + "README.md", "editors/slides/README.md", "adapters/slide_formats/README.md"],
        "母版/版式/主题切换与占位符编辑未实现；PPTX 适配器仅包含最小母版/版式部件用于结构往返。",
        ["无主题/版式切换编辑与局部覆盖样式模型。"],
        ["真实 PowerPoint 主题/版式/占位符交互未验。"], ["MOD-G"]),
    "G05": _e(
        "not_implemented",
        [MG + "README.md", "editors/slides/README.md"],
        "放映、演讲者视图与备注视图未实现。",
        ["无放映/双屏演讲者视图。"],
        ["真实 PowerPoint 放映/演讲者视图未验。"], ["MOD-G"]),
    "G06": _e(
        "not_implemented",
        [MG + "README.md", "editors/slides/README.md", "adapters/slide_formats/README.md"],
        "图片裁切与原生表格行列编辑未实现；适配器只能嵌入完整 PNG，不能编辑表格/裁切。",
        ["无裁切/表格结构编辑与恢复模型。"],
        ["真实 PowerPoint 图片裁切与表格编辑未验。"], ["MOD-G"]),
    "G07": _e(
        "not_implemented",
        [MG + "README.md", "editors/slides/README.md"],
        "动画进入顺序、触发方式与切页时长未实现。",
        ["无动画/切换时间轴模型。"],
        ["真实 PowerPoint 动画/切换时间轴未验。"], ["MOD-G"]),
    "G08": _e(
        "not_implemented",
        [MG + "README.md", "editors/slides/README.md", "adapters/slide_formats/README.md"],
        "媒体嵌入与离线迁移交换未实现；宏/音视频/嵌入部件在适配器显式拒绝或未验证。",
        ["无媒体嵌入/离线迁移缺失提示模型。"],
        ["真实 PowerPoint 媒体与离线交换未验。"], ["MOD-G"]),
})

# ------------------------------------------------------------- MOD-H FlowJo
ASSESSMENTS.update({
    "H01": _e(
        "passed_within_documented_scope",
        [MH + "03-h01-sample-import.json", MH + "09-final-check.txt"] + list(T_EVENTS),
        "内部断言通过（H01_01–02）：同名不同目录/内容 FCS 按 sampleId+locator+sha256 区分独立事件 ID，缺失样本/引用单列，原件只读散列不变，快照重开保持。",
        ["内部合成 flowjo.workspace.v1 清单与 FCS 列表模式子集；非原生 WSP/真实用户工作区。"],
        ["真实 FlowJo 桌面/原生 .wsp/完整 FCS 与 GUI 未验。"]),
    "H02": _e(
        "passed_within_documented_scope",
        [MH + "04-h02-gates.json", MH + "09-final-check.txt"] + list(T_EVENTS),
        "内部断言通过（H02_01–03）：散点/通道可复验，矩形与多边形闭边界命中成员逐事件 ID 可核对，非法/越界/空门/自交等 11 类错误显式拒绝且无部分修改。",
        ["仅合成事件表与离散门计算；无 FlowJo GUI/图形门绘制。"],
        ["真实 FlowJo 图窗绘制与门边界行为未验。"]),
    "H03": _e(
        "passed_within_documented_scope",
        [MH + "05-h03-q03-hierarchy.json", MH + "09-final-check.txt"] + list(T_EVENTS),
        "内部断言通过（H03_01–04、Q03）：父门 x≥1→4 事件、子门 x≥3 且父为父门→2 事件，占父 50%/占全集 40%；父修改 stale/refresh/undo/redo、子集始终 ⊆ 父集、其他分支不变、快照重开可继续。",
        ["父子门基于内部合成每事件通道值，非 FlowJo 完整门层级/补偿。"],
        ["真实 FlowJo 父门刷新/统计表与重开未验。"]),
    "H04": _e(
        "not_implemented",
        [MH + "README.md", "editors/events/README.md", "editors/events/profiles.py"],
        "线性/对数/双指数坐标变换未实现（profiles 显式 unsupported）；仅原始数值散点/门与显示原值。",
        ["无坐标变换/逆变换/零负值显示规则模型。"],
        ["真实 FlowJo 坐标变换与显示/原值反查未验。"], ["MOD-H"]),
    "H05": _e(
        "not_implemented",
        [MH + "README.md", "editors/events/README.md", "editors/events/profiles.py"],
        "模板分组与多样本批处理未实现；无字段不匹配暂停/错误映射防护。",
        ["无模板/批处理/样本分组管线。"],
        ["真实 FlowJo 模板批处理未验。"], ["MOD-H"]),
    "H06": _e(
        "not_implemented",
        [MH + "README.md", "editors/events/README.md", "adapters/flow_formats/README.md"],
        "补偿矩阵读取/应用未实现：flow_formats 解析器显式拒绝 $SPILLOVER/$COMP 补偿关键字（unsupported_capability），无补偿基准对照。",
        ["无补偿矩阵/通道顺序变换/版本记录。"],
        ["真实 FlowJo 补偿计算与合成基准未验。"], ["MOD-H"]),
    "H07": _e(
        "not_implemented",
        [MH + "README.md", "editors/events/README.md", "adapters/flow_formats/README.md"],
        "原生工作区移动目录/重连/重开未实现；仅有内部合成清单导入，不解析/写出 .wsp。",
        ["无工作区路径变更/重连/差异报告模型。"],
        ["真实 FlowJo 工作区移动重连与同名不误连未验。"], ["MOD-H"]),
    "H08": _e(
        "not_implemented",
        [MH + "README.md", "editors/events/README.md", "editors/events/profiles.py"],
        "多图窗布局与固定扩展结果重放未实现。",
        ["无图窗布局/扩展结果快照模型。"],
        ["真实 FlowJo 布局与插件扩展结果未验。"], ["MOD-H"]),
})

# ------------------------------------------------------------- MOD-I SPSS
ASSESSMENTS.update({
    "I01": _e(
        "passed_within_documented_scope",
        [MI + "03-i01-variable-dictionary.json", MI + "09-final-check.txt"] + list(T_STATS),
        "内部断言通过（I01_01–03、W01）：变量字典名/类型/measure/decimals/label/值标签/用户缺失规则、标签显示切换只改 display 不改原值，非法操作显式拒绝无部分修改，撤销重做/快照重开一致。",
        ["无头统计工作区模型；无 SPSS 数据编辑器 GUI/输出查看器。"],
        ["真实 IBM SPSS 数据编辑器/标签显示与重开未验。"]),
    "I02": _e(
        "passed_within_documented_scope",
        [MI + "04-i02-data-preparation.json", MI + "09-final-check.txt"] + list(T_STATS),
        "内部断言通过（I02_01–04）：条件筛选仅隐藏行不删行、清除恢复原行；重编码到新变量保留 source/provenance/映射摘要，原始变量与行不变，非法规则显式拒绝无部分修改/不烧 ID，撤销重做/快照重开可继续。",
        ["筛选/重编码为无头内存行与规则子集；无 SPSS 语法/数据文件。"],
        ["真实 SPSS 筛选/重编码界面与数据文件往返未验。"]),
    "I03": _e(
        "passed_within_documented_scope",
        [MI + "05-i03-q04-output.json", MI + "09-final-check.txt"] + list(T_STATS),
        "内部断言通过（I03_01–04、Q04_01–04、W01–W03）：频数与描述输出、有效/缺失（含用户 99/系统缺失）计数、均值/和/中位/方差/标准差手算基准、输出树与 locate_output 反查变量/参数/引擎/runId、标签显示不变原值。",
        ["仅基础频数与描述统计；无 SPSS 输出查看器/其他统计过程。"],
        ["真实 SPSS 统计输出与查看器未验。"]),
    "I04": _e(
        "not_implemented",
        [MI + "README.md", "editors/statistics/README.md", "editors/statistics/profiles.py"],
        "交叉表与列联检验未实现（profiles 显式 unsupported I04）。",
        ["无列联表/卡方/期望数/检验模型。"],
        ["真实 SPSS 交叉表与检验未验。"], ["MOD-I"]),
    "I05": _e(
        "not_implemented",
        [MI + "README.md", "editors/statistics/README.md", "workers/statistics/README.md"],
        "线性与逻辑回归未实现（I05 unsupported）。",
        ["无回归估计/标准误/区间/诊断。"],
        ["真实 SPSS 回归模型与基准未验。"], ["MOD-I"]),
    "I06": _e(
        "not_implemented",
        [MI + "README.md", "editors/statistics/README.md"],
        "SPSS 语法生成与重放未实现（I06 unsupported）。",
        ["无语法生成/解析/重放与版本校验。"],
        ["真实 SPSS 语法重放未验。"], ["MOD-I"]),
    "I07": _e(
        "not_implemented",
        [MI + "README.md", "editors/statistics/README.md", "editors/statistics/profiles.py"],
        "权重、分组与重复测量等复杂设计未实现（I07 unsupported）。",
        ["无加权/重复测量/设计效应模型。"],
        ["真实 SPSS 复杂设计与分母/诊断未验。"], ["MOD-I"]),
    "I08": _e(
        "not_implemented",
        [MI + "README.md", "editors/statistics/README.md"],
        "SAV/ZSAV/输出格式交换未实现（I08 unsupported）；无原生文件/输出查看器读写。",
        ["无 SAV/ZSAV/SPV/输出文件格式往返。"],
        ["真实 SPSS 文件与编码/中文标签/缺失值往返未验。"], ["MOD-I"]),
})

# ------------------------------------------------------- MOD-J EndNote/Zotero
for prof, suffix in (("EndNote", "EndNote"), ("Zotero", "Zotero")):
    cap = {  # noqa: F841 - documentation clarity for profile-specific defaults
        "EndNote": "endnote 配置默认 numeric 样式",
        "Zotero": "zotero 配置默认 author-year 样式",
    }[suffix]
    ASSESSMENTS["J01-" + suffix] = _e(
        "passed_within_documented_scope",
        [MJ + "03-j01-batch-import.json", MJ + "09-final-check.txt"] + list(T_REFS),
        "两配置独立运行 J01_01–04 均通过：RIS 多记录/机构与中文作者/重复与非法报告；BibTeX 宏/花括号/转义/重音/中英文作者/来源批次追溯；重导去重。",
        ["仅 RIS/BibTeX 导入解析；无原生 EndNote/Zotero 库或真实附件迁移。", cap],
        ["真实 EndNote/Zotero 导入导出与原生库未验。"])
    ASSESSMENTS["J02-" + suffix] = _e(
        "partial",
        [MJ + "04-j02-citations-styles.json", "editors/references/README.md",
         "editors/references/profiles.py", "demo/s2/README.md", "demo/s3/README.md"],
        "两配置独立运行 J02_01–08：正文引文展示段落、书目、重排编号、双向定位与样式切换断言通过；但正文引文锚点依赖 CitationPort 有限降级（MOD-F 无原生引文域/锚点/段落内文本范围替换，仅通过 insert_paragraph/delete_block 插入可撤销引文展示段落并托管映射，references.citation_port_document_gap=limited_degradation），故 J02 不计通过。",
        ["文档引文锚点为 MOD-J 端口托管的展示段落，非 MOD-F 原生字段；文档撤销不回滚端口映射；无 Word 插件域/真实引文域。"],
        ["真实 EndNote/Zotero Word 插件引文域与原生文档重开未验。"], ["MOD-J", "MOD-F"],
        ["为 MOD-F 增加原生引文域/锚点或显式替换接口并迁移 CitationPort，验证文档撤销/重开/Word 插件域兼容。"])
    ASSESSMENTS["J03-" + suffix] = _e(
        "passed_within_documented_scope",
        [MJ + "05-j03-duplicate-merge.json", MJ + "09-final-check.txt"] + list(T_REFS),
        "两配置独立运行 J03_01–05：重复检测/合并补齐字段/附件与分类合并/别名重定向/旧引文重定向/undo 精确恢复/redo 重应用，附件元数据与合成附件散列不变。",
        ["合并/别名/重定向为内部共享会话模型；无真实 EndNote/Zotero 原生库。", cap],
        ["真实 EndNote/Zotero 原生重复合并与附件文件行为未验。"])
    ASSESSMENTS["J04-" + suffix] = _e(
        "passed_within_documented_scope",
        [MJ + "04-j02-citations-styles.json", MJ + "README.md",
         "editors/references/profiles.py"],
        "两配置独立 J02_05–08 覆盖 numeric↔author-year 切换、同年 Smith 2020 a/b 消歧、书目排序、p./pp. 页码规则、切换只替换引文展示段落且文献库/正文/批注/页眉/块数不变、快照重开可再切换并恢复。",
        ["引文显示通过 CitationPort 展示段落实现（非 Word 原生域）；仅两套参考样式。", cap],
        ["真实 EndNote/Zotero 输出样式/Word 插件域与原生重开未验。"])
    ASSESSMENTS["J05-" + suffix] = _e(
        "not_implemented",
        [MJ + "README.md", "editors/references/README.md", "editors/references/profiles.py"],
        "PDF 附件批注与笔记未实现（references.pdf_annotations unsupported）；不能回跳 PDF 页面或插入笔记。",
        ["附件仅元数据/sandbox-ref 引用，无 PDF 解析/批注。"],
        ["真实 EndNote/Zotero PDF 附件批注与回跳未验。"], ["MOD-J"])
    ASSESSMENTS["J06-" + suffix] = _e(
        "partial",
        [MJ + "04-j02-citations-styles.json", "editors/references/session.py",
         "editors/references/README.md"],
        "collections/tags 与删除分类不删条目、search_entries 即席查询可用（J02_01/03 部分覆盖）；但“可保存筛选”（持久化 saved search/多维筛选定义）未实现，故 J06 不计通过。",
        ["无持久化 saved search/筛选定义模型；仅集合/标签/即席搜索。", cap],
        ["真实 EndNote/Zotero 分组/保存搜索界面与库未验。"], ["MOD-J"],
        ["实现可保存搜索定义、重开保留、删除分类不删条目断言；真实桌面库复核。"])
    ASSESSMENTS["J07-" + suffix] = _e(
        "not_implemented",
        [MJ + "README.md", "editors/references/profiles.py", "editors/references/README.md"],
        "原生库迁移/Word 引文域导入导出未实现（references.native_library_migration unsupported）；.enl/.enlp/.sqlite 或 zotero.sqlite 未解析/写出。",
        ["无原生库/Word 域读写与不可迁移字段差异报告。"],
        ["真实 EndNote/Zotero 原生库与 Word 域往返未验。"], ["MOD-J"])
    ASSESSMENTS["J08-" + suffix] = _e(
        "not_implemented",
        [MJ + "README.md", "editors/references/profiles.py", "editors/references/README.md"],
        "跨设备离线副本冲突比较/恢复与同步未实现；无多副本元数据差异比较、冲突合并，云同步/登录未实现/未验。",
        ["无离线副本/同步冲突模型；不联网。"],
        ["真实 EndNote/Zotero 跨设备同步冲突与离线恢复未验。"], ["MOD-J"])

# --------------------------------------------------------- MOD-K Illustrator
ASSESSMENTS.update({
    "K01": _e(
        "passed_within_documented_scope",
        [MK + "03-k01-selection-transform.json", MK + "09-final-check.txt"] + list(T_VEC),
        "内部断言通过（K01_01–03）：闭区间框选精确命中、移动/锁比缩放/自由/精确尺寸、比例冲突与非法值显式错误无部分修改、多步撤销重做与快照重开继续。",
        ["仅矩形/椭圆轴对齐形状与无头模型；无真实画布/渲染交互。"],
        ["真实 Adobe Illustrator 界面/选区/变换录屏未验。"]),
    "K02": _e(
        "passed_within_documented_scope",
        [MK + "04-k02-artboards-layers-locking.json", MK + "09-final-check.txt"] + list(T_VEC),
        "内部断言通过（K02_01–03）：多画板/图层/对象顺序与层级、跨画板移动保留局部坐标、锁定对象/图层跳过且不变、6 种对齐/均匀分布精确、布局操作 recalc 0 通知、5 步撤销重做、非法错误无部分修改。",
        ["仅矩形/椭圆与基础图层/画板模型；无画布渲染/文字排版。"],
        ["真实 Illustrator 画板/图层/锁定/对齐交互未验。"]),
    "K03": _e(
        "passed_within_documented_scope",
        [MK + "05-k03-data-layout-frames.json", MK + "09-final-check.txt"] + list(T_VEC),
        "内部断言通过（R01/R01b/R02、K03_01–03）：两张独立链接图框更新 A 仅 A 内容/绑定/摘要变化，B 对象整段与 SVG 组不变，外框/面板字母/层级/画板不变，来源不匹配/缺失/冻结/锁定错误保留旧值，第二文档独立，快照重开继续。",
        ["图框内容仅 bars/points 合成数据，SVG 渲染仅 rect/ellipse/bars/points 子集；无真实 Illustrator。"],
        ["真实 Illustrator 数据图框/链接/渲染未验。"]),
    "K04": _e(
        "not_implemented",
        [MK + "README.md", "editors/vector/README.md", "editors/vector/profiles.py",
         "adapters/vector_render/README.md"],
        "路径编辑（移动锚点/控制柄、贝塞尔、闭合、填充规则、布尔运算）未实现（K04 unsupported）。",
        ["仅 rect/ellipse 形状；无路径/锚点/布尔。"],
        ["真实 Illustrator 路径/锚点/布尔运算未验。"], ["MOD-K"]),
    "K05": _e(
        "not_implemented",
        [MK + "README.md", "editors/vector/README.md", "adapters/vector_render/README.md"],
        "排字与字体（中英混排、上下标、缺字提示、字体替换）未实现（K05 unsupported）；无文字/字体模型。",
        ["无文字排版/字体加载/替换/上下标。"],
        ["真实 Illustrator 文字/字体替换/缺字未验。"], ["MOD-K"]),
    "K06": _e(
        "partial",
        [MK + "05-k03-data-layout-frames.json", "adapters/vector_render/README.md",
         "tests/vector/README.md", "editors/vector/README.md"],
        "确定性 SVG 子集导出已由 R01/R01b/R02 断言（rect/ellipse/bars/points、顺序/面板字母/转义、同快照同字节）；但 PDF/PNG/位图/完整科学 SVG 与指定宽度多格式导出均显式 unsupported_capability（K06 声明 unsupported），故 K06 不计通过。",
        ["仅确定性 SVG 子集；无 PDF/位图/外部字体/栅格化/宽度导出选项。"],
        ["真实 Illustrator/PDF/位图导出与放大矢量清晰度未验。"], ["MOD-K", "adapters/vector_render"],
        ["实现按指定宽度导出 SVG/PDF/位图并输出分辨率/矢量保留断言；真实 Illustrator 重开复核。"]),
    "K07": _e(
        "not_implemented",
        [MK + "README.md", "editors/vector/README.md", "adapters/vector_render/README.md"],
        "色彩管理、透明度、蒙版与裁切未实现（K07 unsupported）；仅简单 fill/stroke/strokeWidth 颜色。",
        ["无色彩配置/CMYK/透明度/蒙版/裁切边界模型。"],
        ["真实 Illustrator 色彩/蒙版/裁切导出差异未验。"], ["MOD-K"]),
    "K08": _e(
        "not_implemented",
        [MK + "README.md", "editors/vector/README.md", "adapters/vector_render/README.md"],
        "原生 Adobe Illustrator .ai/.ait/.pdf 工程往返/可编辑图层未实现；真实 Illustrator 桌面未验。",
        ["无原生 AI/PDF 解析或写回。"],
        ["真实 Illustrator 原生 .ai 样本逐层往返未验。"], ["MOD-K"]),
})

assert len(ASSESSMENTS) == 104, "assessments must cover all 104 catalog IDs"
