"""Capability declarations and external-unverified report for MOD-I (stdlib only)."""
from __future__ import annotations

import copy

PROFILE_ID = "spss-style"
DICTIONARY_SCHEMA = "statistics.dictionary.v1"
SESSION_SCHEMA = "statistics.session.v1"
OUTPUT_TREE_SCHEMA = "statistics.output-tree.v1"
DATA_TYPES = ("numeric", "string")
MEASURES = ("nominal", "ordinal", "scale")
MISSING_RULE_KINDS = ("discrete", "range")
FILTER_OPERATORS = (
    "eq", "ne", "lt", "le", "gt", "ge", "in", "not_in",
    "is_system_missing", "is_user_missing", "is_valid", "is_missing",
)
RECODE_ELSE_KEYWORDS = ("error", "copy", "system_missing")

PROFILE = {
    "profileId": PROFILE_ID,
    "label": "SPSS 风格统计工作区（内部参考配置）",
    "referenceKind": "internal-reference-profile",
    "desktopSoftware": "IBM SPSS Statistics desktop not installed/downloaded/launched; not a real SPSS acceptance",
    "dictionarySchema": DICTIONARY_SCHEMA,
    "sessionSchema": SESSION_SCHEMA,
    "idSchemes": {
        "dictionaryId": "dict-0001 (stable per session)",
        "variableId": "var-0001... stable per variable; never reused after undo/redo",
        "rowId": "row-0001... stable per underlying row; filtering hides but never deletes",
        "outputId": "out-0001... stable per output node",
        "filterId": "filter-0001... stable per applied filter",
    },
    "missingSemantics": {
        "systemMissing": "raw value null (JSON null); always counted as missing",
        "userMissingRules": ["discrete values (numeric or string)", "numeric range (open or closed bounds)"],
        "missingN": "userMissingN + systemMissingN",
        "meanDenominator": "validN only (system and user missing excluded)",
        "percentages": "stored as 0..1 ratios; 0.5 = 50%",
    },
    "valueLabelSemantics": "labelDisplay is a view preference; switching it changes display text only, never raw row values or variable metadata",
    "publicCapabilities": ["I01 variable dictionary/value labels/user missing", "I02 view filter and recode to new variable", "I03 frequency and descriptive output via injected engine"],
}


def profile_info(profile_id=PROFILE_ID):
    if profile_id != PROFILE_ID:
        return None
    return copy.deepcopy(PROFILE)


