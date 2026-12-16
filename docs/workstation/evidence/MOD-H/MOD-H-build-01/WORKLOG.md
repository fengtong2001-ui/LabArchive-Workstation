# MOD-H-build-01 施工记录（WORKLOG）

- 日期：2026-12-17（接手 prestate 2026-12-16 23:54 +08）
- 任务：MOD-H「FlowJo 数据工作区」（M4，role 事件数据，depends DEMO-02；scope「editors/events、格式适配器」；accept「H01–H03 及 Q03 通过，逐个比对成员身份」；resume「先用固定事件表验证父子选择」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-H-build-01）
- 接手：核对 MOD-E 复核 DONE、current=MOD-H、34 tasks、DONE 24/34；记录 `00-pre-state.json`（1282 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、参考夹具 7 文件散列、新目录起始不存在）；MOD-H 置 ACTIVE（owner 我），current 保持 MOD-H；`check.py --sync` 与 check 0。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04 节相关场景、06–12、22 节 H（FlowJo）、26–30 节（Q03 数值基准）；核对 PACT-01 `contracts/` 1.0.0、ARCH-01（editors/adapters 仅 contracts+$self、无其他层/文件/GUI/网络/第三方依赖）；查看既有模块风格（`editors/grid/plots`、`adapters/*`、`workers/*`、`demo/s2` 测试编排）。
2. 写 `docs/workstation/evidence/MOD-H/MOD-H-build-01/ADR-09-flow-events-workspace.md`：决定只读 FCS 2.0/3.0 子集 + 内部合成 `flowjo.workspace.v1`（明确非原生 WSP）与 `EventSession` 事件工作区；闭边界矩形/多边形门；父子门层级与 stale/refresh 统计；Q03；有限降级/未验/回退。
3. 新增 `adapters/flow_formats/`（纯标准库 `copy/hashlib/json/math/re/struct`+同目录）：
   - `envelope.py`：PACT-01 1.0.0 信封。
   - `fcs.py` `parse_fcs(bytes)`：58 字节 HEADER（版本必须 FCS2.0/FCS3.0，TEXT/DATA/ANALYSIS 十进制偏移）、TEXT 分隔符与双写转义/UTF-8/重复键检测/全部 keywords 保留、必需 `$TOT/$PAR/$DATATYPE/$MODE/$BYTEORD/$PnN`；仅 L 列表模式，FLOAT32 或 16/32 位无符号 INTEGER（逐参数 `$PnB`），升序小端/降序大端 `$BYTEORD`；严格数据长度 `$TOT×Σbytes`、拒绝 NaN/Inf；显式拒绝 ANALYSIS 段、`$SPILLOVER/$COMP/$COMPENSATION`、非零 `$NEXTDATA`、其它版本/模式/数据类型/位宽/字节序、坏 HEADER/TEXT/长度/重复参数名，全部 PACT ErrorResponse；成功返回 `flow.fcs.readonly.v1`（读只读、sourceSha256/byteLength/parameters/channels/events/keywords/compensation.supported=false/analysisSegment.supported=false）。
   - `workspace.py`：`parse_workspace_manifest` 校验内部 `flowjo.workspace.v1`（workspaceId/name/samples[{sampleId 唯一,name,locator 唯一,sha256?}]/references[{refId 唯一,sampleId?/locator?}]）；`resolve_workspace_samples(manifest, blobs{locator:bytes})` 纯内存只读绑定：样本身份按 `sampleId+locator+可选 SHA-256`（绝不按 basename）、缺失样本单列 `sample_not_found`、引用缺失 `referenced_sample_missing`/`missing_reference`、指纹不匹配 `fingerprint_mismatch/sample_fingerprint_mismatch`、已提供样本调用 `parse_fcs` 并附带 sampleId/locator 错误上下文；返回 `flow.workspace.resolved.v1`、`samples`、`missing`、`originalHashes`、`unreferencedBlobs`、`readOnly=true`，不读写文件。
   - `__init__.py`、`README.md`。
