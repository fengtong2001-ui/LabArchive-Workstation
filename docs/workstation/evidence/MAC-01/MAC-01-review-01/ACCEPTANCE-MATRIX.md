# MAC-01-review-01　独立验收矩阵与结论

- 工单：MAC-01-review-01　角色：独立验收员（不修复实现、不改测试、不改制品、不篡改施工记录）
- 复核人（签署）：CodeBuddy M4 xhigh　b01523d4-069f-46d7-a74b-d442a02deb29
- 被验对象：MAC-01 原件写入复验（施工工单 MAC-01-build-01，负责人 d6ca2ccd-f6ee-48bf-be45-f26f42067343）
- 日期：2026-12-15　分支 main　HEAD c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0　索引树 76587a5e6389551f5452ee2b20711bb120dd3f66
- 判定标准：见同目录 [REVIEW-PLAN.md](REVIEW-PLAN.md)（执行任何复验命令之前写定）
- 结论：**四项必过条件逐条通过，MAC-01 置 DONE；下一就绪卡 MAC-02（REF-01、ADR-01 前置亦已满足，可并行）**
- 路由：ROUTE=PASS

## 1. 判定口径

本会话独立从任务原表、工单与原始输入得出结论；施工报告只用于定位线索。全部数据在本会话新建的
`构建/工作站-M0/MAC-01/MAC-01-review-01/` 中重新计算，未照抄施工结论，未复用施工夹具数据：

- 快照恢复与比对使用本会话自写的 `mac01r_compare.py`（不调用施工或 BASE-01 的比对脚本）。
- 文件协调探针为本会话自写的 `mac01r-coord-probe.swift`（与立项日探针同一 `NSFileCoordinator` 调用，不含剪贴板部分）。
- 保存路径正反向场景为本会话自写的 `mac01r-save-harness.swift`，夹具、文件名、数据字节与断言均为本会话自建，
  与恢复副本的同一份 `mac/*.swift` 一起编译，断言实际经过 `ArchiveOriginalSave.run / openSnapshot /
  availableBackupDirectory`、`FolderArchive.index`、`FolderWriteTarget`、`ArchiveEditable.load`。
- 施工交付的 `mac01-save-harness.swift` 另在**未修改**的前提下于本会话目录重跑一次，仅作对施工结论的交叉核对，
  不作为本卡的独立证据（见 09）。

执行后对 REVIEW-PLAN 的补充说明（不回改 REVIEW-PLAN.md）：REVIEW-PLAN 的 E2 原写「备份文件权限位与写前原件一致（实测记录）」，
本会话实测备份为 0640、与原件一致，判定通过；施工首轮「备份固定 0600」的期望属 harness 侧错误（见第 5 节 F2）。
另：REVIEW-PLAN 的 C1–C5 探针项在本会话新增一项「协调块内实际改写文件」，实测 `callback=true wrote=true`。

## 2. 环境与会话（脱敏：$REPO=仓库根，$WORK=$REPO/构建/工作站-M0/MAC-01/MAC-01-review-01，$USERTMP=每用户临时目录，USER=当前用户名）

| 项 | 实测值 | 证据 |
|---|---|---|
| 系统 | macOS 27.2.1（26B131）arm64 | 01 |
| 工具链 | Apple Swift 6.4（swiftlang-6.4.0.34.1）；`xcode-select -p` = `/Library/Developer/CommandLineTools`（仅 Command Line Tools，无完整 Xcode） | 01 |
| 会话 | `launchctl managername = Aqua`；`/dev/console` 属主 = 当前用户；WindowServer 运行（pid 414）；`SSH_CONNECTION`/`SSH_TTY` 均未设置 | 01 |
| 进程权限 | uid=501，euid=uid，未提权、未索取额外权限 | 01 |
| 被验源码 | `mac/OriginalSave.swift` sha256 `ca58a351…1827fa`（与 BASE-01 快照一致，见第 3 节） | 01、02、11 |

## 3. 验收矩阵

### A. 前置与环境

