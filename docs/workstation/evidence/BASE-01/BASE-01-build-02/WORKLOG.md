# BASE-01-build-02　施工记录

- 工单：BASE-01-build-02
- 任务：BASE-01　恢复源码基线
- 角色：施工员（CodeBuddy M4 xhigh，负责人标识 9a3c3497-adf1-4f6e-b434-53ebbb9ae153）
- 日期：2026-12-15
- 分支 / HEAD：main / c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0（施工前后相同）
- 结论：第 1–4 步全部完成，可交付独立验收；本卡不自行判 DONE
- 路由：ROUTE=REVIEW

## 1. 前置核对（只读）

| 命令 | 实测 | 退出码 |
|---|---|---|
| `python3 docs/workstation/check.py` | `OK 32 tasks, 104 cases, current BASE-01` | 0 |
| `python3 docs/workstation/check.py --baseline` | `BASELINE MATCH 122 listed files (additions not checked)` | 0 |
| `git rev-parse HEAD` | `c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0` | 0 |
| `git status --short --branch --untracked-files=all` | `M mac/ArchiveApp.swift`、`M mac/SpecialistFormats.swift`、未跟踪 `AGENTS.md`、`docs/`、`mac/DeskPrototype/` | 0 |

环境：macOS 27.2.1 (26B131) arm64；Apple Swift 6.4 (swiftlang-6.4.0.34.1 clang-2100.3.34.1)；
.NET SDK 8.0.428；Python 3.9.6。`xcodebuild` 不可用（仅 Command Line Tools），
`qa/build-mac-candidate.py` 使用 `xcrun swiftc` 与 `/usr/bin/codesign`，不受影响。

上一工单 BASE-01-build-01 的命令执行权限阻碍已解除（`git status` 等命令本次均正常执行）。

## 2. 第 1 步　快照前清单与逐项差异

证据：`pre-branch-head.txt`、`pre-git-status.txt`、`pre-git-status-with-ignored.txt`、
`pre-index-ls-files.txt`（索引 100 条）、`pre-diff-audit.txt`、`pre-content-audit.txt`。

与立项日清单 `evidence/baseline.json` 的逐项对照（实测，非硬编码）：

| 项目 | 实测 |
|---|---|
| baseline.json 条目 | 122 |
| 其中与工作副本磁盘散列不符 | 0 |
| baseline 有而磁盘无 | 0 |
| 磁盘有而 baseline 无（排除 `win/**/bin`、`win/**/obj`） | 0 |
| mac 顶层 `*.swift` | 22（与 `evidence/mac.txt` 的“22 Swift sources”一致） |
| `mac/DeskPrototype/` 文件 | 29（`Room/` 19、`Assets/` 4、Swift 7） |
| qa / fixtures / win / .github | 25 / 3 / 33 / 1 |
| 用户可执行文件 | 2（`mac/DeskPrototype/build.sh`、`mac/DeskPrototype/Room/build.sh`） |
| 符号链接 | 无 |

与 Git HEAD 的差异共 31 条，全部已解释：

- `mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift`：已跟踪文件的本地改动（`git status` 为 ` M`）。
  工作副本散列 `acf6417c…`、`94722ae6…` 与 HEAD blob 散列 `168865e3…`、`34b208f8…` 不同。
  根目录 `SHA256SUMS.txt` 记录的是 HEAD 版本（`mac/ArchiveApp.swift` = `168865e3…`），
  因此该清单不反映这两处本地改动。改动早于本次工作，HANDOFF 2026-12-14 条目已登记。
- `mac/DeskPrototype/` 下 29 个文件：未跟踪的原型文件，HEAD 中不存在。含 `Room/`（App、Check、Files、
  Notebook、Prism、build.sh 及 13 个前端资源）、`Assets/`（`Credits.txt` 版权说明与 3 张贴图）、
  `App.swift`、`Verification.swift`、`Desk.html`、`build.sh`、`desk.css`、`desk.js`。

未解释偏差：**0**。未改写立项日原表。

