# workers/statistics/ — MOD-I 统计计算包（无头，纯标准库）

仅使用 Python 3.9 标准库与同目录模块（`envelope.py`/`engine.py`），不导入 `editors/`、`adapters/`、`hosts/`、`shell/`、`core/` 或其他 `workers/`，不读写文件系统、不访问网络、不启动 GUI/SPSS、无第三方依赖。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 信封（`ok`/`error_response`/canonical JSON/SHA-256）。 |
| `engine.py` | `StatisticsEngine.frequency/descriptive/run`、纯函数 `compute_frequency`/`compute_descriptive`、缺失规则/值标签校验与分类 `normalize_missing_rules`/`normalize_value_labels`/`is_user_missing`/`classify_values`。无状态、确定性：`runId`/`inputDigest`/`parameters` 由规范化请求内容派生；错误均为 PACT `ErrorResponse`。 |
| `__init__.py` | 公开导出。 |

## 请求与结果

- 请求（`frequency` 或 `descriptive`）：`contractVersion`（主版本须为 1）、`variableId`、`variableName?`、`dataType`（`numeric`|`string`）、`values`（原始值数组，`None` 为系统缺失）、`userMissing`（缺失规则数组，可选）、`valueLabels`（`[{value,label}]`，可选）、`labelDisplay`（布尔，可选）、`parameters`（附加参数对象，可选）、`runId?`/`requestId?`。
- 缺失语义：`None` = 系统缺失（始终不计入有效值）；用户缺失规则支持 `{"kind":"discrete","values":[...]}`（数值/字符串）与 `{"kind":"range","min":...,"max":...,"inclusive":true}`（仅数值，`min`/`max` 至少一项，`min <= max`）。`missingN = userMissingN + systemMissingN`。规则/取值类型不符、重复规则值、重复标签、非有限数值、未知规则等均显式报错。
- 值标签：`[{value,label}]`；查找按原始数值/字符串等价匹配。`labelDisplay=false` 时 `display` 为原始编码（数值整数显示如 `"1"`，缺失显示 `"."`）；`labelDisplay=true` 且存在标签时 `display` 为标签文本，`value`/`label` 字段保持原始编码，绝不改写输入。
- 频数结果 `statistics.frequency.v1`：`totalN`/`validN`/`missingN`/`userMissingN`/`systemMissingN`、`validCategories`（`value/label/display/count/percentOfValid/percentOfTotal`，按原始值升序）、`missingCategories`（用户缺失类别，`missingKind="user"`）、`systemMissingCount`/`systemMissingPercentOfTotal`、`rawValuesDigest`、`parameters`、`engine`（`workers.statistics` 1.0.0）、`runId`、`inputDigest`、`variable`。百分比为 0..1 比值（分母为 0 时 0.0）。
- 描述统计结果 `statistics.descriptive.v1`（仅数值变量）：`totalN`/`validN`/`missingN`/`userMissingN`/`systemMissingN`、`mean`/`sum`/`min`/`max`/`median`、`variance`/`varianceKind="sample_n_minus_1"`/`stdDev`、`rawValuesDigest`、`parameters`、`engine`、`runId`、`inputDigest`。有效 N=0 时 `mean/min/max/median/variance/stdDev` 为 `null`、`sum=0.0`；有效 N=1 时 `variance/stdDev` 为 `null`。
- 错误：`invalid_request`、`unsupported_version`、`unsupported_operation`、`validation_failed`、`type_mismatch`、`internal_error`，均使用冻结 PACT 错误码并附 `details.reason`。

## 边界/未验

- 仅频数与基础描述统计；不含交叉表检验、回归、语法重放、复杂设计、权重、分位数/置信区间/偏度峰度、SAV/ZSAV/输出查看器或真实 SPSS 交互（I04–I08 与桌面软件未实现/未验，见 `editors/statistics/profiles.py`）。引擎不读取任何用户数据/文件。
