# editors/statistics/ — MOD-I SPSS 风格统计工作区（无头，纯标准库）

仅使用 Python 3.9 标准库（`copy/hashlib/json/math`）与同目录模块；不导入 `adapters/`、`workers/`、`core/`、`shell/`、`hosts/` 或其他 `editors/`，不读写文件系统、不访问网络、不启动 GUI/SPSS、无第三方依赖（无 numpy/pandas/scipy）。统计计算通过注入端口 `stats_engine`（如 `workers.statistics.StatisticsEngine`）完成，编辑器层不导入计算包。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 信封（`ok`/`error_response`/canonical JSON/SHA-256）。 |
| `profiles.py` | `spss-style` 内部参考配置、能力差异矩阵（`supported=3` I01/I02/I03、`limited_degradation=1` 基础统计与缺失子集、`unsupported=5` I04–I08、`unverified_external=1` 真实 SPSS 桌面/原生 SAV/ZSAV/SPV）、外部未验报告（`verified=false`）。 |
| `session.py` | `StatisticsSession`：变量字典/值标签/用户缺失、共享底层行的数据视图与变量视图、视图筛选、重编码到新变量、注入引擎的频数/描述统计输出树、撤销重做、快照重开。 |
| `__init__.py` | 公开导出。 |

## 公开 API 与语义

- 构造：`StatisticsSession(session_id="stats-session", stats_engine=None, dictionary_id="dict-0001", dataset_id="dataset-0001")`；`stats_engine` 可为 `workers.statistics.StatisticsEngine()`。稳定 ID：字典 `dict-0001`、变量 `var-0001…`、底层行 `row-0001…`、输出 `out-0001…`、筛选 `filter-0001…`、重编码历史 `recode-0001…`。失败操作不消耗编号、不留下部分修改。
- **I01 变量字典**：`add_variable(name, values, data_type="numeric", measure="scale", decimals=2, width=8, label="", value_labels=None, user_missing=None)`；`get_variable/list_variables/variable_view/data_view/set_view_mode`；`update_variable(variable_id, patch)`（仅允许 `measure/decimals/width/label/valueLabels/userMissing`，拒绝改名/改类型/未知属性）；`set_value_labels/set_user_missing/set_measure/set_decimals`；`set_value_label_display(enabled)`。
  - 变量名（大小写不敏感唯一）、`dataType`（`numeric|string`）、`measure`（`nominal|ordinal|scale`）、`decimals` 0..12、`width` 1..64、`label`。
  - 值标签为 `[{value,label}]`；值必须匹配变量类型、标签非空字符串、值唯一。用户缺失规则：`{"kind":"discrete","values":[...]}`（数值/字符串）或 `{"kind":"range","min":...,"max":...,"inclusive":true}`（仅数值，至少一边有界，`min <= max`）。`null` 为系统缺失，始终计缺失。
  - `labelDisplay` 仅是视图偏好：切换只改 `display` 文本（有标签显示标签，否则原始编码），`values`/原始数据摘要 `rawValuesDigest`/变量元数据均不变。数据视图和变量视图读取同一 `rows`/`variables`，不复制或改写底层数据。
- **I02 数据准备**：
  - `apply_filter(condition, name="filter")`：条件为叶子 `{variableId|variableName, operator, value?}`，`operator ∈ eq/ne/lt/le/gt/ge/in/not_in/is_system_missing/is_user_missing/is_valid/is_missing`，或组合 `{op:"and"|"or", conditions:[...]}`。字符串只支持 `eq/ne/in/not_in/is_*`；数值比较带 1e-12 容差；缺失值参与比较运算（非 `is_*`）一律为假。筛选只记录 `hiddenRowIds`，不删除行；`clear_filter()` 恢复全部原行；`get_filter/visible_row_ids` 可查。
  - `recode_to_new_variable(source_variable_id, new_name, mapping, else_rule="error", data_type=None, measure=None, decimals=None, width=None, label="", value_labels=None, user_missing=None)`：`mapping` 支持 `{"from":v,"to":t}`、`{"kind":"discrete","values":[...],"to":t}`、`{"kind":"range","min":a,"max":b,"minInclusive":true,"maxInclusive":true,"to":t}`；`to=null` 表示系统缺失；`else_rule` 为 `"error"`（未匹配显式错误 `unmapped_recode_value`）、`"copy"`、`"system_missing"` 或匹配目标类型的字面量。重叠规则、重复来源、坏类型、非法 else、未匹配均显式 PACT `ErrorResponse` 且不改变状态/不烧变量 ID。新变量带 `provenance`（来源变量 ID/名称、来源原始值摘要、规范化映射、else、`parametersDigest`、影响行/匹配/else/系统缺失计数），`recode_history()` 保留记录；原变量和其原始值不变，重编码覆盖全部底层行（含被筛选隐藏的行）。
- **I03 统计输出**：`run_frequency(variable_id)`、`run_descriptive(variable_id)` 通过注入引擎对当前可见行计算（筛选条件与 `inputRowIds` 记入参数）；无引擎返回 `unsupported_capability/stats_engine_not_injected`。输出对象：`get_output(output_id)`、`list_outputs()`、`output_tree()`（`statistics.output-tree.v1`，根 `output-root` 子节点 `OutputTable`）、`locate_output(output_id)`（反查变量当前记录/变量快照、参数、引擎、`runId`、`inputDigest`、输入行 ID）、`outputs_for_variable(variable_id)`。频数输出含有效/缺失/系统/用户缺失 N、有效类别与缺失类别（`value/label/display/count/percentOfValid/percentOfTotal`）、`rawValuesDigest`；描述统计输出含有效/缺失 N、`mean/sum/min/max/median/variance/stdDev`（样本方差分母 N-1，N=0 时均值等为 `null`）。百分比存储为 0..1 比值（0.5=50%，0.4=40%）。
- **撤销/重做**：`undo()`/`redo()` 覆盖变量新增、元数据/标签/缺失规则更新、筛选应用/清除、重编码；空栈返回 `invalid_command/empty_undo_stack|empty_redo_stack`。`set_value_label_display` 与 `set_view_mode` 是视图偏好，不入撤销栈；输出追加记录不随撤销删除。
- **快照**：`to_snapshot()`/`snapshot_json()`/`StatisticsSession.from_snapshot(snapshot, stats_engine=..., session_id=...)`（schema `statistics.session.v1`）保存变量/原始行/筛选/重编码历史/输出/计数/版本/撤销重做栈/标签显示；重开后可继续查询、统计、撤销重做。
- **错误**：所有失败返回 PACT 1.0.0 `ErrorResponse`（`validation_failed/not_found/type_mismatch/unsupported_capability/invalid_command/invalid_request/internal_error` 等冻结错误码，附 `details.reason`）。

## 边界/未实现

- 无 GUI/窗口/输入法/剪贴板/输出查看器；无 SAV/ZSAV/SPV 原生文件读写、语法生成/重放、交叉表检验（I04）、回归（I05）、复杂设计（I07）；不下载/安装/启动 IBM SPSS Statistics 或任何 GUI，不读取/写入用户数据/语法/输出/配置；不新建存储层（快照 JSON 由调用方/既有 STORE 保存）；不包含加权统计、分位数、置信区间、标准误、偏度/峰度或流式大文件。