内容审查（`pre-content-audit.txt`）：密钥模式命中 2 处，均为误报
（`mac/SheetGrid.swift:113` `token:NSObjectProtocol`、`:242` `token=NotificationCenter`）；
个人绝对路径与邮箱命中 0；二进制文件 11 个（3 个合成夹具、3 张原型贴图、2 个图标、3 个 Office 模板）。
`mac/DeskPrototype/Assets/Credits.txt` 记录贴图来源为 Poly Haven CC0 与 scikit-image 示例数据，
非用户实验。未打开、枚举或改动任何用户实验、凭据或个人配置。

## 3. 第 2 步　白名单快照

位置（相对仓库根）：`构建/工作站-M0/BASE-01/20261215-snapshot-v1/`

| 文件 | 内容 |
|---|---|
| `source-snapshot.tar.gz` | 129 个文件的独立归档，4482231 字节 |
| `snapshot.sha256` | 归档整体 SHA-256 = `a6e4d6aa70367616c28de1900243d8ee2aac6dcecc9e9801aad66bb09e214aad` |
| `manifest-sha256.txt` | 逐文件 SHA-256，`shasum -a 256 -c` 可直接核对 |
| `manifest-detail.tsv` | 逐文件 SHA-256、八进制权限位、字节数、mtime |
| `collect_snapshot.py` / `restore_snapshot.py` / `verify_snapshot.py` | 收集、恢复、比对脚本 |
| `RESTORE.md` | 恢复说明、环境前提、负测入口、回退与未覆盖范围 |

白名单：`mac/`、`qa/`、`fixtures/`、`win/`、`.github/`（含未跟踪原型与隐藏文件）+ 7 个根级构建与复验说明
（`README.md`、`从这里开始.md`、`更新公告.md`、`SHA256SUMS.txt`、`.gitignore`、
`mac-core-verification.log`、`preview-verification.log`）。
排除：路径段为 `bin`、`obj`、`__pycache__`、`.build`、`node_modules`、`.git` 的文件，`.DS_Store`、`*.pyc`。
收集器同时拒绝绝对路径、`..` 段、符号链接、硬链接、非常规文件与 setuid/setgid 位。
归档条目 uid/gid 归零、uname/gname 置空，不写入个人身份。129 = 122 源码 + 7 根级说明。

`构建/工作站-M0/` 在本次之前不存在，本次新建，未覆盖任何已有产物。

## 4. 第 3 步　空目录恢复、比对与构建

证据：`restore1-log.txt`、`verify-restore1.txt`、`build-and-rerun-log.txt`、`negative-tests.txt`。

恢复：全新空目录，仅从归档解包，不依赖原工作区路径。
`restore_snapshot.py … --manifest`：归档整体哈希 OK，恢复 129 个文件，listed 129 / restored 129，
missing 0、extra 0、hash/mode/size mismatch 0，`RESTORE VERIFIED OK`，退出码 0。
`verify_snapshot.py` 独立复核：`VERIFY OK: zero unexplained differences`，退出码 0。
`(cd $TMP/restore1 && shasum -a 256 -c manifest-sha256.txt)`：全部 OK，退出码 0。

构建与复跑（cwd 为恢复副本，全部输出落在临时目录）：

| 命令 | 实测 | 退出码 |
|---|---|---|
| `python3 qa/build-mac-candidate.py --check-layout` | `PASS build inputs: 22 Swift sources, one app entry point, app icon, 3 Office templates, 3 ImageJ macros and separate plist` | 0 |
| `python3 qa/build-mac-candidate.py --output $TMP/Classic.app`（第 1 次） | `Built and locally signed candidate` | 未单独捕获（输出经管道送 tail） |
| 同上 `Classic2.app`（第 2 次） | 同上 | 0 |
| 同上 `Classic3.app`（第 3 次） | 同上 | 0 |
| `DESK_QA_DIRECTORY=$TMP/room bash mac/DeskPrototype/Room/build.sh --qa` | 输出 `$TMP/room/RoomQA.app` | 0 |
| 同上 `$TMP/room2`（第 2 次） | 同上 | 0 |
| `codesign --verify --strict`（两套应用） | 通过 | 0 |
| `dotnet restore … --source $TMP/emptysrc` | 两个项目均 Restored | 0 |
| `dotnet test … --no-restore -m:1 -p:UseSharedCompilation=false -nodeReuse:false` | 失败 0、通过 55、已跳过 0、总计 55 | 0 |

