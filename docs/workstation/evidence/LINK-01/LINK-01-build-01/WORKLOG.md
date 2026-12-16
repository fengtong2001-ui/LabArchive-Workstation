# LINK-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：LINK-01 对象关系与重算（依赖 STORE-01 已 DONE；接手时 `current=LINK-01`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `core/links/`、`tests/links/` 与本证据目录 `docs/workstation/evidence/LINK-01/LINK-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未改正式应用源码、旧证据、夹具、校验器、冻结的 `contracts/`、`core/project/`、`shell/`、`hosts/`、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/未安装依赖；未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. STORE-01 已由肥鱼复核置 DONE（reviewer「肥鱼独立复跑 tests/store/run_tests.py：新 workdir/out-dir exit 0，27 PASS / 0 FAIL；边界、冻结契约与 shell/hosts 核对通过」），`current` 切到 LINK-01 后置 ACTIVE（owner 我，工单 LINK-01-build-01），`check.py --sync` 退出 0。
2. 读任务卡（scope `core/links/`；accept「四种粘贴、依赖环、延迟结果和冻结语义用 T02、T03 回放通过」；resume「先用纯内存三节点图验证单次修改」）、PLAN 第 04/07/08/11/12/27（T02/T03）/29/30 节、PACT-01 `contracts/` 1.0.0 与 STORE-01 API/边界。
3. 设计纯内存 `LinkGraph` + `LinkEngine`：不依赖 `core.project`、shell/hosts、os/pathlib/UI/网络/引擎（只标准库 `copy/dataclasses/typing/hashlib/json`）；输出/错误/事件/RunResult 按冻结 `contracts/` Schema 校验；四种粘贴语义、reference 单向下游 stale 传播、shared 权威数据集+版本检查、frozen 固定值+显式升级审计、环检测返回具体路径、失效/外部变更需显式重绑、延迟结果按完整输入版本向量判定且过期只进历史、事件按 eventId 去重与 seq 缺口检测。

## 2. 实现内容

- `core/links/envelope.py`：PACT-01 1.0.0 `ok`/`error_response`、canonical JSON、SHA-256；错误码复用冻结目录（cycle_detected、ref_invalidated、frozen_target、read_only、version_conflict 等），`reason`/`details` 附加。
- `core/links/graph.py`：
  - `Node`/`LinkGraph`：节点含 value/kind/asset_id/selector/version/stale/frozen/frozen_from/display/shared_dataset/invalidated/origin/history/compute_count/last_applied_run_id；`object_ref` 生成 PACT 合法 ObjectRef；`topological_order` 基于 reference 边。
  - `add_link`：模式 `reference`/`shared`/`frozen`；`_path` 查找 target→source 既有路径，成环或自环返回 `cycle_detected` + `details.path`（不增边不改状态）；frozen 捕获源值与 `frozen_from`（sourceVersion/valueHash/provenance）；shared 创建/复用 `ds-N` 权威数据集、维护 `views` 并同步版本；生成 PACT 合法 Link（含 policy）。
  - `paste`：四种模式——copy 独立节点无链接（origin 记录、linkId=None）；reference 新建节点+reference 链接；shared 新建视图加入共享数据集；frozen 新建冻结快照。`remove_link` 支持解除边。
  - `set_display`：只改 display 不碰数据/版本；`write`：冻结拒绝 `frozen_target`、失效拒绝 `ref_invalidated`、reference 目标写值拒绝 `read_only/reference_read_only`、shared 要求 `expected_version`（不符 `version_conflict` recoverable + compare/reload/saveAs，成功同步所有视图并标下游 stale）、普通节点乐观版本检查+标下游 stale；`apply_derived_result` 更新派生节点版本/清 stale/计次。
  - `invalidate`/`mark_ambiguous`/`report_external_change`：标记 invalidated（保留最后可信值/版本，冻结节点不传播/不受外部变更失效）；`rebind`：显式重选清除失效、记录审计、下游 stale 待算；`upgrade_frozen`：仅源有效时显式升级并记录 `frozen_upgrade` 审计；`resolve` 读取或返回 `ref_invalidated` + compare/reload/reselect；`ancestors`/`upstream_versions` 计算完整上游版本向量（字符串 `v{n}`）。
- `core/links/engine.py`：`LinkEngine` 封装图并发送 PACT 兼容事件（DatasetChanged/LinkChanged/RunCompleted/RunStale/RevisionCommitted）；`begin_recompute` 生成 `run-NNNN` 任务绑定 `inputVersions`、`paramsDigest`、`engine`、`seed`；`submit_result` 处理重复（同 run/result_id → `duplicateIgnored` 无写入无事件）、冻结/失效/输入版本过期（`status=stale, applied=false, historyOnly=true`，追加节点/引擎历史并发 RunStale）、最新合法结果（应用、递增版本、清 stale、下游 stale、发 RunCompleted、输出与状态通过 RunResult Schema）；`node_state` 查询；`EventReplayer` 去重与缺口检测。
- `tests/links/run_tests.py`：L0x 边界 5、G0x 三节点图单次修改 7、P01–P04 四种粘贴 4、T02 4、T03 5，共 25 条断言；用冻结 `tests/contracts/schema_validator.py` 校验 Link、Event、RunResult、ErrorResponse。

## 3. 自测失败与修正（均测试侧修正）