| 编号 | 断言 | 期望 | 实测 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| A1 | BASE-01 已独立验收 DONE | tasks.json 中 DONE 且有复核人；验收矩阵存在 | BASE-01 `state=DONE`，reviewer 非空；`evidence/BASE-01/BASE-01-review-01/ACCEPTANCE-MATRIX.md` 存在且结论为通过 | — | 通过 | tasks.json |
| A2 | 快照未被改动 | 自算归档 SHA-256 = `a6e4d6aa…214aad` | 本会话自写脚本复算 `a6e4d6aa70367616c28de1900243d8ee2aac6dcecc9e9801aad66bb09e214aad`，与 `snapshot.sha256` 记录一致 | 0 | 通过 | 02 |
| A3 | 真实普通桌面用户会话 | Aqua + console 属主 + WindowServer + 无 SSH + uid=euid | 全部满足（见第 2 节） | — | 通过 | 01 |
| A4 | 工具链可用 | swiftc 可用 | 可用；无完整 Xcode，记为未验范围，不阻塞本卡 | 0 | 通过 | 01 |

### B. 基线复建

| 编号 | 断言 | 期望 | 实测 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| B1 | 恢复完整性 | 缺失/多余/散列·权限·大小不符均为 0 | 129 个文件；missing 0、extra 0、hash/mode/size mismatch 0；`manifest-sha256.txt` 129 行自算全部通过；权限分布 0644×80、0600×47、0755×2；符号链接 0；归档成员 129（无目录成员）、不安全成员 0、uid/gid 全为 0、PAX 头仅 `path` | 0 | 通过 | 02 |
| B2 | 恢复副本与工作副本等价 | `mac/*.swift` 逐文件散列相同 | 22/22 相同；另全量 129/129 个恢复文件与当前工作副本逐文件 SHA-256 相同（证明 MAC-01 施工未改动任何源码或夹具） | 0 | 通过 | 02、11 |
| B3 | Classic 可复建 | 构建、签名、版本 | `--check-layout` 通过（22 个 Swift 源、单一入口、图标、3 个 Office 模板、3 个 ImageJ 宏）；两次构建均成功；`codesign --verify --strict` 退出 0（两次）；`Signature=adhoc`、`TeamIdentifier=not set`、无 entitlements；`CFBundleShortVersionString=1.0.5`、`CFBundleVersion=110` | 0 / 0 / 0 / 0 | 通过 | 03 |
| B4 | 构建可复现性 | 同源路径两次构建产物散列一致 | 两次产物均为 `0361b66cc63de0d79551a3a9b0552c1f8f31930a02218f47c429322711520ed1`；与 BASE-01 的 `9a80151f…`、施工的 `d35d6c33…` 不同，属 BASE-01 已登记的 DEF-01（产物内含构建绝对路径），不比较跨路径散列 | — | 通过 | 03 |

### C. 文件协调探针（本会话自写）

| 编号 | 断言 | 期望 | 实测 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| C1 | 普通读写 | true | `plain-write-read: true`（三次运行一致） | 0 | 通过 | 05 |
| C2 | 同步协调写入回调进入 | 回调进入、无错误 | `callback=true domain=no error code=0`，耗时 8 / 4 / 3 ms | 0 | 通过 | 05 |
| C3 | 后台 5 秒超时保护 | 回调进入、未超时 | `callback=true timed_out=false domain=no error code=0`，耗时 1 / 1 / 0 ms | 0 | 通过 | 05 |
| C4 | 协调读取 | 回调进入 | `sync-coordination-read: callback=true domain=no error code=0` | 0 | 通过 | 05 |
| C5 | 协调块内可写 | 回调内改写生效 | `coordination-write-inside: callback=true wrote=true` | 0 | 通过 | 05 |
| C6 | 与立项日两次旧日志分别比较 | 写明是否复现 | 立项日 `evidence/probe.txt`：`coordination callback: false NSCocoaErrorDomain 512`；`evidence/mac.txt` 与 `evidence/compare.txt`（Head 段与 Classic 段）均在「FAIL: 无法协调原文件的写入，未覆盖。（未能将文件“待保存.csv”保存到文件夹“原件保存验证”中。）」中断，`folder=2`。本会话同一调用回调进入、无错误、退出 0，**未复现** | 0 | 通过（未复现） | 05 |

