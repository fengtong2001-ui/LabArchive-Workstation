# editors/events/ — MOD-H FlowJo 风格事件数据工作区（内部可用，无头）

纯 Python 3.9 标准库（`copy`/`hashlib`/`json`/`math`）与同目录模块；不导入其他编辑器、`adapters/`、`workers/`、`core/`、`shell/`、`hosts/`；不访问文件系统、网络、数据库，不启动 GUI/FlowJo/Tk/Qt；不下载/安装依赖。FCS/工作区字节由调用方经 `adapters/flow_formats/` 解析后以中性数据注入 `EventSession`（编辑器不导入适配器）。FlowJo 只是内部参考风格，不是真实 FlowJo 验收。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response`/canonical JSON/SHA-256。 |
| `gates.py` | 矩形/多边形门规范化与闭边界（含边界/顶点）包含判定：矩形 `x_min<=x<=x_max, y_min<=y<=y_max`；多边形顶点有限、至少 3 个不同顶点、非零面积、拒绝自交（`degenerate_polygon`/`self_intersecting_polygon`）；边界 `inclusive`。 |
| `profiles.py` | `flowjo-style` 内部参考配置、10 项能力差异（`supported=3` H01/H02/H03、`limited_degradation=1` FCS 只读子集、`unsupported=5` H04 坐标变换/H05 模板批处理/H06 补偿矩阵/H07 工作区移动交换/H08 布局扩展、`unverified_external=1` 真实 FlowJo 桌面/原生 WSP）、`unverified_external_report()` verified=false。 |
| `session.py` | `EventSession`（schema `events.session.v1`）：`import_workspace(resolved)` 导入中性解析工作区（样本 `sampleId/name/locator/sha256/bytesLength/channels/events`，稳定事件 ID `event-000001…`、缺失引用显式列表、工作区已导入守卫）；`list_samples`/`get_sample`/`get_event`/`workspace_report`/`channel_values`/`scatter(sample_id,x_channel,y_channel)` 返回可复验散点 `{eventId,index,x,y}`；`create_rectangle_gate`/`create_polygon_gate` 支持 `gate_id` 显式/自动 `gate-0001…`、`parent_gate_id` 子门；`update_gate`（矩形 `x_min/x_max/y_min/y_max`、多边形 `vertices`、`name`）与 `set_gate_parent` 修改定义并标记统计 stale；`refresh_statistics` 按父先子后重算成员/计数/分母/百分比；`gate_members`/`get_gate_statistics` 返回成员事件 ID 列表与统计（stale 时显式 `statistics_stale` 错误要求刷新）；`list_gates`/`gate_tree`；`undo`/`redo` 恢复门定义与缓存统计；`summary`/`to_snapshot`/`snapshot_json`/`from_snapshot` 保存/恢复工作区、样本、事件、缺失引用、门层级、成员/统计、计数器与文档版本。 |

## 关键语义

- **H01 样本导入/身份**：样本按 `sampleId + locator + SHA-256` 区分而非 basename；同名不同目录/内容的样本各自保留并分配独立事件 ID；缺失样本/引用在导入报告中单列（`sample_not_found`/`missing_reference`/`referenced_sample_missing`），不静默忽略；原始字节只读（由调用方/适配器哈希，编辑器不触碰文件）；快照重开后样本 ID/位置/散列/事件/缺失列表一致。
- **H02 图窗与筛选**：散点/通道值可复验；矩形与多边形门边界规则均为闭区间（边界/顶点属于门内）；成员以稳定事件 ID 列表返回并逐个可核对；非法几何、越界门（包围盒与样本通道范围无交集）与空门（几何内无事件）显式 PACT `ErrorResponse`（`invalid_gate_bounds`/`invalid_polygon`/`degenerate_polygon`/`self_intersecting_polygon`/`gate_out_of_bounds`/`empty_gate`），无部分修改。
- **H03 父子层级与 Q03**：子门成员 = 子门几何命中集合 ∩ 直接父门成员集合（因此恒为父集子集，逐事件 ID 可验证）；父门修改/换父后统计标记 stale，调用 `refresh_statistics()` 后父/子成员、`count`、`parentCount`、`totalCount`、`percentOfParent`（占父集比例 0..1）、`percentOfTotal`（占全集比例 0..1）同步更新且不串其它样本/分支成员。根门 `parentCount = totalCount`；百分比分母为 0 时记 0.0。Q03：事件 x=0,1,2,3,4，父门 x≥1（矩形 y 全覆盖）→ 4 个事件、子门 x≥3 且父为父门 → 2 个事件，占父集 0.5（50%）、占全集 0.4（40%）；逐事件 ID 核对；修改父门 x_min 后子集仍 ⊆ 父集且百分比更新。
- **快照/错误**：所有失败返回冻结 PACT `ErrorResponse`（`not_found/sample_not_found|event_not_found|channel_not_found|gate_not_found`、`validation_failed/*`、`invalid_command/statistics_stale|empty_undo_stack|empty_redo_stack|workspace_already_imported` 等）；快照包含样本/事件/缺失报告/门层级/成员/统计/计数器，重开后继续加门/更新与撤销统计一致。

## 未实现/未验

H04 线性/对数/双指数坐标变换、H05 模板与批处理、H06 补偿矩阵（FCS `$SPILLOVER`/`$COMP` 被解析器显式拒绝）、H07 原生工作区移动/交换、H08 多图窗布局/扩展未实现（显式 `unsupported`）；真实 FlowJo 桌面软件、原生 `.wsp` 与完整 FCS 格式未验（`unverified_external`）；FCS 仅支持 2.0/3.0 列表模式 FLOAT32/无符号 INTEGER 16/32 字节序子集（`limited_degradation`）；内部工作区清单为合成 `flowjo.workspace.v1` 非原生 WSP。未启动任何 GUI/FlowJo，未读取/修改用户真实工作区/样本/配置。
