# MAC-01 施工记录（工单 MAC-01-build-01）

- 卡号：MAC-01　原件写入复验　阶段 M0　职责 存储
- 工单：MAC-01-build-01　负责人：CodeBuddy M4 xhigh d6ca2ccd-f6ee-48bf-be45-f26f42067343
- 日期：2026-12-15　结论：施工完成，交付独立验收（本卡自检不签 DONE）
- 前置：BASE-01 已由工单 BASE-01-review-01 独立验收 DONE

## 1. 范围与改动边界

只读对象：`mac/OriginalSave.swift`、其调用端（`mac/SelfTest.swift`、`mac/ArchiveApp.swift`、`mac/ArchiveDocumentEdit.swift`、`mac/FolderArchive.swift`）、`qa/build-mac-candidate.py`、立项日 `docs/workstation/evidence/`。

本次**未修改任何正式源码**（`mac/`、`qa/`、`fixtures/`、`win/`、原型、`check.py` 全部未动），未提交、未推送、未发布、未切换或重置分支、未改索引、未安装依赖、未改系统权限。

本次新增（可全部删除回退）：

- `docs/workstation/evidence/MAC-01/MAC-01-build-01/`（本卡证据与两个隔离测试源文件）
- 专属临时目录 `$MAC01WORK`（`mktemp -d -t mac01-build01`，不在仓库内）
- `docs/workstation/tasks.json` 中仅 MAC-01 一张卡的字段、`docs/workstation/HANDOFF.md` 顶部一条记录、由 `check.py --sync` 生成的 `STATUS.md`

全程只用合成数据；未打开、枚举、上传或改动用户实验目录、凭据或个人配置；未使用系统通用剪贴板（仅立项日同码探针使用其自带的唯一命名板 `labplan.<UUID>`，见第 7 节）；权限负测只 chmod 本卡自建的临时文件与临时目录。

## 2. 环境、会话与来源

| 项 | 实测值 |
|---|---|
| 系统 | macOS 27.2.1（26B131）arm64 |
| 工具链 | Apple Swift 6.4（swiftlang-6.4.0.34.1），Xcode Command Line Tools；无完整 Xcode |
| 会话 | `launchctl managername = Aqua`；`/dev/console` 属主 = 当前用户；WindowServer 运行；无 SSH_CONNECTION/SSH_TTY |
| 进程权限 | uid=501，euid=uid，未提权、未索取额外权限；应用 ad-hoc 签名、无 entitlements、TeamIdentifier=not set |
| 源码来源 | 已验收 BASE-01 快照 `构建/工作站-M0/BASE-01/20261215-snapshot-v1/source-snapshot.tar.gz`，归档整体 SHA-256 `a6e4d6aa70367616c28de1900243d8ee2aac6dcecc9e9801aad66bb09e214aad` |
| 恢复 | 129 个文件，missing 0 / extra 0 / 散列·权限·大小不符 0，`RESTORE VERIFIED OK`、`VERIFY OK` |
| 与工作副本一致性 | 恢复副本 22 个 `mac/*.swift` 与当前工作副本逐文件 SHA-256 全部相同（含两处本地改动与未跟踪原型所在目录） |
| 产物 | Classic 1.0.5 / 110，ad-hoc 签名，`codesign --verify --strict` 退出 0；同路径二次构建散列一致 `d35d6c33…` |

## 3. 可复跑命令（精确）

以下命令从仓库根执行；`$WORK`（日志中脱敏写作 `$MAC01WORK`）为任意新建空目录（`mktemp -d`），`$SNAP` 为快照目录。