产物核对（实测）：

- Classic：`Contents/MacOS/LabArchive`，Mach-O arm64，4789232 字节，三次构建 SHA-256 均为
  `9a80151fcccb053ce6d84f9d9333b4ae7af88f2a2c4ec5cc835feee18403274c`。
  版本 1.0.5 / 110，标识 `local.labarchive.zh.folders.v1`，最低系统 13.0。
- RoomQA：`Contents/MacOS/Room`，Mach-O arm64，9343456 字节，两次构建 SHA-256 均为
  `70cfd8878d3e15c807a8c2b613dac2a35653df4234865ed19d3a32ece77bd437`。
  版本 0.23 / 23，标识 `local.labarchive.spatialdesk.qa`。
- 签名方式：两套应用均由脚本 `codesign --force --sign -` 做 ad-hoc 本地签名，
  `codesign -dv` 显示 `Signature=adhoc`、`flags=0x2(adhoc)`、`TeamIdentifier=not set`，
  `codesign --verify --strict` 退出码 0。与立项日记录一致。

.NET 复跑采用证据中的离线单项目方案，`--source` 指向空目录，依赖全部命中本机 NuGet 全局缓存，
未访问网络，未安装任何新依赖。未运行 WinUI，不假报。

## 5. 负测

证据：`negative-tests.txt`。

| 负测 | 期望 | 实测 |
|---|---|---|
| A 内容篡改（`mac/ArchiveApp.swift` 追加一行） | 检出散列不符 | 检出，退出码 1 |
| B 缺件（删除 `qa/main.swift`） | 检出缺失 | `MISSING qa/main.swift`，退出码 1 |
| C 权限位（`win/README.md` 0644→0755） | 检出权限不符 | 检出，退出码 1 |
| D 多余文件（新增 `mac/extra-not-in-manifest.swift`） | 检出多余 | `EXTRA`，退出码 1 |
| E 恢复目标非空 | 拒绝 | `target directory is not empty`，退出码 1 |
| F 归档被改动 | 拒绝 | `archive sha256 mismatch`，退出码 1 |
| G 归档含 `../escaped.txt` 成员 | 拒绝且不逃逸 | `unsafe member path`，退出码 1，目标目录外未生成文件 |

## 6. 第 4 步　原树未变复核

证据：`post-branch-head.txt`、`post-git-status.txt`、`post-index-ls-files.txt`、
`post-baseline.txt`、`post-verify-worktree.txt`；更新任务原表与交接后再次复核的
`final-branch-head.txt`、`final-git-status.txt`、`final-index-ls-files.txt`、`final-verify-worktree.txt`。

- 分支、HEAD、upstream、ahead/behind、索引条目数与施工前逐行相同（`diff` 无输出）。
- 索引内容 `git ls-files -s` 与施工前逐行相同（`diff` 无输出，100 条）。
- `git status --short --branch --untracked-files=all` 与施工前的差异只有本次新增的
  `docs/workstation/evidence/BASE-01/BASE-01-build-02/*` 证据文件；无新增修改、无删除。
- `python3 docs/workstation/check.py --baseline`：`BASELINE MATCH 122 listed files`，退出码 0。
- `verify_snapshot.py . $SNAP --allow-extra …`：`missing 0`、`unexplained extra 0`、
  `hash/mode/size mismatches 0`，`VERIFY OK`，退出码 0。允许前缀仅登记 `.git/`、`.build/`、`docs/`、
  `AGENTS.md`、`构建/` 与四处 `win/**/bin|obj` 构建输出。

本次允许变化的产物（全部为新增，位于本卡授权路径）：

- `构建/工作站-M0/BASE-01/20261215-snapshot-v1/`（快照、清单、脚本、恢复说明）
- `docs/workstation/evidence/BASE-01/BASE-01-build-02/`（本次证据）
- `docs/workstation/tasks.json`（本卡状态与负责人）、`docs/workstation/STATUS.md`（由 `--sync` 生成）、
  `docs/workstation/HANDOFF.md`（本次交接条目）

