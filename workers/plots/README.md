# workers/plots/ — MOD-E 确定性线性拟合计算包（纯标准库）

仅使用 Python 3.9 标准库（`copy`、`hashlib`、`json`、`math`）与同目录模块；不导入 `editors/`、`core/`、`shell/`、`hosts/`、`adapters/`、其他 worker，不使用 numpy/scipy，不读写文件系统/网络/数据库，不启动 GUI。只做纯数值计算，不持有图层/样式/数据存储；由 `editors/plots.PlotSession` 经注入的 `fit_engine` 端口调用。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response`/canonical JSON/SHA-256；错误码使用冻结集合。 |
| `linear_fit.py` | `LinearFitEngine.fit(request)`（别名 `analyze`）与 `linear_least_squares`：确定性普通/正权重最小二乘直线拟合（`y = slope*x + intercept`）；支持正有限权重、闭区间 `xRange` 限制、显式逐点排除原因（`missing_value`/`non_finite`/`invalid_weight`/`out_of_range`）、完整残差表（`index,x,y,fitted,residual,weight,weightedSquaredResidual`）、拟合记录（曲线/字段 ID/范围/参数/使用点/排除项/`inputDigest`）；不可用时返回 `validation_failed` + 稳定原因（`length_mismatch`/`invalid_range`/`insufficient_points`/`zero_x_variance`/`non_finite_result`），不返回 NaN/Inf 成功结果。 |

## 输出约定

- 纯无舍入 IEEE-754 float64；数值容差 `abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)`。
- 成功响应含 `method=linear_least_squares`、`engine={name:"labarchive.workers.plots.linear_fit",version:"1.0.0"}`、`precision`、`values{slope,intercept,rSquared,sse,n,df,xMean,yMean}`、`fitRecord`、`residuals`、`exclusions`、`inputs`、`inputDigest`（`sha256:` + `plots.fit-input.v1` canonical JSON 散列）、`inputVersions`、`paramsDigest`、`outputs`、`diagnostics=[]`、`status=succeeded`、`applied=true`。
- 排除点不进入拟合；有效点少于 2 或 x 方差为 0（含加权）时显式失败，不返回假成功。

## 未实现/未验

仅一维直线最小二乘拟合（含正权重/闭区间/排除/残差表）；未实现多项式、非线性、鲁棒/正交距离回归、置信区间/预测带、残差诊断图、原生 Origin 拟合引擎对照；未做 Windows/Linux/性能门槛；未启动真实 Origin。详见 `docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md` 与 ADR-08。
