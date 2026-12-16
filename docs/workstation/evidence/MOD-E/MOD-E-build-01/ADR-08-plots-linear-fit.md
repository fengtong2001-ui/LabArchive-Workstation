# ADR-08 Origin 风格科学绘图模块与线性拟合计算包（MOD-E）

- 决策编号：ADR-08
- 日期：2026-12-16
- 关联任务：MOD-E「Origin 科学绘图」（工单 MOD-E-build-01；M4，role 绘图，depends DEMO-02；scope「editors/plots、拟合计算包」；accept「E01–E03 通过，字段交换不影响图层映射」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不构成真实 Origin/OriginPro 实机验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节相关场景、06–12 节、19 节 E（Origin）、26–30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；既有模块公开接口 `editors/grid`（MOD-A 数据字段/工作表读取）、`editors/prism`/`workers/stats`（MOD-C 端口/计算包隔离风格）、`editors/slides`（图表消费/快照风格）、`demo/s2`/`tests/demo02`（公开端口组合与证据惯例）。
- 证据根：`docs/workstation/evidence/MOD-E/MOD-E-build-01/`。

## 1. 背景与约束

1. MOD-E 要求交付第一版内部可用的 Origin 风格科学绘图与拟合模块（纯 Python 3.9 标准库、无 numpy/scipy/matplotlib/第三方依赖、无下载/安装、无网络、无 GUI/Tk/Qt）：E01 列角色 X/Y/误差及稳定字段 ID 定位、列顺序变化后图层/曲线映射保持；E02 坐标轴属性（范围/刻度/单位/标签）与曲线/图层属性（样式/图例）可分别编辑独立撤销，修改样式不改原始数据不触发重拟合；E03 确定性最小二乘线性拟合（夹具 `x=[0,1,2], y=[1,3,5]` → 斜率 2、截距 1、残差 0），拟合记录含输入字段 ID/范围/参数/残差，拟合结果与原始数据分离，样式变更不改拟合结果或其他图层轴范围。
2. 分层边界：`editors/plots/` 仅可导入标准库与自身/contracts，不互引其他编辑器，不导入 core/shell/hosts/adapters/workers，不读写文件系统、不启动 GUI/Origin；拟合算法依据“与 C 共用数值基础，各自保存图形语义和面板状态”放入独立计算包 `workers/plots/`，`PlotSession` 通过注入的 `fit_engine` 端口调用（与 MOD-C `PrismSession` 注入 `StatsEngine` 同模式），不新建存储层。
3. 不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1/`、`demo/s2/`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；未提交/推送；不用 CodeBuddy。
4. 真实 Origin/OriginPro 桌面软件与原生工程 `.opj/.opju`、E04–E08 其余能力：不下载/不安装/不启动、不读取用户 Origin 工程/数据/配置；不实现项显式登记 `unsupported`/`limited_degradation`/`unverified_external`，不静默丢数据。

## 2. 决定

### 2.1 `editors/plots/`（纯标准库无头绘图会话）

- 文件：`envelope.py`（PACT-01 1.0.0 `ok`/`error_response`/canonical JSON/SHA-256）、`model.py`（角色/字段/样式/轴校验）、`profiles.py`（能力差异/外部未验）、`session.py`（`PlotSession`）、`__init__.py`、`README.md`。只导入 `copy`/`hashlib`/`json`/`math`/`re` 与同目录模块。
- **每类状态唯一写入者**：`PlotSession` 持有字段数据/角色/顺序、坐标轴/图层/曲线样式模型、不可变拟合记录与快照；不写文件、无数据库、无 GUI。外部数据集通过公开接口 `add_field` 接入（集成/测试层可用真实 MOD-A `GridSession.cell_value` 读取列后注入，不改 MOD-A、不引入 `editors.grid` 导入）。
- **错误信封**：所有失败返回冻结 PACT `ErrorResponse`（`not_found/field_not_found|axis_not_found|layer_not_found|curve_not_found|fit_not_found`、`validation_failed/role_mismatch|invalid_role|duplicate_field_id|invalid_error_values|length_mismatch|invalid_field_order|role_in_use|invalid_axis_range|invalid_axis_property|invalid_tick_spacing|invalid_axis_position|invalid_line_width|invalid_color|invalid_line_style|invalid_symbol|invalid_error_bars|invalid_legend|invalid_layer_property|invalid_layer_flag|duplicate_fit_id`、`invalid_request/no_fit_engine|empty_patch|fit_requires_data_curve`、`invalid_command/empty_undo_stack|empty_redo_stack` 等），无静默忽略/无部分修改。

#### E01 列角色与稳定字段 ID

- `ROLES=("x","y","error","ignore")`（角色声明与含义由 `profiles.ROLES_DECLARED`/`list_fields().roleMeanings` 公开）；字段值仅有限数值或 null；误差列必须非负，违规 `invalid_error_values`。
- 字段分配稳定 ID `field-0001…`（显式 ID 必须唯一）；曲线 `add_curve(x_field_id, y_field_id, yerr_field_id=None, ...)` 与拟合记录只保存 `xFieldId/yFieldId/yerrFieldId`，从不按列序号/位置；`curve_series` 每次按字段 ID 现场解析 `x/y/yerr/points`。角色校验：x 字段必须 `x`、y 字段必须 `y`、误差字段必须 `error`，长度一致（数据与误差），否则显式错误。
- `reorder_fields(order)`/`move_field(field_id, to_index)` 只改 `fieldOrder` 展示顺序，不改字段 ID/角色/原始值/曲线绑定；`set_field_role` 对仍被曲线引用的字段改成不兼容角色返回 `role_in_use`。测试用真实 MOD-A `GridSession` 构造 `Time/Signal/Err` 三列并通过公开 `cell_value` 读取，验证重排/交换后曲线 `xFieldId/yFieldId/yerrFieldId` 与 `curve_series` 数据均保持、MOD-A 工作表快照前后不变。
- 快照 `plots.session.v1` 保存 `fieldOrder/fields/axisOrder/axes/layerOrder/layers/curveOrder/curves/fitOrder/fits` 与计数器；`from_snapshot` 恢复计数器并从内容补足最大后缀，重开自动 ID 不冲突（测试重开新增字段为 `field-0004`、新拟合为 `fit-0002`/`fit-curve-0003`）。

#### E02 坐标轴、曲线与图层编辑（独立撤销）

- 默认配置：`x-axis-0001`（bottom，0..10，主刻度 2，次刻度 1，标题 X）、`y-axis-0001`（left）、`layer-0001`（绑定 x/y 轴，含 `curveIds`）。
- `update_axis`（别名 `set_axis_range`/`set_axis_ticks`/`set_axis_unit`/`set_axis_title`）可编辑 `title/unit/min/max/tickMajor/tickMinor/position/visible`；校验 min<max、主线>0、次线 0..major、位置符合轴 kind。`update_curve` 可独立编辑 `style`（`color #RRGGBB`、`lineStyle solid|dash|dot|dashdot`、`lineWidth 0.1..20`、`symbol circle|square|triangle|diamond|cross|none`、`symbolSize 1..100`、`errorBars bool`）、`legend`（`visible`/`label`）、`name`；`update_layer` 只允许 `name/visible/legendVisible`（轴/字段映射不可静默改）。轴、图层、曲线全部引用稳定 ID。
- 模型历史：`undo_stack` 保存坐标轴/图层/曲线模型前后快照（不包含字段原始值/拟合记录）；`undo`/`redo` 只恢复模型并递增 `documentVersion`。因此轴编辑与曲线样式编辑可按步分别撤销/重做：先编辑轴再编辑曲线样式，撤销曲线仅恢复曲线（轴保留修改），再撤销轴恢复原轴；字段数据与拟合记录全程不变。每次变更版本递增，快照恢复 `version_counter` 防版本回退。
- 多轴/多图层基础容器：`add_axis(kind="x"|"y")`、`add_layer(x_axis_id,y_axis_id)` 支持多个轴与图层；图层 1 与图层 2 轴/样式完全隔离（测试图层 1 编辑后图层 2 轴范围/曲线样式不变）。`axis_counter` 按类型共享序号（`x-axis-0002`/`y-axis-0003`），ID 唯一。**不实现 E04 共享轴联动/多图叠加同步**，能力差异显式 `unsupported`，不伪称同步。

