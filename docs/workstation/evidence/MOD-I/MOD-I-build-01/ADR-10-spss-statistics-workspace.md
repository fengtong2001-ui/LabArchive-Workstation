# ADR-10 SPSS 风格统计工作区与确定性统计计算包（MOD-I）

- 决策编号：ADR-10
- 日期：2026-12-17
- 关联任务：MOD-I「SPSS 统计工作区」（工单 MOD-I-build-01；M4，role 统计，depends DEMO-02；scope「editors/statistics、统计计算包」；accept「I01–I03、Q04 通过，缺失和值标签语义可复验」；resume「先定义变量字典和标签显示策略」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；非真实 IBM SPSS Statistics 实机验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节相关场景、06–12 节、23 节 I（IBM SPSS Statistics）、26–30 节（Q04：变量列 1、3、空值、99，指定 99 为用户缺失 → 有效 2、缺失 2、均值 2；解除规则后仍保留 99）；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；既有模块接口风格（`editors/grid`、`editors/plots`、`workers/stats`、`workers/plots` 端口注入、`adapters/*`、`demo/s2` 测试编排、`core/project`）。
- 证据根：`docs/workstation/evidence/MOD-I/MOD-I-build-01/`。

## 1. 背景与约束

1. MOD-I 需交付第一版内部可用 SPSS 风格统计工作区：I01 变量字典（名称/类型/测量尺度/小数位/宽度/精度、值标签、用户缺失规则；切换标签显示只影响显示文本，不改原始编码/底层值）；I02 数据准备（按条件筛选/隐藏行不删底层行、解除筛选恢复全部原行；条件重编码到**新变量**，原变量保留且新旧变量来源/映射/参数可追溯，含非法重编码显式错误/缺失映射）；I03 统计输出（频数表与描述统计输出，输出树节点含变量 ID、参数、有效 N、缺失 N、均值等，可反查变量与参数）；Q04 固定夹具 `[1, 3, 空值, 99]` 指定 99 为用户缺失 → 有效 2、缺失 2、均值 2；解除 99 缺失规则后底层仍保留 99，有效 3、缺失 1、均值 103/3≈34.3333；频数与标签显示可复验。
2. 边界：纯 Python 3.9 标准库；无 numpy/pandas/scipy/第三方依赖、无下载/安装、无网络、无 GUI/Tk/Qt；`editors/statistics/` 仅标准库 + `contracts` + 同目录（不互引其他编辑器/`adapters`/`workers`/`core`/`shell`/`hosts`，不读写文件系统）；`workers/statistics/` 仅标准库 + 同目录（不导入 editors/adapters/其它层，不读写文件系统/不写盘/无 GUI）；统计计算由编辑器经注入端口 `stats_engine` 调用，编辑器层不导入计算包。
3. 不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、既有测试、旧证据、正式应用源码、夹具；不新建存储层（快照 JSON 由调用方/既有 STORE 保存）；未提交/推送；不使用 CodeBuddy。
4. 真实 IBM SPSS Statistics 桌面软件、原生 `.sav`/`.zsav`/`.spv`、交叉表检验（I04）、回归（I05）、语法重放（I06）、复杂设计（I07）、SAV/ZSAV/输出格式交换（I08）不下载/不安装/不启动/不读取用户数据/语法/输出/配置，显式 `unsupported_capability`/`unsupported`/`limited_degradation`/`unverified_external` 登记，不伪称通过。

## 2. 决定

### 2.1 `workers/statistics/`（确定性统计计算包，纯标准库）

