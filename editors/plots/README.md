# editors/plots/ — MOD-E Origin 风格科学绘图（内部可用，无头）

纯 Python 3.9 标准库（`copy`/`hashlib`/`json`/`math`/`re`）；只导入标准库与同目录模块，不导入其他编辑器、`workers/`、`core/`、`shell/`、`hosts/`、`adapters/`；不读写文件系统/网络/数据库，不启动 GUI/Origin/Tk/Qt；不下载/安装依赖。拟合计算由注入的 `fit_engine` 端口提供（配套 `workers/plots/` `LinearFitEngine`），图层与样式状态由本会话唯一持有。Origin 只是内部参考风格，不是真实 Origin 验收。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response`/canonical JSON/SHA-256；错误码使用冻结集合。 |
| `model.py` | 声明 `ROLES=("x","y","error","ignore")` 与角色含义；字段值有限数值/null 校验（误差列非负）；曲线样式键校验（color/lineStyle/lineWidth/symbol/symbolSize/errorBars）；坐标轴默认值/补丁校验（title/unit/min/max/tickMajor/tickMinor/position/visible）。 |
| `profiles.py` | `origin-style` 内部参考配置、角色声明、能力差异 9 项（`supported=3`：E01/E02/E03；`limited_degradation=1`：E06 仅线性拟合权重/闭区间/排除原因/残差表；`unsupported=4`：E04 共享轴同步、E05 矩阵热图/等高线、E07 模板批图、E08 三维/原生工程交换；`unverified_external=1`：真实 Origin 桌面重开/原生 `.opj/.opju` 交换）；`unverified_external_report`（`verified=false`）。 |
| `session.py` | `PlotSession`（snapshot schema `plots.session.v1`）：字段稳定 ID（`field-0001`…）与角色；`add_field`/`set_field_role`/`update_field_meta`/`reorder_fields`/`move_field`/`get_field`/`list_fields`；默认 X/Y 轴与 `layer-0001`；`add_axis`/`update_axis`/`set_axis_range`/`set_axis_ticks`/`set_axis_unit`/`set_axis_title`/`get_axis`/`list_axes`；`add_layer`/`update_layer`/`list_layers`；`add_curve`（绑定 `xFieldId`/`yFieldId`/`yerrFieldId`，角色/长度校验）/`update_curve`（style/legend/name）/`get_curve`/`curve_series`（按稳定字段 ID 实时解析数据/误差或拟合线，不受字段列顺序影响）；`linear_fit`（经注入 `fit_engine.fit` 端口，记录 fieldXId/fieldYId/range/parameters/residuals/exclusions/inputDigest，并添加 `kind="fit"` 曲线到同图层，fit 记录独立不可变）；`get_fit`/`list_fits`；`undo`/`redo`（仅坐标轴/图层/曲线样式模型，字段原始数据与拟合记录不在快照内，不被样式编辑或撤销改变）；`summary`/`to_snapshot`/`snapshot_json`/`from_snapshot`（恢复字段/角色/顺序/轴/层/曲线/拟合记录与计数器，防 ID 冲突/版本回退）。 |

## 关键语义

- **E01 列角色与稳定字段 ID**：列可声明为 X/Y/误差/忽略；曲线和拟合记录始终按 `fieldId` 定位。`reorder_fields`/`move_field` 只改字段显示顺序，不改字段 ID、数据或曲线绑定；`curve_series` 重排后返回同一组数据。被现有曲线使用的字段若改为不兼容角色返回 `validation_failed/role_in_use`。
- **E02 图层/轴/曲线独立编辑**：`update_axis`（范围/刻度/单位/标题/位置/可见）与 `update_curve`（样式/图例/名称）、`update_layer` 均为独立历史步骤；修改轴或样式不修改原始字段值，不触发拟合。支持多轴/多图层基础容器（每图层绑定轴 ID），不实现 E04 共享轴联动；`update_curve` 对拟合曲线同样只改样式，不改拟合记录。
- **E03 确定性线性拟合**：`linear_fit(curve_id, weights=None, x_range=None, label=None, fit_id=None)` 把数据曲线的字段 ID/原始 x/y/weights/xRange 作为 `plots.fit-input.v1` 输入经注入的 `fit_engine` 计算；返回/保存不可变拟合记录（斜率、截距、R²、SSE、n、df、使用点、排除项、残差表、输入区间、参数、`inputDigest`、引擎版本、拟合曲线 ID/版本）并新增 fit 曲线。样式变化不再次调用拟合引擎，不改变拟合记录或其他图层轴范围。
- **E06 线性拟合子集**：支持正权重、闭区间 `xRange`、逐点排除原因（`missing_value`/`invalid_weight`/`out_of_range`）、完整残差表；仅线性最小二乘，不含非线性/多项式/鲁棒拟合/置信带（状态 `limited_degradation`）。
- **错误**：返回冻结 PACT `ErrorResponse`（如 `not_found/field_not_found`、`validation_failed/role_mismatch`、`validation_failed/invalid_axis_range`、`validation_failed/insufficient_points`、`invalid_request/no_fit_engine`）；无静默丢字段/曲线/拟合记录。

## 未实现/未验

E04 多图叠加/共享 X 轴联动、E05 矩阵热图/等高线、E07 图模板与批图、E08 三维曲面/原生 OPJ/OPJU 读取写回均未实现（显式登记于能力差异）；真实 Origin/OriginPro 桌面软件重开、原生工程往返、导出保真、GUI/交互/录屏、Windows/Linux、性能门槛未验；本卡未下载/安装/启动 Origin 或任何 GUI，未读取/修改用户 Origin 工程/数据/配置。