4. 新增 `editors/events/`（纯标准库 `copy/hashlib/json/math`+同目录，不导入其他层）：
   - `envelope.py`、`gates.py`（`normalize_rectangle` min<max，`normalize_polygon` 顶点有限/至少 3 个不同点/拒绝重复相邻顶点/先自交检测后零面积检测/`degenerate_polygon`/`self_intersecting_polygon`，`point_in_rectangle`/`point_in_polygon` 闭边界含边/顶点，`bbox_overlap`/`gate_bbox`，`BOUNDARY_RULE="inclusive"`）。
   - `profiles.py`：`flowjo-style` 内部参考配置、边界规则/ID 方案/百分比分母、10 项能力差异（supported=3 H01/H02/H03、limited_degradation=1 FCS 只读子集+合成清单、unsupported=5 H04 坐标变换/H05 模板批处理/H06 补偿矩阵/H07 工作区移动交换/H08 布局扩展、unverified_external=1 真实 FlowJo 桌面/原生 WSP）、`unverified_external_report()` verified=false。
   - `session.py` `EventSession`（schema `events.session.v1`）：`import_workspace` 导入 resolved 校验样本/通道/事件/缺失列表，分配稳定事件 ID `event-000001…` 并构建事件索引，重复导入显式拒绝；`list_samples`/`get_sample`/`get_event`/`workspace_report`/`channel_values`/`scatter`；`create_rectangle_gate`/`create_polygon_gate`（ID 校验后分配避免失败烧号、父门同一样本校验、几何/通道/bbox/非空校验，闭边界成员）；`update_gate`/`set_gate_parent`（属性/几何/环路校验，更新后 `statisticsStale=True`，不冒充当前统计）；`refresh_statistics`（父先子后计算：子成员=子几何∩父成员、计数、parentCount/totalCount、percentOfParent/percentOfTotal 比值 0..1）；`gate_members`/`get_gate_statistics`（stale 时显式 `statistics_stale` 错误）、`list_gates`/`gate_tree`；`undo`/`redo` 恢复门定义/缓存统计/stale；`summary`/`to_snapshot`/`snapshot_json`/`from_snapshot` 恢复样本/事件/缺失报告/门层级/成员/统计/计数器/版本并重建事件索引。
   - `__init__.py`、`README.md`。
5. 新增 `tests/events/run_tests.py` 薄入口（仅 `__future__/os/subprocess/sys/pathlib`，无第一方导入）+ `tests/events/README.md`；`tools/events/run_events_tests.py` 22 断言（B01–B07、F01–F03、H01_01–02、H02_01–03、Q03_01、H03_01–04、C01–C02）：纯标准库合成 FCS 字节生成器（HEADER/TEXT/PLAINT DATA，FLOAT32/INTEGER16/32，大小端）在 workdir 生成同名样本文件；真实 workdir 文件字节/散列前后核对；逐事件 ID Q03 成员核对；11 类门错误与 9 类 FCS 错误、工作区错误；计数/分母/百分比/撤销重做/快照重开。
6. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；未下载/安装依赖；未启动 GUI/FlowJo/Tk/Qt；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **`EventSession.gate_members` 属性/方法同名冲突**：初版同时定义内部缓存 `self.gate_members = {}` 和公开方法 `def gate_members(self, gate_id)`，实例属性遮蔽方法，B07 调用 `s.gate_members("gate-missing")` 报 `TypeError: 'dict' object is not callable`。将内部缓存统一改名为 `gate_member_map`（快照键 `gateMembers` 保留），方法签名/返回不变；全部调用恢复，22 条断言正常执行。
2. **H01_02 重开对象响应对 `sessionId` 差异误报**：`re_sc1 == sc1` / `re_ev == ev_last` 比较完整响应字典，重开会话按新 `sessionId` 构造导致不等（数据本身一致）。改为逐字段比较 `points`/`values`/`sampleId`/`byChannel` 与 snapshot 去 `sessionId` 全量比对，未放宽数据/身份断言。
3. **H02_01 复现查询在创建门之后导致版本号差异误报**：初版在创建矩形/多边形门（使 `documentVersion` 递增）后再调用 `scatter` 与先前响应整字典比较，因 `documentVersion` 不同误报；改为在创建门前先捕获 `scatter_repeat` 进行同版本一致性比较（内容断言不变）。
4. **H02_03 对称蝴蝶结多边形被报 `degenerate_polygon` 而非 `self_intersecting_polygon`**：`normalize_polygon` 初版先判零面积再判自交，对称自交四边形有向面积恰为 0，返回了退化错误。调整为先检测非相邻边相交（自交）再检测零面积；蝴蝶结正确返回 `self_intersecting_polygon`，共线三点仍 `degenerate_polygon`，未放宽非法门检查。
5. **H03_03 父门更新区间不合法**：初版测试 `update_gate(parent, x_min=4)` 使父门保持 `x_max=4`，`x_min==x_max` 被 `normalize_rectangle` 正确拒绝（min 必须 < max）；修正测试为 `x_min=4, x_max=5`（命中 x=4 的事件，父 1/子 1，占父 1.0/全集 0.2），几何校验未放宽。
6. **H03_04 重开后继续加门后再比较快照误报**：初版在 `from_snapshot` 后又创建 `gate-0004`/undo/redo 才把 `reopened.to_snapshot()` 与重开前快照比较，导致 `snapshotReopenEqual=False`。改为在 `from_snapshot` 后、继续编辑前立即捕获 `reopen_snapshot_before_continue`；另 `re_members_p == p4` 整响应比较受 `sessionId` 差异影响，改为比较 `memberIds`/`count`/`statistics`；层级/成员/统计/计数器/继续编辑断言完整保留。
7. **F01 测试夹具重复 `$P1S` 键**：合成 FCS 构造器同时由 `labels` 与 `extra_keywords` 写入 `$P1S`，被解析器按设计以重复关键字拒绝；移除重复 extra 键并断言保留 `$P1S="X label"`（重复键拒绝行为未改）。
8. **门自动 ID 分配顺序预防**：实现中把 `_make_gate` 自动 `gate-0001` 分配移到全部几何/通道/越界/空门校验成功之后（与 MOD-E 同类问题），H02_03 断言 11 类非法门后首个合法门为 `gate-0001`、状态快照逐字段不变。
9. **README 断言计数**：初版测试 README 写 23 条，实际为 22 条（B7+F3+H01 2+H02 3+Q03 1+H03 4+C2=22），按最终套件输出修正计数。

