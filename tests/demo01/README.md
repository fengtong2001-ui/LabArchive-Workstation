# tests/demo01/ — DEMO-01 无头有限集成测试入口

仅 Python 3.9 标准库；无 GUI/Office/WPS/录屏、无网络、无第三方依赖、无外部下载/安装。全部写入只发生在全新 `--workdir` 下的临时合成根与子目录，不触碰仓库文件或用户文档/个人配置。

`tests/demo01/run_tests.py` 是薄入口（仅标准库），实际套件实现位于 `tools/demo01/run_demo01_tests.py`，T04 子进程崩溃辅助位于 `tools/demo01/crash_child.py`；这样不破坏既有 ARCH-01 copied-workspace 夹具与 M1 回归。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/demo01/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测：**35 PASS / 0 FAIL**，退出 0（`SUMMARY DEMO-01 pass=35 fail=0 contractVersion=1.0.0`）。

输出：

- `02-demo01-tests.json`：全部断言结果
- `03-s1-main-flow.json`：S1 初始 r1、改数 3→6、LINK stale/重算、文档 stale/同批刷新、撤销/重做、影响清单、冻结/干扰样本不变
- `04-s1-confirm-io.json`：IO-01 确认写入回执/备份/日志/协调调用/幂等回放、外部修改冲突拒绝
- `05-s1-export-verify.json`：确认后的 XLSX/DOCX ZIP 部件、XML 文本、媒体散列与 adapter 重读核实
- `06-s1-reopen-locate.json`：STORE 提交/关闭重开、字段定位 Raw!B2:B4、输入版本/摘要/定位可解析/无悬空关系
- `07-t01-t02.json`：T01 同名四窗集成子集、T02 连改 20 次/乱序/重复/无关不重算
- `08-t03-to-t06.json`：T03 环/删列/外部变更、T04 三阶段各 10 次崩溃 + 不安全恢复、T05 引擎/依赖/只读容错、T06 键盘+IME 子集

## 覆盖（35 条断言）

