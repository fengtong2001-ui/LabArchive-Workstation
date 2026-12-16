# BASE-01-review-01　独立验收矩阵与结论

- 工单：BASE-01-review-01　角色：独立验收员（不修复、不改测试、不改制品、不改施工记录）
- 复核人（签署）：CodeBuddy M4 xhigh　67636ec5-c5e4-413b-ae50-f91d355a8bb5
- 被验对象：BASE-01（施工工单 BASE-01-build-02，负责人 9a3c3497-adf1-4f6e-b434-53ebbb9ae153）
- 日期：2026-12-15　分支 main　HEAD c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0
- 判定标准：见同目录 [REVIEW-PLAN.md](REVIEW-PLAN.md)（执行前写入）
- 结论：**全部必过条件通过，BASE-01 置 DONE，下一就绪项 MAC-01**
- 路由：ROUTE=PASS

## 1. 判定口径

本会话独立从任务原表、工单与原始输入得出结论；施工报告只用于定位。所有数据在本会话新建的临时目录
重新计算，未照抄施工结论。比对工具为本会话自写的 `indep_compare.py`，与施工交付的 `verify_snapshot.py`
交叉验证；构建、签名、测试均在本会话的恢复副本上独立重跑。

判定标准修订（执行后记录，不回改 REVIEW-PLAN.md）：REVIEW-PLAN 的 C5 原写「其余为 0644」，实测
快照内有 47 个文件为 0600（mac 与 qa 的源文件及资源）。这是原工作副本本身的权限，快照忠实保留，
清单、工作副本、恢复副本三者一致，故 C5 仍按「与清单一致」判定通过；该假设的更正不影响任何必过条件。

## 2. 验收矩阵