#### E03 确定性线性拟合（`PlotSession` 端口编排 + `workers/plots` 计算包）

- **计算包 `workers/plots/`**（只导入标准库 `copy/hashlib/json/math` 与同目录模块，不导入其他层/无 IO/GUI/第三方）：
  - `envelope.py`、`linear_fit.py`（含 `linear_least_squares` 与 `LinearFitEngine`）、`__init__.py` 与 README。
  - `linear_least_squares(xs, ys, weights=None, x_range=None, ...)`：确定性加权/普通最小二乘直线拟合 `y=slope*x+intercept`；按点检查缺失 `missing_value`、非有限 `non_finite`、权重非正/非有限 `invalid_weight`、闭区间外 `out_of_range` 并写入 `exclusions`（含原索引/x/y/权重/原因）；有效点 <2 → `invalid_range`/`insufficient_points`；x 加权方差≈0 → `zero_x_variance`；结果仅有限数；输出 `values{slope,intercept,rSquared,sse,n,df,xMean,yMean}`、`parameters{method,weighted,xRange,inclusive,minPoints,fitModel}`、`fitRecord{curveId,fieldX,fieldY,inputRange,parameters,pointsUsed,exclusions}`、`residuals[{index,x,y,fitted,residual,weight,weightedSquaredResidual}]`、`inputs`。
  - `LinearFitEngine.fit(request)`（别名 `analyze`）：校验 `contractVersion` 主版本 1、方法 `linear_least_squares`、`plots.fit-input.v1` 输入；计算 `inputDigest = "sha256:"+sha256(canonical_json(input))`、`paramsDigest`、`outputs`、`inputVersions`、`currentVersions`、`status=succeeded`、`applied=true`、`engine={name:"labarchive.workers.plots.linear_fit",version:"1.0.0"}`、`precision`（无舍入 float64；容差 `abs(actual-reference)<=1e-10+1e-8*abs(reference)`）；错误返回 PACT `ErrorResponse`（`unsupported_version`/`unsupported_operation`/`invalid_request`/`validation_failed` 等）。无第三方向量库。
  - 手算复核：夹具 `[0,1,2]/[1,3,5]` → slope 2、intercept 1、SSE 0、R² 1；噪声 `[0,1,2]/[1,2,4]` 未加权 slope 1.5/intercept 5/6/SSE 1/6、权重 `[1,1,4]` 加权 slope 11/7/intercept 17/21/SSE 4/21、残差 `[4/21,-8/21,1/21]`；范围/权重排除 `invalid_weight`/`out_of_range` 与缺失 `missing_value` 均在测试按容差核对。