- 文件：`envelope.py`（PACT-01 1.0.0 信封）、`engine.py`（`StatisticsEngine`、`compute_frequency`、`compute_descriptive`、`normalize_missing_rules`、`normalize_value_labels`、`is_user_missing`、`classify_values`）、`__init__.py`、`README.md`。只导入 `copy/hashlib/json/math` 与同目录，不触碰文件系统/网络/GUI/第三方。
- **无状态确定性**：引擎不保存运行计数器；`runId = "stats-run-" + sha256(canonical request)[:12]`，`inputDigest = "sha256:" + sha256(canonical 规范化输入)`；`parameters` 保留 `method/missingRules/labelDisplay/valueLabels` 及调用方附加参数（如筛选 `filterId/inputRowIds`）；结果统一含 `engine={"name":"workers.statistics","version":"1.0.0"}`、`schema`、`contractVersion`、`variable`、`rawValuesDigest`。相同请求返回相同结果/摘要/ID。
- **缺失语义（写入 README 并由测试逐项核对）**：`null`（JSON null）为系统缺失，始终计缺失；用户缺失规则支持 `{"kind":"discrete","values":[...]}`（数值或字符串，非空、类型匹配、去重）与 `{"kind":"range","min":...,"max":...,"inclusive":true}`（仅数值，`min`/`max` 至少一项，`min <= max`）。`missingN = userMissingN + systemMissingN`；均值/和/中位/极值/方差仅用有效值，分母 `validN`。
- **频数** `statistics.frequency.v1`：`totalN/validN/missingN/userMissingN/systemMissingN`、`validCategories`（`value/label/display/count/percentOfValid/percentOfTotal`，按原始值升序）、`missingCategories`（用户缺失类别，`missingKind="user"`）、`systemMissingCount/systemMissingPercentOfTotal`；百分比为 0..1 比值（0.5=50%，0.4=40%）。标签显示：`labelDisplay=false` 时 `display` 为原始编码（整数如 `"1"`，系统缺失 `"."`）；`true` 且存在值标签时为标签文本；`value`/`label` 字段始终保留原始编码。
- **描述统计** `statistics.descriptive.v1`（仅数值变量）：`totalN/validN/missingN/userMissingN/systemMissingN`、`mean/sum/min/max/median/variance/varianceKind="sample_n_minus_1"/stdDev`；有效 N=0 时 `mean/min/max/median/variance/stdDev=null`、`sum=0.0`；N=1 时 `variance/stdDev=null`；`math.fsum` 和确定性排序避免顺序漂移。
- **错误**：全部 PACT `ErrorResponse`（`invalid_request`、`unsupported_version`、`unsupported_operation`、`validation_failed`、`type_mismatch`、`internal_error`），`details.reason` 明确（`invalid_contract_version`、`unsupported_method`、`non_numeric_variable`、`invalid_missing_rule`、`invalid_missing_range`、`duplicate_missing_value`、`value_type_mismatch`、`value_label_type_mismatch`、`invalid_value_labels` 等）。

### 2.2 `editors/statistics/`（SPSS 风格统计工作区，无头）

- 文件：`envelope.py`、`profiles.py`（`spss-style` 配置/能力差异/外部未验）、`session.py`（`StatisticsSession`）、`__init__.py`、`README.md`。只导入 `copy/hashlib/json/math` 与同目录，不读写文件系统/不导入其他层/无 GUI。JSON 快照 schema `statistics.session.v1`，变量字典 schema `statistics.dictionary.v1`，输出树 schema `statistics.output-tree.v1`。
- **稳定 ID**：字典 `dict-0001`、数据集 `dataset-0001`、变量 `var-0001…`、底层行 `row-0001…`、输出 `out-0001…`、筛选 `filter-0001…`、重编码历史 `recode-0001…`；非法操作不消耗编号、不留下部分修改（验证完成后在 `_commit` 中一次性提交；失败恢复提交前模型快照）。
- **I01 变量字典**：
  - `add_variable(name, values, data_type="numeric", measure="scale", decimals=2, width=8, label="", value_labels=None, user_missing=None)`：名称非空且大小写不敏感唯一；`dataType ∈ numeric|string`；`measure ∈ nominal|ordinal|scale`；`decimals 0..12`；`width 1..64`；`label` 字符串；`valueLabels=[{value,label}]` 类型匹配/标签非空/值唯一；`userMissing` 离散/范围规则类型匹配且合法；所有变量行数一致（首批变量创建 `row-0001..` 稳定底层行）；数值必须有限且非 bool，空值为系统缺失。变量记录含 `provenance.kind="source"`。失败返回 PACT ErrorResponse 且快照逐字段不变。
  - `get_variable/list_variables/variable_view/data_view/set_view_mode/current_view`：数据视图与变量视图均读取同一 `rows`/`variables`，不复制或改写底层数据；`raw_values_digest()` 仅由变量 ID 顺序与底层原始值决定。`update_variable(variable_id, patch)` 仅允许 `measure/decimals/width/label/valueLabels/userMissing`，拒绝改名/改类型/未知属性（`invalid_variable_property`）；`set_value_labels/set_user_missing/set_measure/set_decimals` 复用校验；`update_variable` 若筛选激活会按当前缺失规则重算隐藏行，保持视图条件语义一致。
  - `set_value_label_display(enabled)` 仅是视图偏好（不入撤销栈、不改版本、不改原始值/元数据）：切换后 `data_view().display` 与后续输出 `display` 使用标签或原始编码，`values`/`rawValuesDigest`/变量视图不变。`set_view_mode("data"|"variable")` 仅切换当前视图读取，不复制/改写底层数据。
