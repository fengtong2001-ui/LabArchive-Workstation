# workers/stats/ — MOD-C 统计计算包（纯标准库）

仅使用 Python 3.9 标准库（`math`、`hashlib`、`json`）与同目录模块；不导入 `editors/`、`core/`、`shell/`、`hosts/`、`adapters/`，不引入 scipy/numpy 或任何第三方依赖；无文件系统/GUI/网络访问。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容结果/错误信封、canonical JSON/SHA-256。 |
| `ttest.py` | 独立双样本双侧 t 检验：均值/样本方差（n-1）；等方差合并方差与 Welch/Satterthwaite 自由度；`pValue` 由正则化不完全贝塔函数（Lentz 连分式）求 `I_{df/2,1/2}(df/(df+t^2))`；`tCritical` 对同一双侧 P 函数二分至 ≤1e-13；差值置信区间 `diff ± tCritical*SE`。输入校验与独立快照解析（`prism.analysis-input.v1`；`value`/`excluded`/`empty` 三态；排除/空值列表；非数值、非有限值、样本不足、零方差明确诊断；不返回 NaN/Inf 成功结果）。 |
| `engine.py` | `StatsEngine.analyze(request)`：校验 `contractVersion` 主版本/方法/参数，调用 `ttest.compute`，返回 PACT `RunResult` 兼容结构（`ok`、`sessionId`、`runId`、`status=succeeded`、`inputVersions`、`paramsDigest`、`engine`、`outputs`、`diagnostics`、`applied=true` 等）并附加 `values`、`groups`、`sampleSizes`、`exclusions`、`emptyCells`、`precision`、`inputDigest`、`methodLabel`；错误返回 PACT `ErrorResponse`。 |

## 数值基准来源

- 等方差 `r1/r2`、Welch `r1/r2` 的 `t`、`df`、`P` 与等方差 95% 差值区间与仓库既有 `docs/workstation/evidence/REF-01/REF-01-build-01/04-stats-baseline.txt`、`expected-values-v1.tsv`、`REF-01-review-01/05-stats-independent.txt`（scipy + 自写积分 + df=4/3 解析闭式）以及 PLAN 第 04/26 节参考值比较，按 `abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)` 未舍入比较。
- REF-01 的 Welch 置信区间列为空；Welch CI 无独立基准，仅做有限性与区间包含差值的结构核对并如实登记未验。
- 本包是独立重写的纯标准库实现，不复用 REF-01 程序或第三方库作为运行时依赖；`tests/prism` 仅把 REF-01 证据当数值对照基准。

## 边界

- 仅实现独立双样本双侧 t 检验子集；未实现配对/单侧/其他检验；未做 PLAN 第 27 节性能基准或大规模数据测试。