- **`PlotSession.linear_fit(curve_id, weights=None, x_range=None, label=None, fit_id=None)`**：
  - 无注入引擎返回 `invalid_request/no_fit_engine`；仅允许数据曲线；把字段 ID/原始 x/y/weights/xRange 组成 `plots.fit-input.v1` 请求交注入的 `fit_engine.fit`；引擎报错原样返回，不产生部分拟合记录/拟合曲线；成功响应验证数值有限与 `inputDigest` 存在。
  - 保存不可变拟合记录于 `session.fits[fitId]`（`fitId`、`kind`、方法/标签、`curveId/layerId`、`fieldXId/fieldYId`、`inputRange`、`parameters`、`values`、`residuals`、`exclusions`、`pointsUsed`、`fitRecord`、`inputDigest`、`engine`、`precision`、`inputs`、`fitCurveId`、`plotVersion`），并在同图层自动添加 `kind="fit"` 曲线 `fit-curve-…`（绑定 `fitId` 和原字段 ID，`curve_series` 返回 `x` 域端点与预测线点，默认样式 `#D9534F/dash/none/errorBars=false`）。返回公开结果含同名字段。
  - 拟合记录不进入模型快照/撤销栈；样式/图例/轴编辑不调用引擎、不修改拟合记录，不影响其他图层轴范围（测试 CountingFitEngine 调用次数恒为 1、拟合记录逐字段相等、第二图层轴范围与曲线不变；撤销序列仅恢复样式，拟合记录不变）。拟合记录与原始字段分离：字段值自始至终只读（测试快照比较）。
  - E06 线性子集：支持正权重、闭区间 `xRange`、逐点排除原因与完整残差表；非线性/多项式/鲁棒拟合、置信/预测带、残差诊断图未实现，能力状态标 `limited_degradation` 并说明线性子集，不冒称完整 E06。