- **I02 数据准备**：
  - `apply_filter(condition, name="filter")`：叶子 `{variableId|variableName, operator, value?}`，`operator ∈ eq/ne/lt/le/gt/ge/in/not_in/is_system_missing/is_user_missing/is_valid/is_missing`，或组合 `{op:"and"|"or", conditions:[...]}`（非空）。字符串仅支持 `eq/ne/in/not_in/is_*`；数值比较容差 1e-12；缺失值（系统或用户缺失）参与比较运算一律为假，需用 `is_*` 判定。筛选只记录 `hiddenRowIds`（不改底层行、不删除），`data_view()` 仅返回可见行，`data_view(include_hidden=True)` 返回全部并标 `hidden`；`clear_filter()` 恢复全部原行；`get_filter/visible_row_ids` 可查。筛选/清除入撤销栈。
  - `recode_to_new_variable(source_variable_id, new_name, mapping, else_rule="error", data_type=None, measure=None, decimals=None, width=None, label="", value_labels=None, user_missing=None)`：`mapping` 支持 `{"from":v,"to":t}`、`{"kind":"discrete","values":[...],"to":t}`、`{"kind":"range","min":a,"max":b,"minInclusive":true,"maxInclusive":true,"to":t}`；`to=null` 表示系统缺失；多规则顺序/重叠/重复检测（区间重叠、离散点落入区间均 `overlapping_recode_rules`）。`else_rule`：`"error"`（未匹配显式 `unmapped_recode_value`）、`"copy"`（要求目标类型=源类型）、`"system_missing"` 或匹配目标类型的字面量（关键字保留）。源值为系统缺失时新值仍为系统缺失；重编码覆盖全部底层行（含被筛选隐藏的行），源变量/原始值不变。新变量生成稳定 ID 并写 `provenance`：`kind="recode"`、`sourceVariableId/sourceVariableName/sourceDataDigest`、规范化 `mapping/elseRule`、`parametersDigest=sha256:...`、`affectedRows/matchedRows/elseRows/systemMissingRows`；`recode_history()` 返回 `recode-0001…` 记录；所有失败 PACT ErrorResponse 且不改状态/不烧变量 ID。
- **I03 统计输出与 Q04**：
  - `run_frequency(variable_id)`/`run_descriptive(variable_id)` 经注入端口 `stats_engine` 对当前可见行调用对应方法；请求含 `contractVersion/method/variableId/variableName/dataType/values/userMissing/valueLabels/labelDisplay` 与 `parameters={filterId,filterApplied,inputRowIds,underlyingRowCount}`；无引擎返回 `unsupported_capability/stats_engine_not_injected`；引擎异常/非法响应转 `internal_error`；引擎 ErrorResponse 原样返回且不分配输出 ID。输出记录 schema、`node`、`result`、变量快照、输入行 ID、筛选 ID、源版本；输出 ID 仅在成功后分配。
  - `output_tree()` 根 `output-root` 下 `children` 为 `OutputTable` 节点，节点含 `outputId/nodeId/kind/title/dictionaryId/variableId/variableName/parameters/engine/runId/inputDigest/rawValuesDigest/labelDisplay/totalN/validN/missingN/userMissingN/systemMissingN`，描述统计含 `mean/sum/min/max/median/variance/stdDev/varianceKind`，频数含 `validCategoryCount/missingCategoryCount/systemMissingCount`。`get_output/list_outputs/locate_output/outputs_for_variable` 支持按输出 ID 反查变量当前记录（或变量快照）、参数、引擎、`runId`、`inputDigest`、输入行与均值。输出为追加式分析记录，不随模型撤销删除；`labelDisplay` 切换只影响后续输出 `display`，原始值摘要不变。
  - **Q04 固定夹具**：变量列 `[1, 3, null, 99]`，值标签 `1:低, 3:高, 99:用户缺失`，`userMissing=[{"kind":"discrete","values":[99]}]`：有效 2（1,3）、缺失 2（用户 1：99 + 系统 1：null）、均值 2、和 4、中位 2、样本方差 2、标准差 √2；频数有效类别 1/3 各 1，用户缺失类别 99 计 1，系统缺失 1。`set_user_missing(var, [])` 解除 99 规则后底层原始值仍 `[1,3,null,99]`（`rawValuesDigest` 不变）：有效 3（1,3,99）、缺失 1（null）、均值 103/3≈34.3333、和 103、中位 3；频数有效类别 1/3/99 各 1，无用户缺失类别，系统缺失 1。标签显示开启后频数 `display` 为 `低/高/用户缺失` 而 `value` 仍 1/3/99，关闭恢复 `1/3/99`。