```sh
# 3.1 从已验收快照在全新目录复建 Classic
SNAP="$PWD/构建/工作站-M0/BASE-01/20261215-snapshot-v1"; WORK=$(mktemp -d -t mac01-build01)
(cd "$SNAP" && shasum -a 256 -c snapshot.sha256)
python3 "$SNAP/restore_snapshot.py" "$SNAP/source-snapshot.tar.gz" "$WORK/restore" --manifest "$SNAP"
python3 "$SNAP/verify_snapshot.py" "$WORK/restore" "$SNAP"
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --check-layout)
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --output "$WORK/Classic.app")
/usr/bin/codesign --verify --strict "$WORK/Classic.app"

# 3.2 独立文件协调探针（本卡新增源文件在证据目录）
swiftc -O docs/workstation/evidence/MAC-01/MAC-01-build-01/mac01-coord-probe.swift -o "$WORK/mac01-coord-probe"
mkdir -p "$WORK/probe-run"; "$WORK/mac01-coord-probe" "$WORK/probe-run/coorddir"

# 3.3 应用自检（真实普通桌面会话）
"$WORK/Classic.app/Contents/MacOS/LabArchive" --folder-self-test; echo "exit=$?"

# 3.4 隔离 harness：与同一份 mac 源一起编译，实际走 ArchiveOriginalSave
E=docs/workstation/evidence/MAC-01/MAC-01-build-01
xcrun --sdk macosx swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
  -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
  "$WORK"/restore/mac/*.swift "$E/mac01-save-harness.swift" -o "$WORK/mac01-save-harness"
"$WORK/mac01-save-harness" "$WORK/run-all" all; echo "exit=$?"
for c in C1 C2 C3 C4 C5 C6 C7; do "$WORK/mac01-save-harness" "$WORK/run-$c" "$c"; echo "case=$c exit=$?"; done
```

## 4. 步骤 1 结果：复建、探针与旧日志比较

- 恢复、校验、构建、签名全部退出 0（见 02、03、04）。
- 独立文件协调探针（05）：普通读写 `true`；主线程同步协调 **回调进入、无错误、13 ms**；后台队列 5 秒超时保护下 **回调进入、未超时、1 ms**；协调读取回调进入。立项日同码探针本次输出 `coordination callback: true no error 0`。
- 与立项日两次旧日志分别比较见 07：`evidence/mac.txt`（Classic）与 `evidence/compare.txt`（Head + Classic）均在「无法协调原文件的写入，未覆盖。」处中断、退出码 2；本次同一断言通过、退出码 0。立项日失败点**未在本卡普通桌面会话复现**。

## 5. 步骤 2 结果：`--folder-self-test` 与补充测试

| 运行 | 命令 | 退出码 | 首个失败点 | 后续未达断言 |
|---|---|---|---|---|
| 第 1 次 | `LabArchive --folder-self-test` | 0 | 无 | 无（7 段 PASS 全部输出） |
| 第 2 次 | 同上 | 0 | 无 | 无 |

输出见 06。合成夹具、两个同名异路径文件与独立备份目录的覆盖由补充 harness 承担（见第 6 节）；`--folder-self-test` 自身使用其内置夹具，不接受外部夹具目录。

## 6. 步骤 2/3 结果：隔离 harness（实际经过原应用保存路径）

harness 与恢复副本的 22 个 `mac/*.swift` 一起编译（`-D LAB_DESK_ROOM` 仅去掉 `@main` App 入口），断言全部通过 `ArchiveOriginalSave.run / openSnapshot / availableBackupDirectory`、`ArchiveEditable.load`、`FolderArchive.index`，未复写写入逻辑。夹具：合成 CSV、`档案/实验甲/结果.csv` 与 `档案/实验乙/结果.csv`（同名异路径）、旁证文件、根目录外同名文件；每个用例自建独立子目录，备份落在各用例自己的 `.实验档案备份`。

| 用例 | 策略 | 覆盖 | 断言 | 单独运行退出码 |
|---|---|---|---|---|
| C1 | 默认不写 | 只读索引+打开快照不改字节、不建备份夹、备份发现为空 | 10/10 | 0 |
| C2 | 明确允许才写 | 合法回写、写前备份逐字节、目标与非目标哈希、权限保留 | 13/13 | 0 |
| C3 | 冲突不覆盖 | 过期版本冲突、暂存期外部写入；目标保留外部字节、不新增备份 | 10/10 | 0 |
| C4 | 备份可恢复 | 备份字节、恢复后哈希与重开内容、备份未被改动、再次保存独立备份 | 9/9 | 0 |
| C5 | 取消（写入方中止） | 目标不变、无备份、无暂存与私有工作目录 | 6/6 | 0 |
| C6 | 越界链接拒绝 | 源为符号链接、备份夹为链接、目标在根外；根外无新增文件 | 10/10 | 0 |
| C7 | 无权写入拒绝 | 0444 只读文件、0500 只读目录、多硬链接；字节不变 | 12/12 | 0 |