- 快照重开：保留字段/角色/顺序、全部轴/层/曲线（含拟合曲线与样式）、拟合记录/残差/参数、计数器与文档版本；重开后继续编辑/新拟合 ID/版本单调（`r8→r10`、`fit-0002`/`fit-curve-0003`），历史栈按新会话为空。

### 2.2 能力差异与外部未验（`editors/plots/profiles.py`）

- 内部参考配置 `origin-style`（`referenceKind=internal-reference-profile`；明确不是真实 Origin 验收）；角色声明 `x/y/error/ignore`。
- 能力差异共 9 项：`supported=3`（E01 列角色/稳定字段 ID、E02 轴/曲线/图层编辑独立撤销、E03 线性拟合）；`limited_degradation=1`（E06 拟合权重/区间/排除/残差表仅线性子集）；`unsupported=4`（E04 多图叠加/共享 X 轴同步、E05 矩阵热图/等高线、E07 模板与批图、E08 三维曲面/原生 OPJ/OPJU 交换）；`unverified_external=1`（真实 Origin 桌面重开与原生 `.opj/.opju` 交换）。`capability_diff()` 返回深拷贝，外部修改不污染模块常量。
- `unverified_external_report()`：`verified=false`；策略不启动 Origin/OriginPro/GUI、不下载/安装、不读写用户 Origin 工程/数据/配置、不解析/写回 `.opj/.opju`；原生交换与桌面重开要求主人在批准的隔离环境或离线夹具下另行取证。本卡未下载/安装/启动 Origin 或任何 GUI，未读取任何用户工程。

## 3. 影响对象、兼容、限制与回退

- 新增：`editors/plots/`（`__init__.py`、`envelope.py`、`model.py`、`profiles.py`、`session.py`、`README.md`）；`workers/plots/`（`__init__.py`、`envelope.py`、`linear_fit.py`、`README.md`）；`tests/plots/`（`run_tests.py` 仅标准库薄入口、`README.md`）；`tools/plots/run_plots_tests.py`（22 断言：B01–B07、E01_01–03、E02_01–03、E03_01–06、P01、C01–C02）；`docs/workstation/evidence/MOD-E/MOD-E-build-01/`（14 文件含 ADR-08、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（MOD-E 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1/`、`demo/s2/`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；MOD-E prestate 1255 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 已知限制：`editors/plots` 不直接导入 `workers/plots`，调用方须注入 `LinearFitEngine`（未注入时拟合显式 `no_fit_engine`）；`PlotSession` 为内存无头会话，快照 JSON 供调用方/既有 STORE 保存，不新建存储层；E04–E08 未实现；E06 仅线性子集；模型 undo/redo 不恢复字段顺序/角色更改，也不移除拟合记录（仅恢复轴/层/曲线模型快照）；`fit` 操作本身进入模型历史（撤销会移除拟合曲线但拟合记录保留，避免删除已发布结果）；`add_curve` 后修改被绑定字段角色被拒绝（`role_in_use`）。
- 未验：真实 Origin/OriginPro 桌面软件重开/导出/模板/三维、原生 OPJ/OPJU 往返、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；E04/E05/E07/E08 功能本身未实现；未下载/安装/启动任何 GUI/Origin，未读写用户数据/配置。
- 回退：删除新增 `editors/plots/`、`workers/plots/`、`tests/plots/`、`tools/plots/`、`docs/workstation/evidence/MOD-E/`；把 `tasks.json` MOD-E 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先实现确定性线性拟合样例」），删除 HANDOFF 顶部 MOD-E 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
