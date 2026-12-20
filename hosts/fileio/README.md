# hosts/fileio/ — IO-01 原件安全与文件事务端口（纯标准库，显式授权根）

本目录是平台文件端口的第一版实现：仅对**显式传入的授权根目录**（测试中为临时目录/测试副本）操作，不扫描或自动打开任何用户文档、真实实验目录或个人配置；全局应用原件写入保持关闭（`GLOBAL_ORIGINAL_WRITE_ENABLED = False`），待 DEMO-01 在合成项目中接入。仅使用 Python 3.9 标准库（`os`、`hashlib`、`json`、`copy`）与同目录模块，不导入 core/shell/editors/adapters/workers、网络或 GUI。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response` 信封、canonical JSON、SHA-256。 |
| `port.py` | `GuardedRoot`：路径归一化/越权拒绝（绝对路径、`..`、伙伴路径逃逸）、逐分量符号链接拒绝、只读快照（`sha256/fingerprint/size/mode/inode/device/nlink/mtimeNs`，无任何副作用）、读写权限位检查（0444 文件/0500 目录拒绝）、多硬链接拒绝、备份目录必须是当前用户私有 0700 且非符号链接、同目录临时候选（O_EXCL+fsync+回读校验+chmod 保留模式）、备份文件创建（O_EXCL 不覆盖、fsync、保留原件权限位、回读校验）、原子 `os.replace` + 目录 fsync、安全清理辅助。 |
| `transaction.py` | `FileTransactionManager`：私有 0700 状态目录 `.labarchive_txn/` 下的校验链 JSONL 日志（`intent` → 每项 `item` 回执 → `confirm` / `rollback` / `abort` / `conflict`；撕裂尾隔离到 `.torn.<offset>`）；`read_snapshot`/`read_file` 只读；`write_file` 单点提交；`commit_batch` 多目标提交（持久化意图 + 备份 + 临时候选 + 可选协调钩子 `coordinator(path, rel, op)` + 逐项回执 + 确认；中途失败按备份补偿已替换项；外部修改/权限/冲突在准备阶段即拒绝且不写盘）；`restore_from_backup`（要求 `expected_current_fingerprint`，外部改写时停止并保留双方副本）；`recover_pending`（崩溃后不确认意图回滚：当前等于新指纹→用备份原子恢复旧字节/模式；等于旧指纹→保持；其他→标记 `needs_review`/`commit_conflict` 不覆盖外部内容并保留备份与冲突记录）；`list_transactions`。 |
| `__init__.py` | 导出 `FileTransactionManager`、`PortError`、`SimulatedCrash`、`TransactionCancelled`、`GLOBAL_ORIGINAL_WRITE_ENABLED=False`。 |

## 错误与可恢复动作（冻结 PACT 错误码）

- `fingerprint_mismatch`（recoverable=true，actions `["compare","reload","saveAs"]`）：目标内容与 `expected_fingerprint` 不符（准备前外部改写、提交中暂存外部改写、恢复时当前版本不符）。
- `version_conflict`（recoverable=true，同 actions）：`expected_stat`（inode/device/mtimeNs/size/mode 等）与当前快照不符或提交期间 stat 变化。
- `commit_conflict`（recoverable=true，同 actions）：崩溃恢复/回滚时目标已被外部改写，停止覆盖并保留备份、报告冲突项。
- `permission_denied`（recoverable=false）：符号链接（目标/父目录/备份目录）、路径逃逸/绝对路径、越出授权根、只读文件/目录、多硬链接、备份目录非私有/为链接、非普通文件等；`reason` 给出明确原因（`symlink_not_allowed`/`out_of_root`/`target_not_writable`/`directory_not_writable`/`hardlink_not_allowed`/`backup_dir_symlink`/`backup_dir_not_private` 等）。
- `run_cancelled`（recoverable=true，actions `["retry"]`）：`cancel_before` 钩子取消；无备份/状态目录创建，目标字节与 inode 不变。
- `idempotency_conflict`：同 `idempotency_key` 换 payload；原状态不变。
- `internal_error`（recoverable=true，actions `["retry"]`）：注入的写失败等；已完成项补偿回旧内容并在 `details.items` 标出 `rolled_back`/`untouched` 等状态。
- `invalid_request`/`validation_failed`/`not_found`：畸形请求/读回不一致/目标不存在等。

## 事务与 T04 故障点

- 阶段：`prepare`（全部目标只读校验/冲突/权限/备份目录校验；此点崩溃无意图、无备份、无目标改动）→ `intent` 持久化（fsync）→ 私有备份（旧字节、原模式）→ 重检外部修改 → 同目录临时候选（fsync+回读）→ 逐项 `os.replace`（fsync 目录、回读、`item` 回执；协调钩子包裹 replace）→ `confirm` 持久化（fsync）。`crash_at="replace"` 在首项替换后注入（多目标形成部分替换）；`crash_at="log_confirm"` 在确认记录持久化后注入。
- 恢复语义：`prepare` 崩溃→重开无待恢复、目标原样、可用同幂等键重试；`replace` 崩溃→未确认意图被回滚（已替换项从备份恢复旧字节/模式，未替换项保持），备份保留可审计，重试成功；`log_confirm` 崩溃→确认已持久化，目标为新内容，重开按同幂等键返回同一回执 `idempotentReplay=true`，不重复备份/日志；恢复遇外部改写→`needs_review`/`commit_conflict`，保留外部字节与备份双方副本。
- 幂等：`idempotency_key` 以规范 payload（路径/新指纹/期望指纹/期望 stat）hash 判定；确认记录重开后仍可回放；回滚/中止未确认请求不占用幂等键。

## 边界与未实现

- 平台文件端口第一版为 Python/macOS/Linux 风格 POSIX 调用（`os.replace/fsync` 等）；未实现真实 macOS `NSFileCoordinator` 或 Windows 协调 API——提供 `coordinator(path, rel, op)` 注入缝（测试验证调用），平台实机协调留待真实宿主集成；MAC-01 记录 NSFileCoordinator 在本环境未进入回调，因此本卡以原子替换+冲突重检+日志/备份验证，不声称 iCloud/外部协调器通过。
- 未实现跨进程并发写者锁（单写者/单进程事务；journal 为 append+fsync，但未加文件锁/租约）；未验证大文件/磁盘满（以注入 OSError 失败补偿代替）、断电硬件、不同文件系统原子性；多文件非跨卷原子提交，依赖日志+备份补偿。
- 备份目录位于目标同目录 `.labarchive_backups`（0700），备份文件保留原件权限位；状态目录 `.labarchive_txn`（0700）与日志文件为沙盒代管，不自动清理历史/备份（留作恢复与审计）。
- 全局应用原件写入关闭（`GLOBAL_ORIGINAL_WRITE_ENABLED=False`）；本端口仅为平台端口库与测试副本验证，正式原件保存接线由 DEMO-01 在合成项目中完成；未触碰用户原件/个人配置。