1. 首次运行前语法错误：T02 测试 `begin_recompute("analysis", params={"test": "ttest_independent")` 缺右花括号；修正测试代码。
2. T02 主断言首轮失败：测试把迟到结果之后的历史长度提前记录（`hist_after_late=19`）却与字段过期结果后的最终长度 20 比较；修正为在字段过期结果后再记录并断言 20，同时更新去重断言。
3. T02 主断言二轮失败：`len(events)==events_after_latest` 在字段任务事件发生前取值、却与最终 47 条比较；修正为比较「重复提交前后无新增事件/历史」，并将最终事件数合规性由事件 Schema/重放检查覆盖。
4. G07 复查时补充冻结初始值断言（源更新并重算后、升级前冻结快照仍为旧值且版本未变），运行通过。
5. 核心 `core/links/` 实现未因上述修正改动；最终 25/25。

## 4. 最终验证结果

命令（仓库根）：`python3 tests/links/run_tests.py --out-dir <fresh>`，退出 0，**25 PASS / 0 FAIL**。

- **L0x（5）**：契约 1.0.0；`core/links` 仅标准库纯内存导入（0 违规、不导入 `core.project`/shell/hosts/os/pathlib）；无 GUI 启动标识；冻结 `contracts/`+`tests/contracts/` 56 文件散列 0 差异；`core/project`+`shell`+`hosts` 17 文件 0 差异。
- **G0x（7）**：三节点+未关联节点建图，Link/ObjectRef 链 Schema 合法、拓扑顺序 `source<analysis<field`；单次修改仅 `["analysis","field"]` stale、未关联不变、DatasetChanged Schema 合法；display-only 与 `read_only/reference_read_only`；analysis 重算输入版本 `{source:v2}` 应用为 v2、field 仍 stale；field 重算输入向量 `{analysis:v2, source:v2}` 应用、display 保留、other 不变；冻结快照旧值/版本保持（升级前验证）、写入/重算拒绝 `frozen_target`、显式升级 v2 + 审计（`fromSourceVersion=2,toSourceVersion=3`）+ RevisionCommitted Schema 合法。
- **P01–P04（4）**：copy 无 link/双向隔离；reference 单向/display-only/源变 stale/重算应用且不改源；shared `ds-1` 视图 `["share1","src"]`、过期写 `version_conflict` 三路径、正确版本写入后版本 4/5 双视图同步且引用下游 stale、copy 不变；frozen 不传播、值不变、写拒绝、显式升级审计（`fromSourceVersion=5,toSourceVersion=6`）。
- **T02（4）**：20 次源修改（source v21），每次仅 `["analysis","field"]` stale；18 个旧结果先返回全部 stale 且当前值/版本不变；最新 job20 应用（analysis v2，`pValue=1.02,b4=23`），旧 job18 迟到仍 stale 不覆盖；重复提交结果 `duplicateIgnored=true` 无新事件/版本/历史；字段旧任务 stale、新任务应用 `P = 1.020000`（field v2）；47 条事件 Schema 合法、seq 连续，EventReplayer 首轮 47 全收、重放 47 全去重、丢事件检缺口 `needs_snapshot=true`；未关联 `other_derived` 版本 2/计算次数 1/历史空不变；总 applied=3（other_derived/analysis/field）、stale=20、duplicate=2。
- **T03（5）**：环路径 `["C","A","B","C"]`、自环 `["A","A"]`、不增边不改状态，C→D 可加、删边后 C→A 可加；删列失效链 `["analysis","field"]`、最后可信值/冻结快照保留、resolve/begin_recompute 返回 `ref_invalidated` 三路径、在途 stale、冻结升级拒绝；显式重绑审计 seq1、清除失效、下游 stale，重算恢复且 display 保留；歧义候选 `["Raw!C2:C4","Raw!C2:D4"]` 且需显式重选；外部变更冲突旧/新指纹与 `G1-renamed.xlsx`、`overwritten=false`、受影响 `["analysis","field","source"]`、冻结仍可读、迟到结果 stale。

## 5. 未验与边界

- 纯内存图：不连接 `core/project/` 持久化存储/版本恢复；未实现跨进程关系图持久化；未实现正式 `Link` 端口服务。
- T02 使用确定性 mock 解析函数（`mock_p`/文本字段）验证版本与乱序语义，不构成统计计算验收；真实科研数值以 REF-01 独立基准为准。
- 未验证真实编辑器/UI/Office 引擎、大规模图性能、并发线程安全（本卡单线程回放）、冻结跨重启恢复；不修改冻结 `contracts/` 或既有模块行为。

## 6. 交接与回退

- `tasks.json`：LINK-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 LINK-01-build-01，2026-12-16）」），登记本目录 11 个证据文件；`current` 保持 LINK-01；未置 DONE。
- 下一步：独立复核按 `tests/links/README.md` 在全新 `--out-dir` 复跑 `python3 tests/links/run_tests.py`（预期 25 PASS / 0 FAIL，exit 0），抽查 03/04/05/06 证据，核对冻结 `contracts/` 56 文件与既有 17 文件未变；通过后置 DONE 解锁 ARCH-01/QA-01（QA-01 还需 SHELL-01、ARCH-01、LINK-01 均 DONE）。
- 回退：删除新增 `core/links/`、`tests/links/` 与 `docs/workstation/evidence/LINK-01/LINK-01-build-01/`；把 `tasks.json` 中 LINK-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用/旧证据/夹具/契约/core/project/shell/hosts 未改。