| 编号 | 断言 | 期望 | 实测 | 退出码 | 结论 | 证据 |
|---|---|---|---|---|---|---|
| A1 | 看板校验 | OK | `OK 32 tasks, 104 cases, current BASE-01` | 0 | 通过 | 01 |
| A2 | 立项日清单一致 | MATCH 122 | `BASELINE MATCH 122 listed files` | 0 | 通过 | 01、07 |
| A3 | 工具链 | swiftc/xcrun/codesign/dotnet 可用 | Swift 6.4、xcrun swiftc 可用、codesign 可用、dotnet 8.0.428（不在 PATH，用 `$HOME/.dotnet/dotnet`） | 0 | 通过 | 01 |
| B1 | 归档整体哈希 | 与 snapshot.sha256 一致 | 系统 shasum 独立计算 `a6e4d6aa…214aad`，`OK` | 0 | 通过 | 02 |
| B2 | 归档成员安全 | 无穿越/链接/非常规/setuid，属主归零 | 129 成员、129 唯一路径、problems 0、uid/gid=0、uname/gname 空、PAX 仅 path(7) | 0 | 通过 | 02、08 |
| B3 | 两份清单互相一致 | 路径与散列全等 | 129/129，only-in 0，散列分歧 0 | 0 | 通过 | 02 |
| B4 | 快照源码集合等于立项日清单 | 122 键集合与散列全等 | manifest∩baseline=122，散列差异 0，baseline 缺 0；另有 7 个根级说明 | 0 | 通过 | 02 |
| C1 | 可从归档恢复 | 恢复成功并自校验 | 恢复 129，`RESTORE VERIFIED OK`，missing/extra/mismatch 均 0 | 0 | 通过 | 03 |
| C2 | 恢复副本与原工作副本逐项一致 | 0 差异 | 自写比对：only-in-restore 0、未解释多余 0、散列/权限/大小不符 0、符号链接 0、仅恢复副本有的目录 0 | 0 | 通过 | 03 |
| C2b | 白名单源码目录无漏收 | 排除项可解释 | 白名单目录内多余 132 个，全部为 win 的 bin(93)/obj(39)，UNEXPLAINED 0 | 0 | 通过 | 03 |
| C3 | 系统工具复核清单 | 全部 OK | `shasum -a 256 -c` 129 行 OK | 0 | 通过 | 03 |
| C4 | 结构无异常 | 无符号链接/非常规文件 | 符号链接 0、非常规 0 | 0 | 通过 | 03 |
| C5 | 权限位 | 与清单一致 | 0644×80、0600×47、0755×2（可执行位 2 个：`mac/DeskPrototype/build.sh`、`mac/DeskPrototype/Room/build.sh`） | 0 | 通过 | 03 |
| D1 | 内容篡改可检出 | 两套工具均报差异 | 自写工具与交付脚本均报 `mac/ArchiveApp.swift` 散列不符 | 1 | 通过 | 04 |
| D2 | 缺件可检出 | 两套工具均报缺失 | `MISSING qa/main.swift` | 1 | 通过 | 04 |
| D3 | 权限位变化可检出 | 两套工具均报权限不符 | `win/README.md` 0644→0755 检出 | 1 | 通过 | 04 |
| D4 | 多余文件可检出 | 两套工具均报多余 | `EXTRA mac/extra-not-in-manifest.swift` | 1 | 通过 | 04 |
| D5 | 非空目标被拒绝 | 拒绝且不覆盖 | `target directory is not empty`，原有文件保留 | 1 | 通过 | 04 |
| D6 | 被改动归档被拒绝 | 拒绝 | `archive sha256 mismatch` | 1 | 通过 | 04 |
| D7 | `../` 成员被拒绝且不逃逸 | 拒绝、无逃逸 | `unsafe member path: ../escaped.txt`，目标内外均无文件生成 | 1 | 通过 | 04 |
| D8 | 绝对路径成员（验收方加测） | 拒绝 | `unsafe member path`，无逃逸 | 1 | 通过 | 04 |
| D9 | 符号链接成员（验收方加测） | 拒绝 | `link member refused` | 1 | 通过 | 04 |
| D10 | setuid 成员（验收方加测） | 拒绝 | `setuid/setgid member refused` | 1 | 通过 | 04 |
| E1 | 构建输入完整 | PASS | `PASS build inputs: 22 Swift sources, one app entry point, app icon, 3 Office templates, 3 ImageJ macros and separate plist` | 0 | 通过 | 05 |
| E2 | Classic 构建 | 成功、arm64 | 两次成功，Mach-O 64-bit arm64，4789232 字节 | 0 | 通过 | 05 |
| E3 | Classic 产物散列 | 可解释 | 同路径两次散列一致 `f24cf906…`；与 build-02 记录 `9a80151f…` 不同，根因已定位并在同路径长度下逐字节复现（0 字节差异），见 06 | 0 | 通过（附限制） | 05、06 |
| E4 | Classic 版本与签名 | 1.0.5/110、ad-hoc、verify 通过 | 1.0.5 / 110 / `local.labarchive.zh.folders.v1` / minos 13.0；`Signature=adhoc`、`flags=0x2(adhoc)`、`TeamIdentifier=not set`；`codesign --verify --strict` | 0 | 通过 | 05 |
| E5 | Room `--qa` 构建 | 成功 | 三次成功，Mach-O arm64，9343456 字节 | 0 | 通过 | 05 |
| E6 | Room 版本与签名 | 0.23/23、ad-hoc、verify 通过 | 0.23 / 23 / `local.labarchive.spatialdesk.qa`；ad-hoc；`codesign --verify --strict` | 0 | 通过（散列附限制） | 05、06 |
| E7 | 可移植核心复跑 | 失败 0、跳过 0、退出码 0 | 离线还原 2 个项目成功；`失败 0，通过 55，已跳过 0，总计 55` | 0 | 通过 | 05 |
| E8 | 不假报 WinUI | 显式记未验 | 未运行 WinUI；核实 `LabArchive.App` 目标 `net8.0-windows10.0.19041.0` 且解决方案引用 0 处 | — | 通过 | 05 |
| F1 | 分支与 HEAD 未变 | 与验收前相同 | `main` / `c0ee3e87…`，diff 无输出 | 0 | 通过 | 07 |
| F2 | 索引未变 | 逐行相同 | `git ls-files -s` 100 条，diff 无输出 | 0 | 通过 | 07 |
| F3 | 工作树未变 | 仅本会话新增证据 | `git status` 差异仅 2 个 `BASE-01-review-01/` 文件；`--baseline` 仍 MATCH | 0 | 通过 | 07 |
| F4 | 原树对清单无未解释差异 | 0 | 自写比对：missing 0、未解释多余 0、散列/权限/大小不符 0（允许前缀由本会话独立列定） | 0 | 通过 | 07 |
| G1 | 任务原表状态 | REVIEW、证据齐备 | 验收前 state=REVIEW、owner 为施工员、7 条证据路径全部存在 | 0 | 通过 | 01 |
| G2 | 看板同步 | `--sync` 后无参检查通过 | 见本文件第 6 节 | 0 | 通过 | — |
| G3 | 交接含未验范围 | 记录未测与回退 | HANDOFF 2026-12-15 条目含未验项与回退 | — | 通过 | — |
| G4 | 校验器与快照未被改 | 散列不变 | `check.py` 与快照 8 个文件散列与验收前完全相同 | 0 | 通过 | 07 |
| 附加 | 施工窗口内源文件未改动 | 0 个文件 | 129 个文件 mtime 最晚 2026-12-13 23:37；窗口内 0 | — | 通过 | 09 |
| 附加 | 自检断言未被削弱 | 与 HEAD 一致 | `OriginalSave.swift`、`SlideClickPreview.swift`、`SelfTest.swift`、`FolderArchive.swift`、`OfficePreviewCopy.swift` 与 HEAD 完全一致 | 0 | 通过 | 09 |
| 附加 | 快照隐私审查 | 无密钥/个人路径/真实实验 | 归档成员中个人路径 0、邮箱 0、私钥/密钥/口令 0；build-02 所称 2 处 token 命中复核为误报 | 0 | 通过 | 08 |