合计 70 条断言，失败 0；`all` 运行退出码 0（08、09）。四项策略的输入、调用、预期、结果与原始退出码见 08 与 09；**命令成功不等于断言通过**：每条断言单独打印 PASS/FAIL，进程退出码仅在全部断言通过时为 0。

### 6.1 harness 首轮失败与判定（保留原始失败证据）

首轮运行（原始输出保留在 10）出现 12 条 FAIL、退出码 2。逐项取证后判定**全部为 harness 侧期望或基线错误，不是应用写入路径缺陷**，且未通过修改应用源码或写入策略来消除：

1. 「无暂存残留」8 处：harness 扫描的是每用户临时目录，其中已存在一个 `LabArchive-edit-C0FADE34-…`，`ls -laT` 显示其时间戳为 **2026-12-12 03:35:04**，早于本次会话；本次全部运行前后该目录数量不变（09 记录残留 2 个，时间戳分别为 12 月 8 日与 12 月 12 日），即本次运行**未新增任何残留**。修正：改为记录进程启动时的基线集合，只断言「本次新增」为 0。
2. 「备份文件权限 0600」1 处：实测备份文件为 0640。`mac/OriginalSave.swift` 用 `fcopyfile(..., COPYFILE_DATA|COPYFILE_METADATA)` 建立备份，元数据（含权限位）随原件复制；备份夹本身为 0700。期望与实现不符，改为断言「备份文件权限与写前原件一致」。
3. 「错误提示声明未覆盖」3 处：取消场景的错误来自写入方闭包，原文透传为「用户取消保存」；0444 与硬链接场景的应用原文为「原文件没有写入权限，或与别处共用硬链接。请另存副本。」。三种情形实测均**未写入任何字节**。改为断言「错误如实报告且未伪装成功 / 声明未写入或另存」。
4. 「实验甲无备份与暂存残留」1 处：harness 期望的中文文件名排序与 `sorted()` 实际顺序不同，改为集合比较。

以上四项修改只涉及 `mac01-save-harness.swift`（本卡隔离测试），应用源码、`--folder-self-test` 断言与写入策略均未改动；修正后重跑结果见 08、09。

## 7. 观察（不影响本卡通过条件，不代修、不跨任务改公用协议）

- **OBS-01**　`FileManager.default.temporaryDirectory` 取每用户临时目录，**不遵循 `TMPDIR`**（harness 实测 `app-temporary-directory-equals-TMPDIR: false`）。因此「用 `TMPDIR` 把应用自检的临时夹具限制到指定目录」不成立；本卡自检与 harness 的合成夹具落在每用户临时目录（由应用自身创建并清理），harness 的用例夹具则由显式路径固定在 `$MAC01WORK`。影响：隔离实验设计需要按此调整；不涉及写入正确性。
- **OBS-02**　每用户临时目录中存在早于本次会话的两个空目录：`LabArchive-edit-C0FADE34-…`（2026-12-12 03:35）与 `FolderArchiveTest-5ADEF355-…`（2026-12-08 17:47）。本次全部运行（`--folder-self-test` 2 次、harness 整体 5 次与单用例 7 次）未新增残留，说明正常返回路径会清理私有工作目录；异常终止（保存中途退出/崩溃）可能遗留。本卡不删除、不改动用户临时目录内容，仅登记。
- **OBS-03**　写入方闭包抛出的错误按原文透传，不统一附加「未覆盖」字样；应用自身产生的拒绝信息有的写作「请另存副本」。实测三种情形均未写入任何字节，行为安全；仅提示文案一致性建议。
- **OBS-04**　备份文件权限位随原件元数据（实测 0640），备份夹为 0700。若原件权限过宽，备份文件权限位同样较宽，但受 0700 备份夹保护。

立项日失败（`NSCocoaErrorDomain 512`、协调回调未进入）在本卡普通桌面会话**未复现**，因此**不新建缺陷报告，MAC-01 的写入路径不置 BLOCKED**。