### D. 原生自检（`--folder-self-test`，本会话自建 Classic.app，Aqua 会话）

| 编号 | 断言 | 期望 | 实测 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| D1 | 自检通过 | 退出码 0，PASS 段数自数 | 两次运行各输出 7 行 `PASS:`（archive group order…／keyboard formula reference…／XLSX styles…／original save, undo backup bytes, repeat saves, permission retention, stale snapshot/writer conflict, XLSX integrity and backup symlink refusal／Prism surgical edits…／WPS guarded round trips…／folder grouping, original bytes…），无 FAIL 行 | 0 | 通过 | 04 |
| D2 | 两次运行一致 | 输出逐行相同 | 两次输出逐行相同 | 0 / 0 | 通过 | 04 |
| D3 | 首个失败点与后续未达断言 | 无 | 无首个失败点、无未达断言 | — | 通过 | 04 |
| D4 | 运行未新增临时残留 | 新增 0 | 运行前后 `$USERTMP` 中 `LabArchive*`/`labarchive*`/`FolderArchiveTest*` 条目数均为 49（含 47 个与 Classic 保存路径无关的 `LabArchiveReading-*`，来自 DeskPrototype/Room），保存路径相关前缀条目保持 2 个 | — | 通过 | 04、08、10 |

### E. 保存路径正反向场景（本会话自写 harness，7 用例 84 条断言）

命令：`$WORK/mac01r-save-harness $WORK/run-all all`（整体）与逐用例 `$WORK/mac01r-save-harness $WORK/run-<R> <R>`。
**命令成功不等于断言通过**：每条断言单独打印 PASS/FAIL，进程退出码仅在该次所选用例全部断言通过时为 0。

