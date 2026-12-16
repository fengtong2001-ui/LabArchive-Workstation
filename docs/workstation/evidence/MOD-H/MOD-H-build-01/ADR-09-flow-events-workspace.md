# ADR-09 FlowJo 风格事件数据工作区与只读 FCS/工作区适配器（MOD-H）

- 决策编号：ADR-09
- 日期：2026-12-17
- 关联任务：MOD-H「FlowJo 数据工作区」（工单 MOD-H-build-01；M4，role 事件数据，depends DEMO-02；scope「editors/events、格式适配器」；accept「H01–H03 及 Q03 通过，逐个比对成员身份」；resume「先用固定事件表验证父子选择」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；非真实 FlowJo 实机验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节相关场景、06–12 节、22 节 H（FlowJo）、26–30 节（Q03：事件 x=0,1,2,3,4，父 x≥1，子 x≥3 → 父 4、子 2、占父 50%、占全集 40%）；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；既有模块风格 `editors/grid/plots`、`adapters/*`、`workers/*` 端口注入与快照风格、`demo/s2` 测试/集成层编排。
- 证据根：`docs/workstation/evidence/MOD-H/MOD-H-build-01/`。

## 1. 背景与约束

1. MOD-H 需交付第一版内部可用 FlowJo 风格事件数据工作区：H01 样本导入（同名样本按身份区分、缺失引用显式单列、原件只读字节/散列不变、重开一致）；H02 合成散点上的矩形/多边形门（闭边界规则确定、返回成员事件 ID 列表并逐个比对，非法门/越界/空门显式错误）；H03 父门→子门层级（改父选区刷新后子集 ⊆ 父集逐事件 ID 验证、计数与分母/百分比同步、Q03 固定表通过、快照重开保留）；能力差异/外部未验（H04 坐标变换、H05 模板批处理、H06 补偿矩阵、H07 工作区交换、H08 布局扩展、真实 FlowJo 桌面/原生 WSP/完整 FCS）。
2. 边界：纯 Python 3.9 标准库；无 numpy/pandas/scipy/第三方依赖、无下载/安装、无网络、无 GUI/Tk/Qt；`editors/events/` 仅标准库+同目录（不互引其他编辑器/`adapters`/`workers`/`core`/`shell`/`hosts`），不读写文件系统；`adapters/flow_formats/` 仅标准库+同目录（不导入 editors/core/shell/hosts/workers/其他适配器、不写盘）；不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；不新建存储层；未提交/推送；不用 CodeBuddy。
3. 真实 FlowJo/FlowJo 桌面软件、原生 `.wsp`、完整 FCS 语法（非列表模式、补偿、ANALYSIS、多数据集等）与 H04–H08 不下载/不安装/不启动/不读取用户工作区或样本；显式 `unsupported`/`limited_degradation`/`unverified_external` 登记，不静默丢数据。

## 2. 决定

### 2.1 `adapters/flow_formats/`（只读 FCS 2.0/3.0 子集 + 合成工作区清单）

