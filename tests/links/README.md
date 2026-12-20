# tests/links/ — LINK-01 对象关系、四种粘贴、T02/T03 回放测试

仅使用 Python 3.9 标准库（无网络、无 GUI、无第三方依赖、不写任何仓库文件；`--out-dir` 输出测试结果 JSON）。测试从冻结 `contracts/` 1.0.0 的 JSON Schema 校验 Link、ObjectRef 所在链路、Event、RunResult、ErrorResponse 结构。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/links/run_tests.py --out-dir "$TMP/out"
```

`--out-dir` 必须是全新/空目录。退出码 0 当且仅当全部断言通过（2026-12-16 实测 **25 PASS / 0 FAIL**）。输出：

- `02-link-tests.json`：全部断言结果与计数
- `03-three-node-and-paste.json`：边界核对、三节点单次修改、四种粘贴与冻结升级审计
- `04-t02-replay.json`：T02 20 次修改/乱序结果/重复结果与事件重放的完整轨迹摘要
- `05-t03-conflicts.json`：T03 环路径、删列失效、歧义匹配、外部变更冲突与显式重绑审计

## 覆盖

- **L0x 边界（5）**：契约 1.0.0；`core/links` 仅标准库纯内存导入（无 `core.project`/shell/hosts/os/pathlib/GUI/网络/引擎）；无 GUI 启动标识；冻结 `contracts/`+`tests/contracts/` 56 文件散列不变；`core/project`、`shell`、`hosts` 17 文件未变。
- **G0x 三节点图单次修改（7）**：`source → analysis → field` 链 + 未关联节点；单次源修改仅 `[analysis, field]` 标 stale（拓扑顺序），未关联节点不变；源写事件 `DatasetChanged` Schema 合法；动态引用目标只可改 display、直接写值 `read_only/reference_read_only`；`begin_recompute` 绑定 `inputVersions`；应用结果更新版本/清 stale，`field` 的完整输入版本向量含 `analysis` 与 `source`，display 保留；冻结快照固定值、拒绝写/重算、显式升级带审计。
- **P01–P04 四种粘贴（4）**：普通复制独立无链接且双向隔离；动态引用单向、display-only、源修改标 stale 并由显式结果更新；共享编辑同一数据集 `ds-1`、版本检查 `version_conflict`（recoverable、compare/reload/saveAs 三路径）、双视图同步且引用下游 stale；冻结快照不传播、源更新不变、写入拒绝、显式升级审计（`requestedBy`/`reason`/版本）。
- **T02（4）**：20 次源修改（版本 v2→v21）每次只标 `[analysis, field]` stale，未关联链 `other → other_derived` 版本/计算次数/历史不变；19 个旧分析任务乱序返回（18 个在最新前 + 1 个在最新后）全部 `stale/historyOnly/applied=false` 不改变当前值；最新 job20 应用为唯一最新结果（analysisVersion=2）；延迟字段旧任务（analysis v1）在新 analysis 应用后过期不覆盖，新字段任务应用最新文本（fieldVersion=2）；重复提交同 run 被 `duplicateIgnored` 忽略（无新版本/事件/历史）；47 条事件全部 Schema 合法且 seq 连续，EventReplayer 首轮全收、重放全去重（47 duplicates）、丢事件后检缺口置 `needs_snapshot`。
- **T03（4）**：`A→B→C` 后加 `C→A` 返回 `cycle_detected` 路径 `["C","A","B","C"]`、自环 `["A","A"]`、不增边不改状态，`C→D` 可加、删边后可合法重连；删列失效沿链标记 `invalidated`、保留最后可信值、冻结节点不受影响、`resolve`/`begin_recompute` 返回 `ref_invalidated`（recoverable、compare/reload/reselect）、在途结果 `stale` 不覆盖、冻结升级在源失效时拒绝；显式 `rebind_node` 记录审计、清除失效、标下游 stale，重新计算后恢复；歧义匹配 `mark_ambiguous` 返回候选列表并要求显式重选；外部文件变更 `report_external_change` 返回新旧指纹/路径冲突且 `overwritten=false`、下游失效、冻结快照仍可读、迟到结果不应用。

## 边界

- 纯内存三节点/多节点图与模拟解析函数；非正式 `core/project/` 持久化、非真实统计计算、非 UI/Office 引擎或跨进程图恢复。
- 只读校验冻结 `contracts/` Schema，不改 `contracts/`、`core/project/`、`shell/`、`hosts/`、正式应用源码与旧证据。