| 编号 | 场景 | 期望 | 实测 | 断言 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|---|
| E1 | 默认不写（R1） | 索引与只读打开不改字节、不建备份夹、备份发现为空、条目不变 | 13/13 通过：两次 `openSnapshot(within:)` 得到同一文件戳（读取幂等）；目标/同名异路径/旁证/根外文件 SHA-256 不变；未建备份夹；`availableBackupDirectory` 返回 nil；条目集合不变；无暂存；无新增私有工作目录 | 13/13 | 0 | 通过 | 07、08 |
| E2 | 明确允许才写（R2） | 目标变新内容、写前备份逐字节、备份夹私有、权限保留、原子替换 | 18/18 通过：目标 `2e8760fb…`；备份逐字节等于写前原件 `b9bc0ee3…`；备份位于 `实验一/.实验档案备份`，夹权限 0700；备份文件权限 0640＝原件；目标权限保留 0640；返回戳权限 0640 且非空；目标 inode 由 `16777232:48371552` 变为 `16777232:48371558`（原子替换） | 18/18 | 0 | 通过 | 07、08 |
| E3 | 写后非目标哈希（R2） | 同名异路径、旁证、根外同名文件不变 | 三者 SHA-256 保存前后相同；实验二未产生备份夹、条目集合不变 | 含于 R2 | 0 | 通过 | 07 |
| E4 | 过期版本冲突（R3） | 抛错、目标保留外部字节、不新增备份 | 抛错「原文件已被其他应用修改。未覆盖，草稿可以另存。」；目标保留外部字节 `d2bbb503…`；inode 未变（未发生替换）；备份夹条目集合不新增 | 含于 R3 | 0 | 通过 | 07 |
| E5 | 暂存期外部写入（R3） | 抛错、目标保留外部字节、不新增备份 | 抛错同一文案；目标保留暂存期外部字节 `b9bc0ee3…`；备份夹条目不新增 | 含于 R3 | 0 | 通过 | 07 |
| E6 | 取消（R5，写入方中止） | 整体失败、目标不变、无备份、无暂存 | 8/8 通过：错误原文「用户取消保存」（未伪装成功）；目标字节与 inode 均未变；实验一条目集合不变；未留备份夹；无暂存；无新增私有工作目录。界面层取消对话框未启动图形界面，记未验 | 8/8 | 0 | 通过（含未验说明） | 07 |
| E7 | 恢复重开（R4） | 备份逐字节、恢复后哈希与重开内容、备份未被改动、再次保存独立备份 | 11/11 通过：备份 `b9bc0ee3…`；写后重开读到 `A1|20`；恢复后目标哈希等于写前原件、重开读到 `A1|10`；备份文件未被恢复动作改动；备份夹仍可发现；再次保存生成第二份独立备份（夹内 2 份） | 11/11 | 0 | 通过 | 07 |
| E8 | 越界链接拒绝（R6） | 符号链接源、备份夹为链接、根外目标三种均拒绝且不写字节 | 10/10 通过：分别抛「只编辑普通文件，不会通过符号链接写入。」「备份路径不可写或是符号链接，未覆盖。」「目标文件夹已移动、是链接，或不在当前档案目录内。请刷新后再选。」；根外目录条目集合与文件哈希不变；目标字节不变 | 10/10 | 0 | 通过 | 07 |
| E9 | 无权写入拒绝（R7） | 0444、0500 目录、多硬链接、备份夹权限过宽四种均拒绝 | 14/14 通过：分别抛「原文件没有写入权限，或与别处共用硬链接。请另存副本。」「无法创建安全写入文件，未覆盖。」「原文件没有写入权限，或与别处共用硬链接。请另存副本。」「备份文件夹不是当前用户的私有文件夹，未覆盖。」；目标与硬链接对端字节、inode 均不变；权限过宽（0755）的备份夹不被 `availableBackupDirectory` 发现且夹内无备份文件 | 14/14 | 0 | 通过 | 07 |
| E10 | 暂存与私有工作目录残留 | 本次新增为 0 | 每个用例均断言实验目录内无 `.labarchive-save-*`/`.labarchive-new-*`/`.labarchive-result-*`；进程启动基线之外新增的 `LabArchive-*`/`labarchive-*`/`FolderArchiveTest-*` 为 0；全部运行后保存路径相关前缀条目仍为既有 2 个 | 含于各用例 | 0 | 通过 | 07、08、10 |
| E11 | 命令成功与断言通过区分 | 逐断言打印、逐用例退出码 | 整体 `SUMMARY cases=7 asserts=84 failed=0`，退出码 0；逐用例 R1 13、R2 18、R3 10、R4 11、R5 8、R6 10、R7 14，退出码均为 0，FAIL 行 0 | 0（7 次均为 0） | 通过 | 07、08 |

### F. 施工首轮失败的独立复核

| 编号 | 断言 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| F1 | 残留基线 | 既有残留早于本会话且本次未新增 | `$USERTMP` 既有 `FolderArchiveTest-5ADEF355-…`（2026-12-08 17:47）与 `LabArchive-edit-C0FADE34-…`（2026-12-12 03:35）；本会话全部运行（自检 2 次、独立 harness 整体 1 次 + 逐用例 7 次、施工 harness 重跑 1 次）后保存路径相关前缀条目仍为 2 个 | harness 侧基线错误，非应用缺陷 | 10 |
| F2 | 备份权限 | 判断「期望 0600」是否为 harness 期望错误 | 独立实测备份文件权限 0640，与写前原件一致；实现 `mac/OriginalSave.swift:189` 使用 `fcopyfile(incoming,bf,nil,COPYFILE_DATA|COPYFILE_METADATA)` 复制原件元数据；备份夹 `mkdirat(...,0o700)`（实测 0700） | harness 侧期望错误，非应用缺陷 | 07、10 |
| F3 | 错误原文 | 判断「必须含未覆盖」是否为 harness 期望错误 | 独立实测：取消原文「用户取消保存」不含「未覆盖」；0444 与硬链接原文含「另存副本」不含「未覆盖」；实现 `mac/OriginalSave.swift:102-107` 原样抛出写入方错误、`:129-131` 为固定文案。三情形实测均未写入任何字节（字节与 inode 均未变） | harness 侧期望错误，非应用缺陷（文案一致性见 OBS-01） | 07、10 |
| F4 | 中文文件名排序 | 判断排序期望是否为 harness 期望错误 | 独立实测以集合比较通过；Swift `sorted()` 对中文名按 Unicode 标量排序，与按拼音/本地化的期望不同 | harness 侧期望错误，非应用缺陷 | 07、10 |
| F5 | 施工交付物可复现 | 未修改的施工 harness 在本会话目录重跑 | 以恢复副本源码编译未修改的 `mac01-save-harness.swift`，在本会话新建目录运行：`SUMMARY cases=7 asserts=70 failed=0`，退出码 0（与施工报告的 70 条一致） | 施工结论可复现 | 09 |