未改动：任何应用源码、原型、夹具、既有构建产物、`.git` 索引与分支、校验器、他人任务卡。
未提交、未推送、未上传、未发布、未修改系统权限、未安装全局依赖。

## 7. 失败与未测

真实失败：**无**。本次未复现立项日的两项 Mac 自检失败，因为它们不在本卡范围内：
`--folder-self-test`（原件写入协调）与 `--preview-copy-self-test`（命名剪贴板）属 MAC-01、MAC-02，
按工单保留待验，未为通过修改任何断言。

未测范围：

- 两款 Mac 应用的两条自检断言（MAC-01 / MAC-02），本卡未运行。
- WinUI 与 Windows 实机（本机无 Windows 环境；`LabArchive.App` 目标框架 `net8.0-windows`，不在解决方案内）。
- 快照不含 `.git` 元数据，不能用于重建分支历史，只恢复工作副本的文件内容与权限位。
- `xcodebuild` 不可用，未做 Xcode 工程级构建；本卡两套构建均走脚本（`xcrun swiftc`），与立项日路径一致。
- 第 1 次 Classic 构建的退出码未单独捕获（输出经管道送 tail）。其产物已核对散列与签名，
  且第 2、3 次同命令捕获退出码 0、三次可执行文件散列一致。

## 8. 独立验收入口

```sh
SNAP=<仓库根>/构建/工作站-M0/BASE-01/20261215-snapshot-v1
TMP=$(mktemp -d)
(cd "$SNAP" && shasum -a 256 -c snapshot.sha256)
python3 "$SNAP/restore_snapshot.py" "$SNAP/source-snapshot.tar.gz" "$TMP/restore" --manifest "$SNAP"
python3 "$SNAP/verify_snapshot.py" "$TMP/restore" "$SNAP"
python3 "$SNAP/verify_snapshot.py" <仓库根> "$SNAP" \
  --allow-extra ".git/" ".build/" "docs/" "AGENTS.md" "构建/" \
  "win/src/LabArchive.Core/bin/" "win/src/LabArchive.Core/obj/" \
  "win/tests/LabArchive.Core.Tests/bin/" "win/tests/LabArchive.Core.Tests/obj/"
cd "$TMP/restore"
python3 qa/build-mac-candidate.py --check-layout
python3 qa/build-mac-candidate.py --output "$TMP/Classic.app"
codesign --verify --strict "$TMP/Classic.app"
DESK_QA_DIRECTORY="$TMP/room" bash mac/DeskPrototype/Room/build.sh --qa
codesign --verify --strict "$TMP/room/RoomQA.app"
mkdir -p "$TMP/emptysrc"
(cd win && dotnet restore tests/LabArchive.Core.Tests/LabArchive.Core.Tests.csproj --source "$TMP/emptysrc" --nologo)
(cd win && dotnet test tests/LabArchive.Core.Tests/LabArchive.Core.Tests.csproj \
   --no-restore --nologo -m:1 -p:UseSharedCompilation=false -nodeReuse:false)
```

验收必要条件：两套 Mac 构建必须通过；清单未解释差异必须为零；篡改/缺件副本能检出错误；
原树未变。详细步骤与负测见 `构建/工作站-M0/BASE-01/20261215-snapshot-v1/RESTORE.md`。

## 9. 回退与清理

- 删除 `构建/工作站-M0/BASE-01/20261215-snapshot-v1/` 与
  `docs/workstation/evidence/BASE-01/BASE-01-build-02/` 即撤回本次全部新增产物。
- 恢复、构建、测试与负测全部在 `mktemp` 临时目录内进行，删除临时目录即清理。
- 快照按要求保留，不删除。
- 未产生需要回滚的源树改动。

## 10. 下一步

1. 独立验收会话按第 8 节从同一快照恢复至另一个空目录，自行比对原工作副本清单与全部散列、排除项与权限，
   另做篡改/缺件临时副本，并在干净副本独立重跑两个 Mac 构建、版本/签名与可移植核心，核对原树未变。
2. 验收通过后由验收方置 DONE 并把 current 指向下一就绪项 MAC-01。
3. 下一就绪项：MAC-01（原件写入复验），随后 MAC-02。