CAPABILITIES = [
    {
        "id": "I01_variable_dictionary",
        "title": "变量字典：名称/类型/测量尺度/小数位/宽度、值标签、用户缺失规则",
        "status": "supported",
        "publicApi": "StatisticsSession.add_variable/get_variable/list_variables/variable_view/update_variable/set_value_labels/set_user_missing/set_value_label_display",
        "note": "Stable variableId/dictionaryId; metadata and raw values stored separately; switching value-label display changes only display text; invalid metadata/labels/missing rules return PACT ErrorResponse with no partial mutation.",
    },
    {
        "id": "I02_data_preparation_filter_recode",
        "title": "数据准备：视图条件筛选（隐藏不删行）与重编码到新变量（来源/映射可追溯）",
        "status": "supported",
        "publicApi": "StatisticsSession.apply_filter/clear_filter/recode_to_new_variable/recode_history",
        "note": "Filter hides row IDs and clear restores all original rows; recode creates a new variable with sourceVariableId/mapping/elseRule/parametersDigest while preserving original variable and values; filter/recode participate in undo/redo and snapshot reopen.",
    },
    {
        "id": "I03_frequency_descriptive_output",
        "title": "频数表与描述统计输出（输出树节点可反查变量与参数）",
        "status": "supported",
        "publicApi": "StatisticsSession.run_frequency/run_descriptive/get_output/output_tree/list_outputs/locate_output with injected workers.statistics engine",
        "note": "Deterministic engine call via injected port; output nodes carry outputId/variableId/parameters/validN/missingN/mean/counts/engine/runId/inputDigest; Q04 fixed fixture and label display reproducible.",
    },
    {
        "id": "stats_basic_subset_and_missing_rules",
        "title": "统计计算包有限降级：仅基础描述统计与离散/范围用户缺失",
        "status": "limited_degradation",
        "publicApi": "workers.statistics.StatisticsEngine.frequency/descriptive/run",
        "note": "Only frequency counts plus mean/sum/min/max/median/sample variance/sample stdDev (numeric only); user missing rules limited to discrete values and numeric ranges; no weights, percentiles, confidence intervals, standard error, skewness/kurtosis, split-file layers or streaming; no SAV/ZSAV/SPV writer or syntax replay.",
    },
    {
        "id": "I04_crosstabs",
        "title": "交叉表与卡方/Fisher 检验",
        "status": "unsupported",
        "publicApi": None,
        "note": "No crosstab, row/column totals, expected counts, chi-square/Fisher tests or layer tables are implemented; no silent approximation is claimed.",
    },
    {
        "id": "I05_regression_models",
        "title": "线性与逻辑回归模型",
        "status": "unsupported",
        "publicApi": None,
        "note": "No linear/logistic regression, coefficients, standard errors, intervals or warnings are implemented.",
    },
    {
        "id": "I06_syntax_replay",
        "title": "SPSS 语法生成与重放",
        "status": "unsupported",
        "publicApi": None,
        "note": "No SPSS syntax generation, parser, replay session or unsupported-syntax diagnostics are implemented.",
    },
    {
        "id": "I07_complex_designs",
        "title": "权重、分组、重复测量等复杂设计",
        "status": "unsupported",
        "publicApi": None,
        "note": "No case weights, split-file grouping, repeated-measures design or denominator diagnostics are implemented.",
    },
    {
        "id": "I08_sav_zsav_output_exchange",
        "title": "SAV/ZSAV/SPV 原生文件与输出格式交换",
        "status": "unsupported",
        "publicApi": None,
        "note": "No SAV/ZSAV dataset reader/writer, SPV output viewer file or Office/PDF output export is implemented; only JSON snapshots held by caller.",
    },
    {
        "id": "spss_desktop_native_files_output_viewer_external",
        "title": "真实 IBM SPSS Statistics 桌面软件、原生文件与输出查看器",
        "status": "unverified_external",
        "publicApi": None,
        "note": "IBM SPSS Statistics desktop software and native .sav/.zsav/.spv files were not installed/downloaded/launched/accessed by this card; external verification requires owner-approved isolated environment and separate evidence.",
    },
]


def capability_diff():
    counts = {"supported": 0, "limited_degradation": 0, "unsupported": 0,
              "unverified_external": 0}
    for item in CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": profile_info(),
        "capabilities": copy.deepcopy(CAPABILITIES),
        "summary": counts,
        "total": len(CAPABILITIES),
        "unsupportedCodes": {
            "I04_crosstabs": "unsupported_capability",
            "I05_regression_models": "unsupported_capability",
            "I06_syntax_replay": "unsupported_capability",
            "I07_complex_designs": "unsupported_capability",
            "I08_sav_zsav_output_exchange": "unsupported_capability",
            "spss_desktop_native_files_output_viewer_external": "unverified_external",
        },
    }


def unverified_external_report():
    return {
        "verified": False,
        "profileId": PROFILE_ID,
        "policy": "headless boundary: no IBM SPSS Statistics/SPSS desktop or GUI launch; no download/install; no user SPSS data/syntax/output/config read or write; native .sav/.zsav/.spv parsing/writing not implemented",
        "softwareStatement": "IBM SPSS Statistics desktop software not installed/downloaded/launched by this card; native files and user data not accessed",
        "nativeFormats": [".sav", ".zsav", ".spv"],
        "features": {
            "desktopReopen": False,
            "nativeSavRoundTrip": False,
            "nativeZsavRoundTrip": False,
            "spvOutputViewer": False,
            "crosstabsTests": False,
            "regressionModels": False,
            "syntaxReplay": False,
            "complexDesigns": False,
            "outputExport": False,
        },
        "requiredForVerification": "Owner-approved isolated machine with genuine IBM SPSS Statistics desktop and synthetic native .sav/.zsav/.spv fixtures; never download/install/launch from this card or read user workspaces.",
        "noLaunchStatement": "This card did not launch, install, download or connect to IBM SPSS Statistics, any GUI toolkit or any user dataset/output file.",
    }
