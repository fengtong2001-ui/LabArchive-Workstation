# demo/s1/ — DEMO-01 无头有限集成层（S1 合成场景）

本目录是 DEMO-01 的**组合根/集成层**（不在 ARCH-01 的正式工作台层内，只允许导入既有正式层与纯标准库）。它把以下既有无头模块接成一次完整的 S1 合成流程，不重复实现业务逻辑、不修改既有模块行为与断言：

| 既有模块 | 在 S1 中的接入方式 |
|---|---|
| `editors/grid`（MOD-A） | `GridSession` 读取/编辑 `Raw!B2:B4` 与 `C2:C4`，导出/重读 XLSX 子集；`GridLinkHub` 把单元格编辑同步为 LINK 源节点。 |
| `editors/prism` + `workers/stats`（MOD-C） | `PrismSession` 从表格值做独立双样本双侧等方差 t 检验，输出 P 值/均值/df、动态图 JSON、冻结副本。 |
| `editors/document` + `adapters/doc_formats`（MOD-F） | 插入动态/冻结 P 字段与动态/冻结图、表/批注/页眉；`publish_source` 标 stale、`refresh_dynamic` 同批刷新；`locate_field` 定位；DOCX 导出仅做 ZIP/XML/部件与适配器重读核实。 |
| `core/links`（LINK-01） | `LinkEngine` 建 6 个原始单元格节点 → `analysis:s1` 分析节点（reference 边）→ `analysis:s1:frozen` 冻结节点；网格编辑自动标记分析 stale，`begin_recompute`/`submit_result` 应用最新合法结果，旧任务结果只进历史；另覆盖环路径、删列失效/迟到结果/显式重绑、外部变更冲突。 |
| `core/project`（STORE-01） | 合成根 `sandbox/` 内注册 5 个资产（同名主/干扰工作簿与报告分别不同 assetId）；会话草稿 `persist_draft`、最终修订 `commit_to_store`/幂等回放、关闭重开从修订恢复；原件写入在核心层保持关闭。 |
| `hosts/fileio`（IO-01） | 仅在显式合成根上 `FileTransactionManager` 单/多目标确认写入：初始指纹校验、私有备份、临时文件+原子替换、逐项回执、`confirm`/`rollback`/`conflict` 日志、幂等重放、外部修改冲突拒绝；T04 prepare/replace/log_confirm 各 10 次子进程 `os._exit(17)`。 |
| `shell` + `hosts/headless`（SHELL-01） | `WorkbenchShell`/`HeadlessHost` 驱动真实 `GridSession`/`DocumentSession` 的薄适配器（`panes.py`），用于 T01 同名四窗焦点/保存/撤销/关窗重开、T06 键盘+中文 IME 守卫。 |
| `adapters/grid_formats` / `adapters/doc_formats` | 纯内存 bytes↔快照；导出核实只查 ZIP 部件、XML 标记、图片散列与 adapter 重读；**外部 Excel/Word/WPS 重开未验**。 |

## 模块

| 文件 | 职责 |
|---|---|
| `bindings.py` | Prism/Gird/Document/Link 之间的中性纯 JSON 绑定（`source_payload`、字段/图 binding、分析摘要）。 |
| `artifacts.py` | 合成工作簿/Prism/干扰报告构建器、XLSX/DOCX 导出与 ZIP/XML/部件级验证（不触碰用户原件）。 |
| `workflow.py` | `S1Workflow`：在**全新的显式合成根**建立 4 个同名/异名原件副本、STORE 资产与会话、LINK 图、MOD-C/MOD-F 联动，提供编辑/撤销/重做、影响清单、IO-01 确认写入、STORE 提交、关闭重开与无悬空关系校验。 |
| `services.py` | `ResilientStatsEngine`：在注入的统计 worker 端口边界捕获引擎异常/缺失依赖并转为冻结 PACT `ErrorResponse`（`internal_error`、recoverable=true、actions=`retry`）；`recovery_hint` 给出恢复建议。 |
| `panes.py` | `GridPaneEditor`/`DocPaneEditor`：把真实 Grid/Document 会话适配为 SHELL-01 `EditorPort`，保存仅写 STORE 草稿回调，不写原件。 |

## 安全边界

- 只接受调用者传入的**全新空目录**作为合成根；不扫描、不发现任何用户文档、真实实验目录或个人配置。
- `GLOBAL_ORIGINAL_WRITE_ENABLED=False`；STORE 层 `ORIGINAL_WRITE_ENABLED=False`；确认写入只针对合成根内的 `originals/G1.xlsx`、`originals/report.docx` 测试副本，备份在 `originals/.labarchive_backups/`，事务日志在合成根 `.labarchive_txn/`。
- 干扰样本 `originals/distractor/G1.xlsx` 与 `originals/distractor/report.docx` 同名但不同目录/摘要/assetId；所有 S1 操作只选择主目标，干扰样本字节始终不变。
- 无 GUI、无 Office/WPS/Excel 进程、无录屏、无网络、无第三方依赖、无子进程（T04 崩溃注入除外，使用当前 Python 解释器执行 `tools/demo01/crash_child.py`）。
- DOCX 中动态字段/图按适配器显式降级为可见文本/静态 PNG；动态/冻结区分只在内部快照/STORE 重开中保持。外部 Word/WPS/Excel 重开未安装、未授权、未验证。

## 未验与既有模块观察

- 未验：真实 GUI/窗口/输入法/录屏、真实 Office 引擎、外部 Word/WPS/Excel 重开、跨进程并发写者锁、磁盘满/断电硬件、跨文件系统、PLAN 第 27 节性能门槛。
- 既有模块缺陷候选（**未修改既有模块**，DEMO-01 未依赖此行为做数据正确性判定）：`editors/document/session.py` 的 `DocumentSession.from_snapshot` 没有恢复 `version_counter`（重开后为 1），随后 `publish_source`/`refresh_dynamic` 会让文档自身版本号回退（最小复现：构造 3 段文档 `document_version=r4`，`to_snapshot`→`from_snapshot` 后 `version_counter=1`，`publish_source` 后 `document_version=r2`）。字段/图绑定的 `resultVersion` 来自 Prism（r1/r2/...）仍正确；建议另开修复卡，不在本卡擅自修改既有模块。
- 其他已知限制继承自各既有模块（例如 DOCX 导出扁平化动态字段/图、无跨进程并发锁、无真实平台协调器调用等）。