判定：F1–F4 全部为 harness 侧期望或基线错误，应用写入路径实测无缺陷，且施工未通过修改应用源码、自检断言或写入策略消除失败（恢复副本 129/129 与工作副本一致，见 B2）。因此不新建缺陷报告，MAC-01 写入路径不置 BLOCKED。

### G. 原件与仓库未变更

| 编号 | 断言 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| G1 | 原分支/HEAD/索引未变 | 与验收前逐行相同 | HEAD `c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`、分支 `main`、索引树 `76587a5e6389551f5452ee2b20711bb120dd3f66`，与 01 相同 | 通过 | 01、11 |
| G2 | 工作副本未变 | `git status` 相同；`mac/*.swift` 散列未变 | `git status --short` 与验收前相同（2 个已跟踪本地改动、3 个未跟踪目录）；22 个 `mac/*.swift` 散列与 01 逐行相同；未跟踪文件仅新增本卡证据目录内 15 个文件 | 通过 | 01、11 |
| G3 | 施工证据未被篡改 | 14 个文件散列与验收前相同 | 14/14 相同（逐行 diff 无差异） | 通过 | 01、11 |
| G4 | 用户真实数据未触碰 | 不打开/枚举/改动用户实验与配置 | 仅使用合成夹具与本会话自建目录；未使用任何剪贴板；权限负测只 chmod 本会话自建的临时文件与目录；未删除或改动 `$USERTMP` 既有条目 | 通过 | 07、08、10 |

## 4. 必过条件逐条判定（工单「验收员」段）

| 必过条件 | 判定 | 依据 |
|---|---|---|
| 正常桌面原生验证 | 通过 | Aqua 普通桌面用户会话（01）；真实应用二进制运行 `--folder-self-test`（04）；保存路径经同一份 `mac/*.swift` 编译的独立 harness 实测（07、08） |
| 原生自检 `--folder-self-test` | 通过 | 两次运行退出码 0、7 段 PASS、无失败点（04） |
| 备份保护 | 通过 | 写前备份逐字节、备份夹 0700、备份可恢复并重开、再次保存独立备份、备份夹权限过宽被拒（07 R2/R4/R7） |
| 冲突保护 | 通过 | 过期版本冲突与暂存期外部写入均被拒、目标保留外部字节、inode 未变、不新增备份（07 R3；04 自检同断言） |

四项必过条件全部通过，无跳过项。MAC-01 置 DONE。

## 5. 观察（不代修、不跨任务改公用协议）