- 文件：`envelope.py`（PACT-01 1.0.0 信封）、`fcs.py`（`parse_fcs(bytes)`）、`workspace.py`（`parse_workspace_manifest`/`resolve_workspace_samples`）、`__init__.py`、`README.md`。只导入 `copy/hashlib/json/math/re/struct` 与同目录，不读写文件系统/不写盘/无 GUI/无第三方。
- **FCS 子集边界**（`parse_fcs`）：
  - 仅接受 58 字节 FCS2.0/FCS3.0 HEADER：字节 0–9 版本（strip 后必须 `FCS2.0`/`FCS3.0`），10–17 TEXT start、18–25 TEXT end、26–33 DATA start、34–41 DATA end、42–49 ANALYSIS start、50–57 ANALYSIS end（ASCII 十进制）；偏移含端点闭区间、必须落在字节长度内；ANALYSIS 段非空显式拒绝 `unsupported_capability/analysis_segment_not_supported`。
  - TEXT 段：首字节为分隔符（可打印非空白）；逐 token 解析，分隔符双写转义；UTF-8 解码；key/value 对偶数、重复键显式报错、缺尾分隔符/坏 token 显式报错；保留全部 keywords（原始键名）；必需 `$TOT/$PAR/$DATATYPE/$MODE/$BYTEORD` 与每个 `$PnN`；`$PnS`/`$PnR` 可选保留，`$PnR` 非数值记 null。
  - 数据段仅支持 `$MODE=L` 列表模式、`$DATATYPE=F`（IEEE-754 FLOAT32，`$PnB` 若在必须 32）或 `I`（无符号 16/32 位整数，必须显式 `$PnB` 且为 16 或 32）；`$BYTEORD` 接受升序 `1,2[,3,4]`（little）或降序 `N..1`（big），且字节数足够参数位宽；数据段字节长度必须精确等于 `$TOT × Σbytes`；FLOAT32 拒绝 NaN/Inf；`$BEGINDATA/$ENDDATA` 若出现必须与 HEADER 一致。整数按无符号解释（不支持有符号/混合位宽/8 位/E 等）。
  - 显式拒绝：其它版本（`unsupported_format/unsupported_fcs_version`）、非 L 模式（`unsupported_capability/unsupported_mode`）、非 F/I 数据类型（`unsupported_datatype`）、`$SPILLOVER/$COMP/$COMPENSATION`（`compensation_not_supported`）、非零 `$NEXTDATA`（`multiple_datasets_not_supported`）、ANALYSIS 段、缺参数名/位宽、不支持位宽/字节序、坏 HEADER/TEXT/长度不符、重复通道名 `validation_failed/duplicate_parameter_name`；所有失败返回 PACT `ErrorResponse`（Schema 合法），不截断/不静默丢事件。
  - 成功返回 `schema=flow.fcs.readonly.v1`、`version`、`sourceSha256`（原始输入字节 SHA-256）、`byteLength`、`parameterCount`、`eventCount`、`dataType`、`mode`、`byteOrder/endian`、`channels`、`parameters`、`events` 二维数值、全部 `keywords`、`headerOffsets`、`compensation={present:false,applied:false,supported:false}`、`analysisSegment={present:false,supported:false}`、`readOnly=true`。输入字节不被修改。
- **合成工作区清单**（`flowjo.workspace.v1`，**非原生 WSP**）：
  - 仅接受内部合成 JSON schema，`workspaceId` 必填、`name` 可选、`samples[]` 每项必填唯一 `sampleId`、`name`（可与别项同名）、唯一 `locator`、可选 64 位十六进制 `sha256`；`references[]` 可选 `{refId(唯一), sampleId? 或 locator?, purpose?}`；坏 JSON/错 schema/重复 ID/重复 locator/坏指纹/坏引用显式 `unsupported_format`/`validation_failed` ErrorResponse。
  - `resolve_workspace_samples(manifest, blobs{locator: bytes})` 纯内存只读绑定：样本身份 = `sampleId + locator + 可选 SHA-256`，**绝不按 basename**；同名不同目录/内容的样本各自解析保留；locator 缺失进入 `missing`（`{kind:"sample",sampleId,name,locator,reason:"sample_not_found",expectedSha256}`）；清单引用指向缺失样本/不存在样本进入 `missing`（`kind:"reference"`, reason `referenced_sample_missing`/`missing_reference`）；指纹不匹配 `fingerprint_mismatch/sample_fingerprint_mismatch`；已提供样本必须经 `parse_fcs` 解析成功（错误附带 `sampleId/locator`）；返回 `schema=flow.workspace.resolved.v1`、`samples[{sampleId,name,locator,sha256,bytesLength,fcs}]`、`sampleCount/resolvedCount/missingCount`、`unreferencedBlobs`、`originalHashes`、`readOnly=true`。原件只由调用方提供字节，适配器不触碰文件。

### 2.2 `editors/events/`（FlowJo 风格事件数据工作区，纯标准库无头）

