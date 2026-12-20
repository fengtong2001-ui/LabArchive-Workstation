# core/links/ — 对象关系、四种粘贴与重算隔离（LINK-01）

第一版纯内存对象关系图与重算边界实现（仅 Python 3.9 标准库；不导入 `core/project/`、`shell/`、`hosts/`、UI、网络或办公引擎；不修改冻结 `contracts/`）。所有状态在内存中；测试不写仓库文件、不启动 GUI。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容结果/错误信封（`ok` / `error_response`）、canonical JSON 与 SHA-256。复用冻结错误码（`cycle_detected`、`ref_invalidated`、`frozen_target`、`read_only`、`version_conflict`、`invalid_request` 等）与统一错误字段；`reason`/`details` 附加说明。 |
| `graph.py` | `Node` 与 `LinkGraph`：节点/链接（`reference`/`shared`/`frozen`）、PACT 兼容 `ObjectRef`/`Link` 结构、拓扑排序、**环检测带具体路径**、四种粘贴、展示属性编辑、共享数据集版本化写入、失效传播、外部变更冲突、显式重新绑定审计、冻结快照与显式升级审计。 |
| `engine.py` | `LinkEngine`：在图上发出 PACT 兼容事件（`DatasetChanged` / `LinkChanged` / `RunCompleted` / `RunStale` / `RevisionCommitted`，带 `eventId`/`seq`/`sessionId`）；`begin_recompute` 生成绑定完整输入版本向量的任务；`submit_result` 做乱序/延迟结果判定（最新合法结果才应用，其余进历史缓存并返回 `status="stale"`、`applied=false`、`historyOnly=true`；重复结果/事件幂等忽略不重复写入）；`EventReplayer` 按 `eventId` 去重、按 `seq` 检缺口（缺口置 `needs_snapshot`）。 |

## 四种粘贴（PLAN 第 07 节）

```python
eng = LinkEngine("session")
eng.add_node("src", {"B": [1,2,3]}, asset_id="asset:G1:main", selector={...})
eng.paste("src", "copy", new_id="copy1")       # 普通复制：独立副本，无链接，双向编辑隔离
eng.paste("src", "reference", new_id="ref1")   # 动态引用：单向读取；目标只可改 display；源变则 stale
eng.paste("src", "shared", new_id="share1")    # 共享编辑：同一权威数据集；写入须 expectedVersion
eng.paste("src", "frozen", new_id="frozen1")   # 冻结快照：固定值+来源版本；源变不变；写/recompute 拒绝
```

- `copy`：`linkId=None`、`independent=true`，源/副本任一修改都不影响另一方；普通复制不产生 Link。
- `reference`：`add_link(source,target,mode="reference")`；目标写入值返回 `read_only`/`reason=reference_read_only`；`set_display(node,key,value)` 只改展示属性；源修改把下游标记 `stale=true` 并保留最后可信值直到显式重算应用有效结果。
- `shared`：创建 `ds-N` 权威数据集，源与目标加入 `views`；`write(view, value, expected_version=当前版本)` 才允许，版本不符返回 `version_conflict`（`recoverable=true`、`actions=["compare","reload","saveAs"]`）；成功后所有视图值与版本同步，引用该数据集的 reference 下游标记 stale；普通复制副本不受影响。
- `frozen`：目标 `frozen=true`，`frozen_from` 记录 `sourceId/sourceVersion/valueHash/provenance`；源修改与失效不传入冻结节点；写冻结节点或对其 `begin_recompute` 返回 `frozen_target`；只有 `upgrade_frozen(snapshot_id, requested_by, reason)` 在源有效时显式升级，更新值/来源版本并追加审计记录。

## 依赖图、环与失效

- `add_link(source, target, mode)`：若存在从 target 回到 source 的既有路径或自环，返回 `cycle_detected`（`details.path` 为 `[source, ..., source]` 具体环路径、`recoverable=false`、`actions=["none"]`），**不添加边、不改任何节点状态**；拓扑顺序仅在 reference 边子图上计算。
- `invalidate(node, reason, details, candidates)` / `mark_ambiguous(node, candidates)`：标记节点与 reference 下游 `invalidated`（保留最后可信值/版本，停止继续穿过冻结节点）；`resolve`、`write`、`begin_recompute` 均返回 `ref_invalidated`（`recoverable=true`、`actions=["compare","reload","reselect"]`），在途/迟到结果只能进历史不能覆盖；`rebind(node, new_selector, new_object_id, new_asset_id, new_fingerprint, note)` 进行显式重新选择，清除失效、记录审计并把下游标为 stale 待重新计算（不会自动重连或覆盖）。
- `report_external_change(asset_id, new_fingerprint, locator, old_fingerprint)`：把该 asset 的非冻结节点及下游标记 `external_change` 失效，返回冲突新旧指纹/路径（`overwritten=false`），冻结快照仍可读取；需显式 `rebind` 才能恢复。
- 事件：每次写/建链/失效/重绑/冻结升级/重算应用或过期都追加带单调 `seq` 的 PACT Event；`EventReplayer` 去重并检缺口。

## 延迟结果与版本隔离（T02）

- `begin_recompute(node, params, engine_name, seed)`：返回 `runId`（`run-0001`…）、`inputVersions`（节点全部 reference 上游祖先的完整版本向量，如 `{"analysis":"v2","source":"v2"}`）、`paramsDigest`、`engine`。节点失效/冻结/无上游时分别返回 `ref_invalidated`/`frozen_target`/`invalid_request`。
- `submit_result(runId, value, result_id=None)`：返回 PACT 兼容 `RunResult`（成功/过期均通过 `contracts/` Schema 校验）。
  - 结果输入版本向量 == 当前上游版本向量且节点有效：`status="succeeded"`、`applied=true`，更新值/递增版本/清 stale，发出 `RunCompleted`；
  - 否则（被后续修改/失效/冻结超越）：`status="stale"`、`applied=false`、`historyOnly=true`，写入节点与引擎历史缓存，发出 `RunStale`，**不改变当前值/版本**；
  - 同一 `runId` 重复提交或重复 `result_id`：返回 `duplicateIgnored=true`，不重复写入/不新增历史/不发事件。
- 未被引用/未连接节点不会因其他节点变化而标 stale 或重算；`node_state` 暴露 `version/stale/display/historyCount/computeCount/lastAppliedRunId`。

## 未验与边界

- 纯内存图与契约边界模拟：不连接 `STORE-01` 正式持久化（测试可独立使用；CORE 边界静态核对不导入 `core.project`）、不实现真实统计计算（T02 使用确定性 mock 解析函数验证版本/乱序语义，不代表科研数值）、不实现真实编辑器/UI/排版/Office 引擎。
- 未实现跨进程/持久化关系图恢复、大规模图性能门槛或正式 `Link` 端口服务；不修改冻结 `contracts/`。