- **OBS-01**　写入方错误按原文透传，库层错误文案不统一附加「未覆盖」（取消为「用户取消保存」，权限与硬链接为「…请另存副本。」）。界面层在保存失败时统一设置 `status="原件未覆盖，草稿仍在。"`（`mac/ArchiveDocumentEdit.swift:702`），因此仅影响直接调用库层的使用方；实测三种情形均未写入任何字节。
- **OBS-02**　备份文件权限位随原件元数据（实测 0640），备份夹为 0700。若原件权限过宽，备份文件权限位同样较宽，但受 0700 备份夹保护。
- **OBS-03**　`mac/OriginalSave.swift:204-208` 在最后一次 `originalUnchanged()` 与 `renameat` 之间存在检查—替换窗口；本卡未做故障注入，属 IO-01「原件安全与文件事务」范围，建议 IO-01 的 T04 三点故障注入覆盖该窗口。
- **OBS-04**　应用临时目录不遵循自定义 `TMPDIR`（本会话实测 `app-temporary-directory-equals-TMPDIR: false`；默认 shell 的 TMPDIR 恰好等于每用户临时目录时为 true）。隔离实验设计需按此调整。
- **OBS-05**　`$USERTMP` 存在早于本会话的私有工作目录：`FolderArchiveTest-5ADEF355-…`（2026-12-08 17:47）、`LabArchive-edit-C0FADE34-…`（2026-12-12 03:35），另有 47 个 `LabArchiveReading-*`（来自 `mac/DeskPrototype/Room`，与 Classic 保存路径无关）。本会话全部运行未新增；本卡不删除、不改动用户临时目录内容。
- **OBS-06**　立项日失败（协调回调未进入、`NSCocoaErrorDomain 512`）在本会话普通桌面会话未复现，根因仍未确定；未在 ssh、launchd 后台等非桌面会话复跑。建议后续在需要解释历史失败时另开独立调查卡，不阻塞本卡出口条件（出口条件限定「普通 Mac 会话」）。
- **OBS-07**　应用不提供应用内恢复接口，仅提供「在访达打开备份夹」（`mac/ArchiveApp.swift:336-341`）；恢复由用户在文件层面完成，本卡按此实测恢复后重开。

## 6. 未验范围

- MAC-02 `--preview-copy-self-test` 不在本卡范围，未运行；本卡未使用任何剪贴板（含命名剪贴板），不据此签 MAC-02。
- 界面层取消对话框未启动图形界面（代码显示「取消」按钮仅关闭确认面板、不调用 `saveOriginal`，`mac/ArchiveDocumentEdit.swift:353`）；本卡以写入方中止覆盖保存开始后的取消路径。
- 文件提供程序（iCloud/Dropbox 等）下的协调行为、跨卷（非同卷）替换未验。
- 非桌面会话（ssh、launchd 后台）下的协调行为未验；立项日失败根因未确定。
- 完整 Xcode 工程级构建（仅 Command Line Tools）、WinUI 与 Windows 实机、Room 原型界面、第 27 节性能与稳定性门槛未验。
- 未使用任何真实实验目录（按规则禁止）；未改动用户实验、凭据或个人配置。

## 7. 可复跑命令（精确，脱敏后）

```sh
SNAP="$REPO/构建/工作站-M0/BASE-01/20261215-snapshot-v1"
WORK="$REPO/构建/工作站-M0/MAC-01/MAC-01-review-01"; mkdir -p "$WORK/restore"
(umask 000 && tar -xzf "$SNAP/source-snapshot.tar.gz" -C "$WORK/restore")
python3 "$REPO/docs/workstation/evidence/MAC-01/MAC-01-review-01/mac01r_compare.py" "$SNAP" "$WORK/restore" "$REPO"
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --check-layout)
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --output "$WORK/Classic.app")
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --output "$WORK/Classic2.app")
/usr/bin/codesign --verify --strict "$WORK/Classic.app"
"$WORK/Classic.app/Contents/MacOS/LabArchive" --folder-self-test; echo "exit=$?"
swiftc -O "$REPO/docs/workstation/evidence/MAC-01/MAC-01-review-01/mac01r-coord-probe.swift" -o "$WORK/mac01r-coord-probe"
"$WORK/mac01r-coord-probe" "$WORK/probe-run1"
xcrun --sdk macosx swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
  -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
  "$WORK"/restore/mac/*.swift \
  "$REPO/docs/workstation/evidence/MAC-01/MAC-01-review-01/mac01r-save-harness.swift" -o "$WORK/mac01r-save-harness"
"$WORK/mac01r-save-harness" "$WORK/run-all" all; echo "exit=$?"
for c in R1 R2 R3 R4 R5 R6 R7; do "$WORK/mac01r-save-harness" "$WORK/run-$c" "$c"; echo "case=$c exit=$?"; done
```