- 文件：`envelope.py`、`gates.py`（几何/边界规则）、`profiles.py`（能力差异/外部未验）、`session.py`（`EventSession`）、`__init__.py`、`README.md`。只导入 `copy/hashlib/json/math` 与同目录，不读写文件/不导入适配器/无 GUI。
- **H01 样本导入与会话身份**：`EventSession.import_workspace(resolved)` 接收适配器中立结果（不经文件系统）：校验 `schema=flow.workspace.resolved.v1`、`workspaceId`、样本 `sampleId/name/locator/sha256/fcs.channels/events`、重复样本 ID/locator、有限数值事件；为每个事件按样本顺序分配稳定 ID `event-000001…`（计数器随快照恢复），构建 `event_lookup`；保存工作区元信息与 `missingReferences` 显式列表（原样保留 missing 项原因）；同一会话重复导入显式拒绝 `invalid_command/workspace_already_imported`。`list_samples`/`get_sample`/`get_event`/`workspace_report`/`channel_values` 提供身份、缺失报告与逐事件数据；`scatter(sample_id, x_channel, y_channel)` 返回可复验散点 `{eventId,index,x,y}`。快照 `events.session.v1` 保存样本/事件/缺失引用/门层级/成员/统计/计数器，`from_snapshot` 恢复并重建事件索引，重开后身份/缺失报告/数据/成员一致。
- **H02 图窗与筛选（闭边界）**：
  - 事件散点为合成 FCS 的通道值（不修改数据）；矩形门 `create_rectangle_gate(sample_id, x_min,x_max,y_min,y_max, x_channel="x", y_channel="y", ...)` 要求四个有限数且 min<max，闭区间 `x_min <= x <= x_max` 且 `y_min <= y <= y_max`（边界/角点包含）。
  - 多边形门 `create_polygon_gate(sample_id, vertices, ...)`：顶点为有限 `[x,y]`；允许首尾闭合重复点自动去掉；至少 3 个不同点；拒绝重复相邻顶点、零面积（`degenerate_polygon`）、自交（`self_intersecting_polygon`，非相邻边相交/重叠检测）；点包含测试先判边/顶点在上（`point_on_segment` 容差 1e-12）再射线法，**边界与顶点包含**（`boundaryRule="inclusive"`）。
  - 门 ID 自动 `gate-0001…`（失败不消耗计数器）/显式唯一；门定义保存 `gateId/sampleId/kind/name/xChannel/yChannel/parentGateId/parameters/boundaryRule`。创建门时验证通道存在且 x≠y、样本 bbox 与门 bbox 无交集→`validation_failed/gate_out_of_bounds`、门几何命中样本事件为空→`validation_failed/empty_gate`，失败时不修改状态（无部分门/无 burned gate ID），返回 PACT ErrorResponse。
  - `gate_members(gate_id)`/`get_gate_statistics(gate_id)` 返回稳定事件 ID 列表、计数与缓存统计（stale 时显式 `invalid_command/statistics_stale` 要求 `refresh_statistics()`）；`list_gates`/`gate_tree` 提供定义与树结构。
- **H03 父子层级与统计**：
  - `parent_gate_id` 仅允许同样本已存在父门；`set_gate_parent` 可重设父门并做同一样本/环检测（沿父链遇自身 → `validation_failed/cycle_detected`）。子门成员按父先子后顺序计算：`base_members(子门几何) ∩ parent_members`，保持样本事件顺序，因此恒为父集子集；根门成员=几何命中。统计字段：`count`/`memberCount`、`parentCount`（父门成员数；根门为样本总事件数）、`totalCount`（样本总事件数）、`percentOfParent = count/parentCount`、`percentOfTotal = count/totalCount`（比值 0..1；分母为 0 时 0.0）、`parentGateId`、`gateKind/gateName/boundaryRule`。
  - `update_gate` 可修改矩形 `x_min/x_max/y_min/y_max`、多边形 `vertices`、`name`（拒绝改 kind/通道/父门等未知/受保护属性；新几何仍须有限合法、不自交、与样本 bbox 有交集且基础几何非空）；`set_gate_parent` 改变层级；两者成功后 `statisticsStale=True`，旧缓存不再冒充当前（查询返回 `statistics_stale` 错误），`refresh_statistics()` 重算全部门（父先子后）并更新成员/计数/分母/百分比，返回统计与成员映射；`update_gate`/`set_gate_parent`/创建门进入模型 undo/redo（恢复定义/缓存统计/stale 标志），`refresh_statistics` 只重算并递增版本；不影响其他样本/其他分支门成员或事件数据。
  - **Q03**：固定合成事件表 `(x,y) = (0,0),(1,1),(2,1),(3,2),(4,0)`（x=0,1,2,3,4），父矩形门 x∈[1,4]、y∈[-1,3] → 4 个成员 `event-000002..000005`；子矩形门 x∈[3,4]、y∈[-1,3] 且父为父门 → 几何命中 `event-000004,event-000005` 均在父内 → 2 个成员、`percentOfParent=0.5`（50%）、`percentOfTotal=0.4`（40%）；根门 `percentOfTotal=0.8`（parentCount=totalCount=5，根门 percentOfParent=0.8）。测试逐事件 ID 验证子集。父门改 `x_min=2` 后刷新：父 3（`event-000003..5`）、子 2（`event-000004..5`）、占父 2/3、占全集 0.4，子集保持、其它分支门成员/统计逐字段不变；undo 恢复父 4/子 2/0.5，redo 后 stale 再刷新结果一致；父门改 x∈[4,5]：父 1/子 1（占父 1.0、占全集 0.2）。环路/缺父/越界/空门/非法属性/未知门错误返回 PACT ErrorResponse 且状态快照不变；快照重开（去 sessionId 一致）保留层级/成员/统计/缺失报告/散点/身份，重开后新门 `gate-0004` 与撤销/重做可继续。