必过条件汇总：两套 Mac 构建通过（E2、E5）；清单未解释差异为零（B3、B4、C2、F4）；篡改/缺件可检出（D1–D10）；
原树未变（F1–F4、G4）。**全部通过。**

## 3. 缺陷与观察

### DEF-01（文档完整性，非阻塞，不返工）

- 位置：`构建/工作站-M0/BASE-01/20261215-snapshot-v1/RESTORE.md` 第 9 节；`docs/workstation/evidence/BASE-01/BASE-01-build-02/WORKLOG.md` 第 4、7 节。
- 现象：两款 Mac 可执行文件会把构建时的绝对源文件路径写入产物（`mac/OriginalSave.swift` 的 `#file`：
  Classic 仅写入路径长度常量 `mov w2, #len`；Room 写入完整路径字符串），`LC_UUID` 与 ad-hoc 签名哈希随之变化。
  因此同一快照在不同绝对路径下重建，产物散列必然不同。
- 最小复现：在任意两个长度不同的目录恢复同一归档并执行 `python3 qa/build-mac-candidate.py --output <新路径>`，
  比较 `Contents/MacOS/LabArchive` 的 SHA-256 与 `otool -tv` 中 `mov w2, #imm` 的立即数。
- 预期：恢复说明应披露该性质，避免后续复核把路径差异误判为基线损坏。
- 实际：未披露；build-02 只记录了同一路径下的一致散列。
- 判定：**不构成快照缺陷，也不影响任何必过条件**。理由：源文件 129 项与原工作副本逐项一致；同路径构建完全确定；
  在路径长度相同的条件下本会话逐字节复现了 build-02 的 Classic 产物（0 字节差异）；
  且该性质源于应用源码与构建脚本，BASE-01 不得修改应用源码。修复需要改动被验对象，本验收会话不得代改。
- 建议（交下一卡或文档维护时处理）：在 RESTORE.md「未覆盖范围」补记「产物散列依赖构建绝对路径；
  跨目录重建只能比较源文件清单与构建是否通过，不能比较可执行文件散列」。
- 复测要求：补记后无需重跑构建；仅需核对文档与本条一致。

### OBS-01（观察，已脱敏）

`fixtures/复制预览.docx` 含 `dc:creator` 字段、`fixtures/复制预览.pptx` 含 `cp:lastModifiedBy` 字段（值长度均为 11 字符）。
本会话不记录字段值。两文件均为 git 已跟踪的既有夹具（`baseline.json` 已收录），生成脚本 `qa/create-copy-fixtures.py`
不写作者字段，字段来自其原始模板；非本次施工引入，也不属于用户实验原件。

### OBS-02（观察）

`restore_snapshot.py` 在校验归档整体哈希之前就会创建目标目录，被拒绝后会留下一个空目录（不写任何文件、不覆盖）。
再次向同一路径恢复会因「目标非空」被拒。属可用性瑕疵，不影响安全性与判定。

### OBS-03（观察）

本卡两处已跟踪本地改动（`mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift`）的 mtime 分别为 2026-12-10 与 2026-12-13，
早于 BASE-01；`baseline.json` 记录的正是这两个改动后的散列，与 HANDOFF 2026-12-14 条目一致。

## 4. 未测范围与平台缺口（单列，不计为本卡失败）

- **MAC-01 / MAC-02**：两款应用的 `--folder-self-test` 与 `--preview-copy-self-test` 不在本卡范围，本会话未运行；
  立项日两项失败保持原状，未据此判定通过或失败。
- **WinUI 与 Windows 实机**：本机无 Windows 环境；`LabArchive.App` 为 `net8.0-windows10.0.19041.0` 且不在解决方案内。未验，不假报。
- **Xcode 工程级构建**：`xcodebuild` 不可用（仅 Command Line Tools）；两套构建走 `xcrun swiftc`，与立项日路径一致。
- **快照不含 `.git` 元数据**：不能重建分支历史，只恢复文件内容与权限位。
- **跨绝对路径的产物逐字节一致**：受 DEF-01 所述性质限制，本工具链下不可能；已用同路径长度实验证明等价性。
- **第三方应用与参考软件**：不在本卡范围。

## 5. 允许变化的产物与回退

本会话新增（均在本卡授权路径内）：