- **撤销/重做与快照**：`undo()/redo()` 覆盖变量新增、字典更新、筛选应用/清除、重编码；空栈返回 `invalid_command/empty_undo_stack|empty_redo_stack`；撤销/重做恢复模型状态并保留输出记录。`to_snapshot()/snapshot_json()/from_snapshot(snapshot, stats_engine=..., session_id=...)` 保存/恢复变量、原始行、筛选、重编码历史、输出、计数、版本、撤销重做栈、`labelDisplay/viewMode`；重开后快照（去 `sessionId`）一致并可继续查询、统计、撤销重做。诊断 `traceSeq` 不入模型快照，避免错误路径影响“无部分修改”快照比较。

### 2.3 能力差异与外部未验（`editors/statistics/profiles.py`）

- 内部参考配置 `spss-style`（`referenceKind=internal-reference-profile`；明确不是真实 SPSS 验收）；缺失/标签/百分比/ID 方案/分母声明写入 profile。
- 能力差异 10 项：`supported=3`（`I01_variable_dictionary`、`I02_data_preparation_filter_recode`、`I03_frequency_descriptive_output`）；`limited_degradation=1`（`stats_basic_subset_and_missing_rules`：仅频数+基础描述统计，用户缺失仅离散/数值范围，无权重/分位数/置信区间/标准误/偏度峰度/流式）；`unsupported=5`（`I04_crosstabs`、`I05_regression_models`、`I06_syntax_replay`、`I07_complex_designs`、`I08_sav_zsav_output_exchange`）；`unverified_external=1`（`spss_desktop_native_files_output_viewer_external`：真实 IBM SPSS Statistics 桌面、原生 `.sav/.zsav/.spv`、输出查看器）。`capability_diff()` 深拷贝隔离，`unsupportedCodes` 显式对应 `unsupported_capability`/`unverified_external`。
- `unverified_external_report()`：`verified=false`；策略不启动 IBM SPSS/GUI、不下载/安装、不读写用户 SPSS 数据/语法/输出/配置，原生 `.sav/.zsav/.spv` 未实现；`features` 全部 false；外部验证需主人批准隔离环境与离线夹具另证。

## 3. 影响对象、兼容、限制与回退

- 新增：`editors/statistics/`（`__init__.py`、`envelope.py`、`profiles.py`、`session.py`、`README.md`）；`workers/statistics/`（`__init__.py`、`envelope.py`、`engine.py`、`README.md`）；`tests/statistics/`（`run_tests.py` 仅标准库薄入口、`README.md`）；`tools/statistics/run_statistics_tests.py`（24 断言：B01–B08、W01–W03、I01_01–03、I02_01–04、Q04_01–04、C01–C02）；`docs/workstation/evidence/MOD-I/MOD-I-build-01/`（14 文件含 ADR-10、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（MOD-I 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、既有测试、旧证据、正式应用源码、夹具；prestate 1312 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 已知限制：描述统计仅数值变量；用户缺失仅离散/范围；无权重、分位数、置信区间、标准误、偏度/峰度、分层/分组、流式大文件；标签显示为会话级布尔偏好；输出追加记录不随撤销删除；筛选条件在应用时固定隐藏行 ID（字典缺失规则更新会按条件重算隐藏行）；`else_rule` 字符串关键字保留；快照 JSON 由调用方保存，不新建存储层；无 GUI/输出查看器/原生文件读写。
- 未验：真实 IBM SPSS Statistics 桌面软件、原生 `.sav/.zsav/.spv` 往返与输出查看器、I04–I08（交叉表检验、回归、语法生成/重放、复杂设计、SAV/ZSAV/输出格式交换）、加权/高级统计、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动任何 GUI/SPSS，未读取/写入用户真实数据/语法/输出/配置。
- 回退：删除新增 `editors/statistics/`、`workers/statistics/`、`tests/statistics/`、`tools/statistics/`、`docs/workstation/evidence/MOD-I/`；把 `tasks.json` MOD-I 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先定义变量字典和标签显示策略」），删除 HANDOFF 顶部 MOD-I 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