- **错误信封/边界**：全部失败为冻结 PACT `ErrorResponse`（`not_found/sample_not_found|event_not_found|channel_not_found|gate_not_found`、`validation_failed/invalid_gate_bounds|invalid_polygon|degenerate_polygon|self_intersecting_polygon|invalid_gate_channels|channel_not_found|gate_out_of_bounds|empty_gate|invalid_gate_property|gate_not_found|parent_gate_not_found|parent_sample_mismatch|cycle_detected`、`invalid_command/statistics_stale|empty_undo_stack|empty_redo_stack|workspace_already_imported` 等）。

### 2.3 能力差异与外部未验（`editors/events/profiles.py`）

- 内部参考配置 `flowjo-style`（`referenceKind=internal-reference-profile`；明确不是真实 FlowJo 验收）；边界规则 `inclusive`；事件 ID 方案 `event-000001…` 稳定；门 ID `gate-0001…`；统计分母声明 `parentCount`/`totalCount`。
- 能力差异 10 项：`supported=3`（H01 样本导入/身份/缺失引用、H02 散点与矩形/多边形闭边界门、H03 父子层级/同步统计）；`limited_degradation=1`（FCS 2.0/3.0 只读列表模式 FLOAT32/无符号 INTEGER 16/32 子集与合成 `flowjo.workspace.v1` 清单，不含补偿/ANALYSIS/多数据集/原生 WSP）；`unsupported=5`（H04 线性/对数/双指数坐标变换、H05 模板与批处理、H06 补偿矩阵/通道顺序、H07 原生工作区移动交换/重连、H08 多图窗布局与固定扩展）；`unverified_external=1`（真实 FlowJo 桌面与原生 `.wsp` 交换）。
- `unverified_external_report()`：`verified=false`；策略不启动 FlowJo/Origin/Office/GUI、不下载/安装、不读写用户 FlowJo 工作区/样本/配置、原生 `.wsp` 与完整 FCS 未支持；列出未验特性与补验条件（主人批准隔离环境/离线原生夹具另证）。

## 3. 影响对象、兼容、限制与回退

- 新增：`editors/events/`（`__init__.py`、`envelope.py`、`gates.py`、`profiles.py`、`session.py`、`README.md`）；`adapters/flow_formats/`（`__init__.py`、`envelope.py`、`fcs.py`、`workspace.py`、`README.md`）；`tests/events/`（`run_tests.py` 仅标准库薄入口、`README.md`）；`tools/events/run_events_tests.py`（22 断言：B01–B07、F01–F03、H01_01–02、H02_01–03、Q03_01、H03_01–04、C01–C02）；`docs/workstation/evidence/MOD-H/MOD-H-build-01/`（14 文件含 ADR-09、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（MOD-H 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；prestate 1282 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 已知限制：FCS 仅只读子集（不解析/写回真实 FlowJo WSP 或完整 FCS；补偿/ANALYSIS/非列表模式/多数据集/其它数据类型显式拒绝）；工作区清单为内部合成 schema `flowjo.workspace.v1`；事件值只读，无编辑事件/坐标变换/补偿/批量模板；门仅二维矩形/多边形、单样本；`statisticsStale` 时旧缓存不冒充当前（要求 `refresh_statistics()`）；模型 undo/redo 仅恢复门定义/缓存统计，不撤销样本导入；refresh 递增版本但不进 undo 栈；空门错误以门基础几何命中样本事件为空判定（父选择导致子门 0 成员可显式统计为 0，不伪报错误）；百分比以 0..1 比值存储（0.5=50%，0.4=40%）。
- 未验：真实 FlowJo 桌面软件、原生 `.wsp` 读写/往返、完整 FCS 2.0/3.0/3.1 格式、补偿矩阵、坐标变换、模板批处理、工作区交换、布局扩展、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动任何 GUI/FlowJo，未读取/写入用户真实工作区/样本/配置。
- 回退：删除新增 `editors/events/`、`adapters/flow_formats/`、`tests/events/`、`tools/events/`、`docs/workstation/evidence/MOD-H/`；把 `tasks.json` MOD-H 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先用固定事件表验证父子选择」），删除 HANDOFF 顶部 MOD-H 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