- `docs/workstation/evidence/BASE-01/BASE-01-review-01/`（本文件、判定标准、自写比对工具与 9 份证据）
- `docs/workstation/tasks.json`（仅 BASE-01 的 state/reviewer/resume/evidence 与 `current`、`updated`）
- `docs/workstation/STATUS.md`（由 `--sync` 生成）
- `docs/workstation/HANDOFF.md`（追加本会话条目）

未改动：任何应用源码、原型、夹具、快照目录、施工证据、校验器、其他任务卡、`.git` 分支与索引。
未提交、未推送、未上传、未发布、未修改系统权限、未安装全局依赖、未联网（.NET 还原指向空目录，依赖命中本机缓存）。

回退：删除 `docs/workstation/evidence/BASE-01/BASE-01-review-01/`，并把 tasks.json 的 BASE-01 恢复为
state=REVIEW、reviewer 空、current=BASE-01，再运行 `--sync`。快照与施工证据按要求保留，不删除。
全部恢复、构建、测试与负测均在 `mktemp` 临时目录内进行，删除临时目录即清理。

## 6. 复验命令（本会话实际执行，路径已脱敏）

```sh
python3 docs/workstation/check.py
python3 docs/workstation/check.py --baseline
git rev-parse HEAD && git status --short --branch --untracked-files=all && git ls-files -s

SNAP=<仓库根>/构建/工作站-M0/BASE-01/20261215-snapshot-v1
TMP=$(mktemp -d)
(cd "$SNAP" && shasum -a 256 -c snapshot.sha256)
python3 "$SNAP/restore_snapshot.py" "$SNAP/source-snapshot.tar.gz" "$TMP/restore" --manifest "$SNAP"
(cd "$TMP/restore" && shasum -a 256 -c "$SNAP/manifest-sha256.txt")
python3 docs/workstation/evidence/BASE-01/BASE-01-review-01/indep_compare.py audit-archive "$SNAP/source-snapshot.tar.gz"
python3 docs/workstation/evidence/BASE-01/BASE-01-review-01/indep_compare.py cross-manifest "$SNAP" docs/workstation/evidence/baseline.json
python3 docs/workstation/evidence/BASE-01/BASE-01-review-01/indep_compare.py compare "$TMP/restore" "$PWD" \
  --allow-extra ".git/" ".build/" "docs/" "AGENTS.md" "构建/" \
  "win/src/LabArchive.Core/bin/" "win/src/LabArchive.Core/obj/" \
  "win/tests/LabArchive.Core.Tests/bin/" "win/tests/LabArchive.Core.Tests/obj/"

cd "$TMP/restore"
python3 qa/build-mac-candidate.py --check-layout
python3 qa/build-mac-candidate.py --output "$TMP/out/Classic.app"
codesign -dv --verbose=4 "$TMP/out/Classic.app"; codesign --verify --strict "$TMP/out/Classic.app"
DESK_QA_DIRECTORY="$TMP/out/room" bash mac/DeskPrototype/Room/build.sh --qa
codesign --verify --strict "$TMP/out/room/RoomQA.app"
mkdir -p "$TMP/out/emptysrc"
(cd win && "$HOME/.dotnet/dotnet" restore tests/LabArchive.Core.Tests/LabArchive.Core.Tests.csproj --source "$TMP/out/emptysrc" --nologo)
(cd win && "$HOME/.dotnet/dotnet" test tests/LabArchive.Core.Tests/LabArchive.Core.Tests.csproj \
   --no-restore --nologo -m:1 -p:UseSharedCompilation=false -nodeReuse:false)
```

负测入口见 [04-negative-tests.txt](04-negative-tests.txt)，产物散列根因分析见 [06-hash-reproducibility.txt](06-hash-reproducibility.txt)。

## 7. 结论与接续

BASE-01 的交付物（独立源码快照、逐文件清单、整体哈希、收集/恢复/比对脚本、恢复说明）在另一个空目录中可独立恢复并复建：
129 个文件与原工作副本逐项一致，两套 Mac 构建通过且版本、签名方式与立项日一致，.NET 可移植核心 55 项通过，
篡改、缺件、权限变化、多余文件、非空目标、被改动归档、路径穿越、绝对路径、符号链接与 setuid 成员全部被检出并拒绝，
原分支、HEAD、索引与全部源码未变。**BASE-01 置 DONE。**

下一就绪项：**MAC-01**（原件写入复验，前置 BASE-01 已满足）。其接续动作按任务原表执行 `--folder-self-test`，
记录退出码与覆盖范围；随后 MAC-02、REF-01、ADR-01 亦已具备前置。

签署：CodeBuddy M4 xhigh　67636ec5-c5e4-413b-ae50-f91d355a8bb5　2026-12-15
