# core/project/ — 第一版项目存储（STORE-01）

第一版项目存储与事务日志实现（仅标准库，无 UI/宿主/引擎导入）。**原件写入保持关闭**（`ORIGINAL_WRITE_ENABLED=False`），所有持久化只发生在显式传入的项目沙盒目录 `<sandbox>/` 下的 `tx/` 与 `blobs/`；不打开、不修改任何原件路径。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容的结果/错误信封（`ok_response` / `error_response`）与 canonical JSON/SHA-256 工具。错误码复用冻结 `contracts/` 目录，不新增/修改契约。 |
| `log.py` | `TransactionLog`：沙盒内 append-only JSONL 事务日志。每行 `{seq, txId, type, record, prevHash, checksum}`，校验链覆盖 `prevHash + canonical(seq/txId/type/record/prevHash)`；每次 append `flush + fsync`。打开时逐行校验，遇到不完整行、坏 JSON、断链或坏校验和时，把尾部原始字节隔离到 `log.jsonl.torn.<offset>`（不静默丢弃）并将日志截断到最后一条完整有效记录。 |
| `store.py` | `ProjectStore`：加载/重放日志重建内存状态；管理资产（Asset）、不可变修订（Revision）与内容寻址 blob（`blobs/<sha256>.utf8`，临时文件+fsync+原子替换）；会话与草稿（`session.open` / `draft.edit` / `revision.commit` / `session.dispose` 记录）；乐观并发与幂等；T04 崩溃注入钩子；恢复报告。 |

## 公开方法（均返回 PACT 兼容 dict：`{ok:true, contractVersion:"1.0.0", ...}` 或 `{ok:false, ..., error:{code,message,scope,recoverable,actions,traceId,reason,details}}`）

- `ProjectStore(sandbox, project_id="proj:lab:001", clock=None)`：打开/创建沙盒；空日志写入 `project.init`，非空日志逐条重放。所有路径经 `_path()` 校验必须位于沙盒内，越界即拒绝。
- `register_asset(locator, content="", format="mock.text", title=None, fingerprint=None, asset_id=None)`：写初始内容 blob，记录资产与初始修订 `r1`（字段符合 PACT `Asset`/`Revision`）。
- `get_asset(asset_id)` / `get_revision(asset_id, revision_id=None)`：读取资产/修订元数据与 blob 内容；旧修订永久保留、不可就地修改。
- `open_session(asset_id, read_only=False, title=None)`：创建会话并记录 `session.open`；草稿初始为基线修订内容。
- `apply_edit(session_id, base_rev, command_id, operation, actor="user")`：校验会话/只读/`baseRev == current` 与 `operation`（`appendText` / `setText`）；写入 `draft.edit` 日志并返回 `draftRev`/新文本/`contentHash`。同一 `commandId` 同 payload 重放返回同回执（`idempotentReplay=true`）且不追加日志；同 `commandId` 换 payload 返回 `idempotency_conflict`；过期版本返回 `version_conflict`（`recoverable=true`、`actions=["compare","reload","saveAs"]`、`details` 含 `baseRev`/`sessionBaseRev`/`currentRev`）且零写入。
- `stage_tentative_edit` / `discard_tentative`：只改内存的暂存草稿（不落日志，进程崩溃后不恢复）。
- `commit_session(session_id, expected_base_rev, idempotency_key, actor="user", crash_at=None, crash_cb=None)`：把会话草稿发布为新的不可变修订 `r{n}`（`revision.commit` 日志记录 + blob 已 fsync）。阶段：
  1. `prepare`：仅校验与构建元数据，不写 blob/日志；
  2. `replace`：候选 blob 以临时文件+fsync+原子替换写入 `blobs/`（若此时进程终止，重启后成为未被引用的孤儿 blob，不进入修订/当前状态）；
  3. `log_confirm`：`revision.commit` 追加并 fsync 后（若此时终止，重启重放得到完整新修订，旧修订仍可读）。
  同一 `idempotencyKey` 同 payload 重放返回同回执（`idempotentReplay=true`）且不新增修订/日志；同 key 换 payload 返回 `idempotency_conflict`；过期 `expected_base_rev`/会话基线返回 `version_conflict` 零写入。线程安全（`threading.RLock`）。
- `session_info` / `list_sessions` / `dispose_session`：会话草稿/基线/只读/暂存/已处置状态；`session.dispose` 落日志，重启后仍为 disposed，后续编辑返回 `session_disposed`（`actions=["reconnect"]`）。
- `attempt_original_write(asset_id, data)`：始终返回 `read_only` / `reason=original_write_disabled`，不触碰任何原件路径。
- `recovery_report()`：`originalWriteEnabled=false`、日志条数/最后 seq、`tornTail` 隔离报告、恢复的会话、孤儿 blob 列表、当前修订。
- 崩溃注入：`commit_session(..., crash_at="prepare"|"replace"|"log_confirm", crash_cb=...)`；测试子进程在钩子中 `os._exit(17)` 模拟真实进程终止，随后新 `ProjectStore` 重开恢复。

## 恢复与幂等语义（实测见 `tests/store/`）

- **T04 草稿重启**：确认的草稿编辑（`draft.edit` fsync）在子进程强退后可恢复；未确认暂存编辑不恢复；恢复后可继续提交，旧修订仍可读；重复提交同 `idempotencyKey` 返回原回执。
- **T04 崩溃点（各 10 次）**：`prepare` → 旧修订/已确认草稿完好、无新 blob/日志；`replace` → 旧修订完好、候选 blob 为孤儿且不生效，重试后生效；`log_confirm` → 新修订完整生效、旧修订仍可定位、重试幂等重放。
- **并发拒绝过期版本**：多线程同时基于同一修订提交，仅一个成功，其余返回 `version_conflict` 不写日志/不产生修订；同 base 多会话草稿互不干扰。
- **撕裂日志**：尾部半行或坏校验和行被隔离到沙盒 `tx/log.jsonl.torn.*`，有效日志与状态恢复，后续提交序号连续。

## 边界与未实现

- 仅单进程内线程并发：使用进程内 `RLock`；**未实现跨进程文件锁/多写者并发日志**（STORE-01 第一版范围）。
- 原件写入在核心层关闭，不提供正式原件保存/备份/冲突重载（IO-01）；`attempt_original_write` 始终拒绝。
- 未实现撤销/重做栈（SHELL-01 模拟编辑器自带）、链接/依赖（LINK-01）、正式契约端口绑定、旧版导入迁移（MIG-01）。
- 不是正式发布存储：无压缩/清理/配额；孤儿 blob 保留供检查，不自动删除。
