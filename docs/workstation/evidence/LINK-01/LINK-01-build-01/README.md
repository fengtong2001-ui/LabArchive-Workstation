# LINK-01-build-01 证据入口

工单：LINK-01 对象关系与重算（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`core/links/`（纯内存关系图、粘贴、重算/事件与错误信封 + 说明）、`tests/links/`（标准库测试 + 说明）、本证据目录。
复验命令：`python3 tests/links/run_tests.py --out-dir <fresh dir>`（仅 Python 3.9 标准库，纯内存，无网络、无 GUI、不写仓库文件）。

## 交付摘要

- `core/links/`（仅标准库纯内存；不导入 `core.project`/`shell`/`hosts`/`os`/`pathlib`/UI/网络/引擎，静态核对 0 违规）：
  - `envelope.py`：PACT-01 1.0.0 兼容结果/错误信封，复用冻结 `contracts/` 错误码与统一错误字段（未改 `contracts/`，56 文件对 PACT-01 证据 0 差异）。
  - `graph.py`：`LinkGraph` 节点/链接模型、PACT 兼容 `ObjectRef`/`Link`、拓扑排序、**依赖环检测返回具体路径**、四种粘贴（`copy`/`reference`/`shared`/`frozen`）、展示属性只读编辑、共享数据集版本化写入、失效传播、外部变更冲突、显式重绑审计、冻结快照与显式升级审计。
  - `engine.py`：`LinkEngine` 发出 PACT 兼容 `DatasetChanged`/`LinkChanged`/`RunCompleted`/`RunStale`/`RevisionCommitted` 事件（单调 `seq`、`eventId`）；`begin_recompute` 绑定完整上游输入版本向量与参数摘要/引擎版本；`submit_result` 乱序/延迟判定（仅最新合法结果应用，过期进入历史缓存 `stale/historyOnly/applied=false`，重复结果 `duplicateIgnored` 无二次写入）；`EventReplayer` 按 `eventId` 去重并按 `seq` 检缺口（置 `needs_snapshot`）。
- `tests/links/run_tests.py`：标准库测试并调用冻结 `tests/contracts/schema_validator.py` 校验 Link/Event/RunResult/ErrorResponse 等结构；**25 PASS / 0 FAIL，exit 0**。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时分支/HEAD、check.py、STORE-01 DONE / LINK-01 TODO、冻结契约 56 文件核对、`core/project`+`shell`+`hosts` 17 文件起始散列、`core/links`/`tests/links` 起始不存在 |
| `01-env-and-files.txt` | 平台/Python、`core/links/`、`tests/links/` 文件 SHA-256/字节 |
| `02-link-tests.txt` / `.json` | 完整测试输出（25 PASS / 0 FAIL）与逐条断言结果 |
| `03-three-node-and-paste.json` | 边界核对、三节点图单次修改（仅下游 stale/拓扑顺序/display-only/完整输入版本向量/冻结升级）、四种粘贴模式与审计 |
| `04-t02-replay.json` | T02 20 次修改/乱序结果/重复结果/事件重放轨迹摘要（20 changes、47 events、事件去重 47 等） |
| `05-t03-conflicts.json` | T03 环路径、删列失效与重绑、歧义匹配、外部变更冲突与冻结保护 |
| `06-boundary-check.txt` | 静态核对：`core/links` 纯内存标准库导入 0 违规、无 GUI 启动标识、冻结 `contracts/` 56 文件 0 差异、`core/project`+`shell`+`hosts` 17 文件 0 差异 |
| `07-final-check.txt` | 收尾校验（`check.py --sync`/无参/`--baseline`、git 状态、证据散列、脱敏与范围确认） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 关键结果

- **三节点图单次修改**：`source → analysis → field` + 未关联节点；修改 `source` 后仅 `[analysis, field]` 标 stale（拓扑顺序），未关联节点不变；事件 `DatasetChanged` Schema 合法；`field` 为动态引用目标时直接写值返回 `read_only`/`reference_read_only`，仅可改 display；`begin_recompute` 绑定输入版本（analysis `{source:v2}`，field 完整 `{analysis:v2, source:v2}`）；应用结果后版本递增/stale 清除/display 保留；冻结快照固定旧值、拒绝写/重算、显式 `upgrade_frozen` 版本+1 并留审计（`requestedBy`/`reason`/来源版本）。
- **四种粘贴**：①普通复制独立副本无链接、双向编辑互不影响；②动态引用单向读取、源修改标 stale、display-only、重算后更新；③共享编辑同一权威数据集 `ds-1`，写入须 `expectedVersion`（不符返回 `version_conflict` + `compare/reload/saveAs`），双视图同步且引用下游 stale，复制副本不受影响；④冻结快照不传播、源更新不变、写拒绝 `frozen_target`、显式升级留审计。
- **T02（20 次修改，乱序返回，重放重复事件，未关联不重算）**：源 20 次写使版本 v2→v21，每次仅 `[analysis, field]` stale；20 个分析任务绑定各自 source 版本；18 个旧任务先返回全部 `stale/historyOnly` 不改变当前值；最新 job20 应用为唯一最新结果（analysis v2，`mock_p(23)`）；旧 job18 在最新之后到达仍 `stale` 不覆盖；重复提交最新/旧结果均 `duplicateIgnored=true` 且无新版本/事件/历史；延迟字段旧任务（analysis v1）不覆盖，新字段任务绑定 `{analysis:v2, source:v21}` 应用最新文本（field v2）；全部 47 条事件通过 PACT Event Schema、seq 连续，EventReplayer 首轮全收、重放全部按 eventId 去重（47 duplicates）、丢一条即检缺口置 `needs_snapshot`；未关联链 `other → other_derived` 版本/计算次数/历史均不变。
- **T03（循环/删列/外部改名或更改/歧义）**：`A→B→C` 再加 `C→A` 返回 `cycle_detected` 路径 `["C","A","B","C"]`（自环 `["A","A"]`），不增边不改节点状态，`C→D` 可加、删边后可合法重连；删列使 `source/analysis/field` 失效保留最后可信值，冻结节点不受影响，`resolve`/`begin_recompute` 返回 `ref_invalidated`（recoverable、`compare/reload/reselect`），在途任务结果 `stale` 不覆盖，源失效时冻结升级拒绝；显式 `rebind_node` 记录审计、清除失效并标下游 stale，重算后恢复且 display 保留；歧义匹配返回候选并拒绝盲连；外部文件变更返回新旧指纹/路径冲突 `overwritten=false`，下游失效、冻结快照仍可读、迟到结果不应用。

## 未验 / 边界

- 纯内存关系图与协议边界：不连接 `core/project/` 持久化、不实现真实统计计算（T02 使用确定性 mock 解析函数验证版本/乱序语义，不代表科研数值）、不做跨进程图恢复、大图性能门槛、正式 `Link` 端口服务、真实编辑器/UI/Office 引擎；不修改冻结 `contracts/` 或既有 `core/project/`、`shell/`、`hosts/`。