## 8. 未测范围

- MAC-02 `--preview-copy-self-test` 不在本卡范围，未作为验收运行；立项日同码探针顺带显示命名板本次可用（`board: true same: true`），**不据此签 MAC-02**。
- 立项日失败环境的根因未验证：本卡只在 Aqua 普通桌面会话取证，未在 ssh、launchd 后台或其他会话类型下复跑，不能断言立项日失败的机制。
- 未验：完整 Xcode 工程级构建（仅 Command Line Tools）、WinUI 与 Windows 实机、Room 原型界面、文件提供程序（iCloud/Dropbox 等）下的协调行为、第 27 节性能与稳定性门槛。
- 「取消」以写入方抛错代理，未覆盖界面层取消对话框（本卡不启动图形界面）。
- 未使用任何真实实验目录；未做跨卷（非同卷）替换。

## 9. 下一步与回退

- 下一步（独立验收）：从 BASE-01 快照独立恢复到**另一个**全新目录，重跑第 3 节全部命令；核对 C2/C3/C4 的备份字节、非目标文件哈希、冲突后内容，并确认原分支、HEAD、索引与工作副本无变更；核对 10 中的首轮失败确为 harness 侧期望错误。
- 回退：删除 `docs/workstation/evidence/MAC-01/MAC-01-build-01/` 与 `$MAC01WORK`；把 `tasks.json` 中 MAC-01 恢复为 `state=TODO`、`owner=""`、`evidence=[]`、`resume` 复原后运行 `python3 docs/workstation/check.py --sync`；`HANDOFF.md` 保留本次记录（历史不删）。
- 本次施工结束前已删除专属临时目录 `$MAC01WORK`（其中的恢复副本、两份 Classic.app、探针与 harness 二进制、用例夹具和原始日志均为本次生成，原始日志已脱敏归入本目录）；每用户临时目录中本次运行产生的夹具由应用自行清理，未新增残留。

## 10. 证据清单（相对 `docs/workstation/`）

| 文件 | 内容 |
|---|---|
| `evidence/MAC-01/MAC-01-build-01/WORKLOG.md` | 本文件 |
| `evidence/MAC-01/MAC-01-build-01/01-env-and-session.txt` | 系统、工具链、会话与进程权限 |
| `evidence/MAC-01/MAC-01-build-01/02-snapshot-restore.txt` | 快照哈希、恢复与独立校验 |
| `evidence/MAC-01/MAC-01-build-01/03-mac-sources-vs-workcopy.txt` | 恢复副本 mac 源与工作副本逐文件散列 |
| `evidence/MAC-01/MAC-01-build-01/04-build-sign-version.txt` | 构建、签名、版本、harness 编译 |
| `evidence/MAC-01/MAC-01-build-01/05-coordination-probe.txt` | 本卡新探针与立项日探针同码复跑 |
| `evidence/MAC-01/MAC-01-build-01/06-folder-self-test.txt` | 自检两次运行与退出码 |
| `evidence/MAC-01/MAC-01-build-01/07-legacy-log-comparison.txt` | 与 mac.txt、compare.txt 分别比较 |
| `evidence/MAC-01/MAC-01-build-01/08-harness-all.txt` | harness 7 用例 70 断言完整输出 |
| `evidence/MAC-01/MAC-01-build-01/09-harness-per-case-exit.txt` | 逐用例退出码与临时目录残留清点 |
| `evidence/MAC-01/MAC-01-build-01/10-harness-first-run.txt` | harness 首轮原始失败输出（保留） |
| `evidence/MAC-01/MAC-01-build-01/11-worktree-unchanged.txt` | 施工后分支、HEAD、状态与 baseline |
| `evidence/MAC-01/MAC-01-build-01/mac01-coord-probe.swift` | 独立文件协调探针源文件 |
| `evidence/MAC-01/MAC-01-build-01/mac01-save-harness.swift` | 隔离保存路径 harness 源文件 |

证据中的路径已脱敏：`$REPO` = 仓库根，`$MAC01WORK` = 本卡专属临时目录，`$USERTMP` = 每用户临时目录，`USER` = 当前用户名。