- **B01–B05 边界**：版本 1.0.0 与全局原件写入门控关闭；冻结 `contracts/` 56 文件 0 差异；`00-pre-state.json` 中 1062 个受保护既有文件除 FIX-DOCVER-01 授权范围（`editors/document/session.py`、`tests/document`、`tools/document`）外散列 0 变化（其余 1058 项逐一比对）；`demo/` 静态导入仅 ARCH 全局标准库白名单与既有正式层（无 GUI/网络/Office SDK 导入或危险 token）、`tests/demo01/run_tests.py` 仅标准库；PACT `ErrorResponse` Schema 与恢复提示。
- **S1_01–S1_12 主流程**：同名 `G1.xlsx`/`report.docx` 在主/干扰目录身份区分与初始值；初始 r1（均值 2/5、df=4、P=0.02131164113，Schema 合法；动态/冻结字段图与 LINK 冻结节点/Prism 冻结副本指向 r1；STORE 初始 r1）；改数 B4 3→6（LINK 源编辑后分析 stale、job applied、Prism r2 均值 3/5、P=0.28786413473；文档发布后动态字段显示待刷新且不冒充新值、图 stale，刷新后字段/图同批为 r2；冻结副本/干扰样本/主原件字节均不变）；撤销（恢复 2/5 与初始 P；动态字段/图同步 r3；冻结/干扰/原件不变）；重做（3/5 与新 P、r4；影响清单仅列 `originals/G1.xlsx` 与 `originals/report.docx`，明确排除干扰样本/sandbox/冻结副本）；IO-01 确认写入（两目标替换、旧字节备份且模式 0640、协调回调两次、journal `intent,item,item,confirm` 校验链、干扰不变）；同键幂等回放（同 txId/回执，不新增日志/备份/写入）；XLSX/DOCX 导出 ZIP 部件/XML/2 张 PNG 散列/表 4 行/页眉/批注/书签与 adapter 重读（外部 Word/WPS/Excel 重开标 unverified）；STORE 提交最终 r2 并幂等回放、dispose 后旧会话 `session_disposed`/`reconnect`、新 ProjectStore 重开后 B4=6、Prism P 与动态字段 r4 一致、动态摘要等于重开 Prism 摘要、冻结 r1 摘要等于 STORE Prism r1 重建摘要且与 LINK 冻结节点一致、所有定位可解析、源注册存在、动态/冻结图散列不同、无悬空关系；外部修改报告后确认被 `fingerprint_mismatch` 整批拒绝（actions compare/reload/saveAs、目标保持外部字节、另一目标未写、无状态目录/备份、恢复提示）。
- **T01（同名四窗集成子集）**：4 窗格绑定两个同名 `G1.xlsx` 的真实 `GridSession`；12 轮键盘焦点轮换（`Alt+1..4`）输入、`Mod+S` 保存 3 次仅当前焦点会话写 STORE 草稿、`Mod+Z`/`Mod+Shift+Z` 撤销 4 次/重做 2 次，零串写/零丢字/零错误撤销、磁盘原件不变；关窗补位与订阅计数（2→1）、余留视图继续编辑、`Mod+T` 重开最右窗格读取当前草稿且订阅恢复（既有 `tests/shell` 的 50 轮完整 T01 未改，由 M1 运行）。
- **T02（连改/乱序/重复）**：在 S1 真实链路上连续改 B4 20 次（最终 6），20 个 LINK job 乱序提交：19 个过期结果 `status=stale/applied=false/historyOnly=true`，仅最新合法结果应用（Prism r21、P=0.28786413473，均值 3/5）；重复提交最新/过期结果均 `duplicateIgnored=true/applied=false`、节点版本/事件数不变；`EventReplayer` 重放 5 条重复事件按 eventId 去重且无序号缺口；文档在 20 次编辑期间未被写入，之后仅一次 publish+refresh 显示最新合法 P/图且文档自身版本单调递增（FIX-DOCVER-01 后 r15→r17），冻结 r1 不变，无关 LINK 节点 computeCount=0/版本不变，干扰样本/原件不变。
- **T03（环/删列/外部改名或更改）**：跨工作簿公式环经 `GridLinkHub`/LINK-01 返回具体路径 `asset:t03:dst:Raw!D2 -> asset:t03:src:Raw!B3 -> asset:t03:dst:Raw!D2` 且链接/事件/两工作簿快照原子回滚；删列/失效使源节点→`analysis:s1`→`field:pValue` 链路 `ref_invalidated`（actions compare/reload/reselect），迟到结果仅进历史，冻结节点保留且其升级被拒，需显式 `rebind_node` 才恢复；外部变更冲突返回新旧指纹/`locator=originals/G1-renamed.xlsx`/`overwritten=false`，非冻结链失效而冻结节点保持不变。
- **T04（三处故障注入）**：对 S1 双目标确认写入在 `prepare`/`replace`/`log_confirm` 各 10 次真实子进程 `os._exit(17)`：prepare → 两目标旧、无状态/备份，恢复无待处理，重试成功；replace → 第一目标新/第二旧，恢复从备份回滚第一目标、两目标旧、备份保留，重试成功（journal `intent,item,rollback,intent,item,item,confirm`）；log_confirm → 两目标新、确认已持久化，重开无待处理/冲突，同键重试 `idempotentReplay=true` 同 tx-1 且不新增备份/日志；不安全恢复：replace 崩溃后外部改写 G1 目标，`recover_pending` 报 `external_modified_after_crash` 保留外部字节与旧备份、不覆盖。
- **T05（引擎异常/缺依赖/只读）**：注入统计 worker 崩溃/缺失依赖 → `PrismSession` 返回失败状态并带 `analysisError`（`internal_error`、recoverable=true、actions=`retry`，缺依赖 reason=`missing_dependency`/dependency=`stats-backend`），PACT Schema 合法；同时真实 Grid/Document 会话仍可编辑，清除故障重试后分析恢复、文档字段刷新且保留草稿文本；只读文件 0444 与只读目录 0500 经 IO-01 拒绝为 `permission_denied`（`target_not_writable`/`directory_not_writable`）且不写盘，其他 Grid/Document 仍可编辑，恢复提示含另存为建议。
- **T06（键盘/IME 子集）**：用 `WorkbenchShell`/`HeadlessHost` 操作真实 `DocumentSession`/`GridSession` 适配器：`Alt+1/2`、`Ctrl+Tab`/`Ctrl+Shift+Tab` 焦点可见；IME 组合“zhongwen”期间 `Mod+S`/`Ctrl+Tab`/`Mod+W`/`Alt+2`/`Mod+Z` 全部 `suppressed=true, reason=ime_composing`，无保存/焦点/窗格/内容变化；提交“中文”仅插入一次；真实文档撤销/重做恢复；IME 取消无痕；`Mod+S` 只保存当前焦点会话；对话框层 `Mod+S` 被抑制且 Esc 关闭后焦点返回 owner 窗格可见。

## 边界与未验

- 本套件是无头有限集成：未启动任何 GUI/Office/WPS/Excel/录屏；XLSX/DOCX 只做 ZIP/部件/XML/adapter 重读核实，**外部 Microsoft Excel/Word/WPS 重开未验**。
- 复用既有模块但不修改其行为与断言；既有 `tests/contracts|shell|store|links|arch|m1|grid|prism|document|fileio` 与 M1 回归保持不变。
- 未做真实并发写者锁/磁盘满/断电硬件/跨文件系统/大文件性能/PLAN 第 27 节门槛。
- 既有模块缺陷候选（未修改）：`DocumentSession.from_snapshot` 未恢复 `version_counter`，重开后文档版本号可能回退（详见 `demo/s1/README.md` 与证据 WORKLOG，已给最小复现）。