最后成功的命令及退出码：`$WORK/Classic.app/Contents/MacOS/LabArchive --folder-self-test` 退出 0（两次）；
`$WORK/mac01r-save-harness $WORK/run-all all` 退出 0；逐用例 R1–R7 退出码均为 0；
`python3 docs/workstation/check.py --sync` 与 `python3 docs/workstation/check.py` 退出 0。

## 8. 证据清单（相对 `docs/workstation/`）

| 文件 | 内容 |
|---|---|
| `evidence/MAC-01/MAC-01-review-01/REVIEW-PLAN.md` | 执行前写定的判定口径 |
| `evidence/MAC-01/MAC-01-review-01/01-pre-state.txt` | 验收前 HEAD/分支/索引/状态/散列/会话/工具链 |
| `evidence/MAC-01/MAC-01-review-01/02-snapshot-restore.txt` | 自写比对：归档哈希、成员审计、恢复 vs 清单、恢复 vs 工作副本 |
| `evidence/MAC-01/MAC-01-review-01/03-build-sign-version.txt` | 两次构建、签名、版本、产物散列 |
| `evidence/MAC-01/MAC-01-review-01/04-folder-self-test.txt` | `--folder-self-test` 两次运行、退出码与临时目录前后清点 |
| `evidence/MAC-01/MAC-01-review-01/05-coordination-probe.txt` | 自写探针三次运行与立项日日志对照 |
| `evidence/MAC-01/MAC-01-review-01/06-harness-compile.txt` | 独立 harness 编译命令与退出码 |
| `evidence/MAC-01/MAC-01-review-01/07-harness-all.txt` | 7 用例 84 断言完整输出与整体退出码 |
| `evidence/MAC-01/MAC-01-review-01/08-harness-per-case-exit.txt` | 逐用例断言数、FAIL 行数与退出码 |
| `evidence/MAC-01/MAC-01-review-01/09-build-harness-rerun.txt` | 未修改的施工 harness 在本会话目录重跑（交叉核对） |
| `evidence/MAC-01/MAC-01-review-01/10-first-run-failure-review.txt` | F1–F4 独立复核 |
| `evidence/MAC-01/MAC-01-review-01/11-worktree-and-evidence-unchanged.txt` | 验收后仓库、施工证据与恢复副本一致性；末尾附专属临时目录清理记录与最终 `check.py`／`--baseline` 结果 |
| `evidence/MAC-01/MAC-01-review-01/mac01r_compare.py` | 自写快照比对工具 |
| `evidence/MAC-01/MAC-01-review-01/mac01r-coord-probe.swift` | 自写文件协调探针源 |
| `evidence/MAC-01/MAC-01-review-01/mac01r-save-harness.swift` | 自写保存路径 harness 源 |

## 9. 接续与回退

- 接续：MAC-01 置 DONE，`current` 指向 MAC-02（前置 BASE-01 已 DONE）；REF-01、ADR-01 前置同样已满足，可并行推进。
  IO-01 依赖 MAC-01 与 STORE-01，STORE-01 仍为 TODO，故 IO-01 尚未就绪。建议 IO-01 的 T04 故障注入覆盖 OBS-03 的检查—替换窗口。
- 回退：删除 `docs/workstation/evidence/MAC-01/MAC-01-review-01/` 与 `构建/工作站-M0/MAC-01/MAC-01-review-01/`；
  把 `tasks.json` 中 MAC-01 的 `reviewer` 清空、`state` 恢复为 REVIEW、`current` 保持 MAC-01 后运行 `python3 docs/workstation/check.py --sync`。
  施工证据与 BASE-01 快照按要求保留，不触碰。
- 专属临时目录：本会话自建的 `构建/工作站-M0/MAC-01/MAC-01-review-01/`（29M）已在全部复验完成后删除，清理记录见 11；
  全部复验命令可由第 7 节从 BASE-01 快照重建。