修正后 `tests/events`：**22 PASS / 0 FAIL**，exit 0；A/B 新临时目录去 `ranAt` 后 02–07 JSON 一致；场景 JSON 输出 03–07。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/events/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-H pass=22 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/m1/run_m1.py`：exit 0，6/6、215 断言。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0 均 exit 0（代码/既有断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（222 文件/127 py/1 JS-TS、555 imports、154 解析边；layers adapters=33, contracts=51, core=11, editors=53, hosts=10, shell=7, tests=47, workers=10）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current MOD-H`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1282 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/FlowJo/Origin/Office/WPS/Java 残留进程。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-events-tests.json/.txt`、`03-h01-sample-import.json`、`04-h02-gates.json`、`05-h03-q03-hierarchy.json`、`06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-09-flow-events-workspace.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实 FlowJo 桌面软件重开、原生 `.wsp` 读写/往返、完整 FCS 2.0/3.0/3.1（非列表模式/补偿矩阵/ANALYSIS 段/多数据集/其它数据类型/有符号/8 位/混合位宽/大文件流式）、H04 线性/对数/双指数坐标变换、H05 模板与批处理、H06 补偿矩阵、H07 工作区移动/交换/重连、H08 多图窗布局与扩展、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）均未验；未下载/安装/启动 FlowJo 或任何 GUI，未读取/写入用户真实工作区/样本/配置。
- FCS 只读子集（2.0/3.0 L 模式 FLOAT32/无符号 INTEGER 16/32 大小端；保留 keywords；显式拒绝 ANALYSIS/$SPILLOVER/$COMP/$NEXTDATA/其它版本/模式/类型/位宽/字节序/坏格式）；工作区清单为内部合成 `flowjo.workspace.v1` 非原生 WSP；缺失引用单列但无原生 WSP 引用解析；不修改/写回任何 FCS/WSP。
- 快照 JSON 由调用方/既有 STORE 保存（不新建存储层）；模型 undo/redo 仅恢复门定义/缓存统计/stale，不撤销样本导入；`refresh_statistics` 重算并递增版本但不入 undo 栈；统计 stale 时 `gate_members`/`get_gate_statistics` 显式 `invalid_command/statistics_stale` 要求刷新；空门错误按门基础几何命中样本事件为空判定；百分比字段为 0..1 比值（0.5=50%，0.4=40%）。

## 5. 交接与回退

- `tasks.json`：MOD-H 置 REVIEW（owner 我，工单 MOD-H-build-01，evidence 14 项，reviewer 空，current 保持 MOD-H），不置 DONE；既有 DONE 未改。
- 复核：全新临时目录串行运行 `tests/events/run_tests.py`（预期 22/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、既有回归 document/grid/slides/image/wps/references/plots/demo01/demo02、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-09、README/WORKLOG；确认无残留进程/外部依赖/GUI/FlowJo 且受保护文件/参考夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/events/`、`adapters/flow_formats/`、`tests/events/`、`tools/events/`、`docs/workstation/evidence/MOD-H/`；恢复 `tasks.json` MOD-H 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先用固定事件表验证父子选择」），删除 HANDOFF 顶部 MOD-H 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
