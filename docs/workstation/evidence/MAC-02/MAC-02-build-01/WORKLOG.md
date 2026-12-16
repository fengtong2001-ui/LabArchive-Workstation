# MAC-02 施工记录（工单 MAC-02-build-01）

- 卡号：MAC-02　图片复制复验　阶段 M0　职责 宿主
- 工单：MAC-02-build-01　负责人：CodeBuddy M4 xhigh 17ef18cb-566a-424d-ba38-13d3637bda3c
- 日期：2026-12-15　结论：施工完成，交独立验收（本卡自检不签 DONE）
- 前置：BASE-01 已由工单 BASE-01-review-01 独立验收 DONE；本卡独立于 MAC-01

## 1. 范围与改动边界

只读对象：`mac/SlideClickPreview.swift`（`OfficeImageClipboard`、`PreviewClipboard`）、`mac/ArchiveApp.swift`（`--preview-copy-self-test` 命令入口）、`mac/OfficePreviewCopy.swift`（`verifyOfficePreviewCopyFixture`）、`mac/Preview.swift`（`zipPart`/`sheetList`/`xlsxPreview`）、`qa/build-mac-candidate.py`、`fixtures/`、立项日 `docs/workstation/evidence/`（probe.swift.txt、probe.txt、mac.txt、compare.txt）。

本次**未修改任何正式源码**（`mac/`、`qa/`、`fixtures/`、`win/`、原型、`check.py` 全部未动），未提交、未推送、未发布、未切换或重置分支、未改索引、未安装依赖、未改系统权限、未申请任何系统权限。

本次新增（可全部删除回退）：

- `docs/workstation/evidence/MAC-02/MAC-02-build-01/`（本卡证据与三个隔离测试源文件）
- 专属临时目录 `$MAC02WORK`（`mktemp -d -t mac02-build01`，不在仓库内）
- `docs/workstation/tasks.json` 中仅 MAC-02 一张卡的字段、`docs/workstation/HANDOFF.md` 顶部一条记录、由 `check.py --sync` 生成的 `STATUS.md`

全程只用可重建的合成测试数据；未打开、枚举、上传或改动用户实验目录、凭据或个人配置。

**通用剪贴板：本卡全程未创建、未读取、未写入、未清空 `NSPasteboard.general`。** 所有写入与回读都指向本卡自建的唯一命名板（`labarchive.mac02.probe.*`、`labarchive.mac02.harness.*`、`labarchive.mac02.residue.*`），以及应用自检自身创建的 `labarchive.previewcopy.<UUID>`。该结论由源码静态核实加探针/harness 源码静态核实共同支持（见 04、05、06 的第 0 段）；本卡不对通用剪贴板的内容作任何断言，因为读取它即违反本卡禁令。

## 2. 环境、会话与来源

| 项 | 实测值 |
|---|---|
| 系统 | macOS 27.2.1（26B131）arm64 |
| 工具链 | Apple Swift 6.4（swiftlang-6.4.0.34.1），Xcode Command Line Tools；无完整 Xcode（`xcodebuild` 不可用），SDK 27.0 |
| 会话 | `launchctl managername = Aqua`；`/dev/console` 属主 = 当前用户；WindowServer 运行；无 SSH_CONNECTION/SSH_TTY |
| 进程权限 | uid=501，euid=uid，未提权、未索取额外权限；应用 ad-hoc 签名、无 entitlements、TeamIdentifier=not set |
| 源码来源 | 已验收 BASE-01 快照 `构建/工作站-M0/BASE-01/20261215-snapshot-v1/source-snapshot.tar.gz`，归档整体 SHA-256 `a6e4d6aa…214aad` |
| 恢复 | 129 个文件，missing 0 / extra 0 / 散列·权限·大小不符 0，`RESTORE VERIFIED OK`、`VERIFY OK`、`shasum -c` 129 行 OK |
| 与工作副本一致性 | 恢复副本 22 个 `mac/*.swift` 与当前工作副本逐文件 SHA-256 全部相同（含两处本地改动与未跟踪原型所在目录） |
| 产物 | Classic 1.0.5 / 110，ad-hoc 签名，`codesign --verify --strict` 退出 0；同路径二次构建产物散列一致 `d35d6c33…` |

## 3. 可复跑命令（精确）

以下命令从仓库根执行；`$MAC02WORK`（日志中脱敏）为任意新建空目录（`mktemp -d`），`$SNAP` 为快照目录，`$E` 为本卡证据目录。

```sh
# 3.1 从已验收快照在全新目录复建 Classic
SNAP="$PWD/构建/工作站-M0/BASE-01/20261215-snapshot-v1"; WORK=$(mktemp -d -t mac02-build01)
E="$PWD/docs/workstation/evidence/MAC-02/MAC-02-build-01"
(cd "$SNAP" && shasum -a 256 -c snapshot.sha256)
python3 "$SNAP/restore_snapshot.py" "$SNAP/source-snapshot.tar.gz" "$WORK/restore" --manifest "$SNAP"
python3 "$SNAP/verify_snapshot.py" "$WORK/restore" "$SNAP"
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --check-layout)
(cd "$WORK/restore" && python3 qa/build-mac-candidate.py --output "$WORK/Classic.app")
/usr/bin/codesign --verify --strict "$WORK/Classic.app"

# 3.2 合成夹具与已知 PNG（只读复制恢复副本中的合成 Office 文件）
mkdir -p "$WORK/fixtures"
cp "$WORK"/restore/fixtures/*.pptx "$WORK"/restore/fixtures/*.xlsx "$WORK"/restore/fixtures/*.docx "$WORK/fixtures/"
/usr/bin/unzip -p "$WORK/fixtures/复制预览.pptx" ppt/media/image1.png > "$WORK/known.png"

# 3.3 独立 AppKit 命名板探针（不经过任何业务代码）
swiftc -O "$E/mac02-pasteboard-probe.swift" -o "$WORK/mac02-pasteboard-probe"
"$WORK/mac02-pasteboard-probe" "$WORK/known.png"; echo "exit=$?"

# 3.4 应用自检（真实普通桌面会话）
"$WORK/Classic.app/Contents/MacOS/LabArchive" --preview-copy-self-test "$WORK/fixtures"; echo "exit=$?"

# 3.5 隔离 harness：与同一份 mac 源一起编译，实际走 OfficeImageClipboard.write
xcrun --sdk macosx swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
  -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
  "$WORK"/restore/mac/*.swift "$E/mac02-clipboard-harness.swift" -o "$WORK/mac02-clipboard-harness"
"$WORK/mac02-clipboard-harness" "$WORK/run-all" "$WORK/known.png" all; echo "exit=$?"
for c in C1 C2 C3 C4 C5 C6 C7; do "$WORK/mac02-clipboard-harness" "$WORK/run-$c" "$WORK/known.png" "$c"; echo "case=$c exit=$?"; done

# 3.6 命名板释放时机观察（仅本卡自建命名板）
swiftc -O "$E/mac02-residue-probe.swift" -o "$WORK/mac02-residue-probe"
BN="labarchive.mac02.residue.$(uuidgen)"
"$WORK/mac02-residue-probe" write "$BN" "$WORK/known.png"
"$WORK/mac02-residue-probe" check "$BN" "$WORK/known.png"
```

## 4. 步骤 1 结果：复建、探针与自检

- 恢复、校验、构建、签名全部退出 0（见 02、03）。
- **独立 AppKit 命名板探针**（04）：初始化 `changeCount=0`、`types` 为空；`item.setData(forType: public.png)` 返回 `true`、条目声明类型 `["public.png"]`；`board.writeObjects([item])` 返回 **`true`**、`changeCount=1`；可读类型 `["Apple PNG pasteboard type", "NeXT TIFF v4.0 pasteboard type", "public.png", "public.tiff"]`；回读 715 字节、SHA-256 `ffd66a28…f0676`、**与源逐字节相等**；`string(forType: .string)` 为 nil；退出码 0，两次运行输出逐行相同。探针只声明未覆盖项，不代替业务断言。
- **应用自检**（05）：`--preview-copy-self-test` 三次运行（Classic 两次、Classic2 一次）均输出三段 PASS——只读 Office 内容、选框几何、`PASS named macOS clipboard holds exact PNG; user clipboard untouched`——**退出码均为 0**，输出逐行相同。每用户临时目录 `labarchive-single-*` 运行前后均为 0，无残留。
- 静态核实（05 第 0 段）：自检分支唯一剪贴板调用为 `mac/ArchiveApp.swift:571` 的 `NSPasteboard(name:.init("labarchive.previewcopy."+UUID().uuidString))`；`mac/OfficePreviewCopy.swift` 无任何剪贴板引用；`PreviewClipboard.board`（UI 路径会返回 `.general`）不在自检链路中。

## 5. 步骤 2 结果：隔离 harness（实际经过应用接口）

harness 与恢复副本的 22 个 `mac/*.swift` 一起编译（`-D LAB_DESK_ROOM` 仅去掉 `@main` App 入口），写入断言全部经过 `mac/SlideClickPreview.swift` 的 `OfficeImageClipboard.write`，未复写写入逻辑；读取侧统一用系统 `NSPasteboard` API 读回同一命名板。

| 用例 | 覆盖 | 是否经过应用接口 | 断言 | 单独退出码 |
|---|---|---|---|---|
| C1 | 已知 PNG（715 字节）原样字节往返：长度、SHA-256、逐字节、解码尺寸 380x180、原始像素 273600 字节、alpha | 是（`OfficeImageClipboard.write`） | 9/9 | 0 |
| C2 | 含透明通道小图（4x4，221 字节）：原字节回读、解码保留 alpha=last、原始像素相同 | 是 | 7/7 | 0 |
| C3 | 同一命名板不同内容替换：第二次回读必须是 B，不得出现 A；changeCount 1→2；尺寸与像素均为 B | 是 | 12/12 | 0 |
| C4 | 空输入 `Data()`：返回 false，板未写入任何类型、无 public.png | 是 | 3/3 | 0 |
| C5 | 无效输入（UTF-8 文本、伪随机 512 字节、ZIP 文件头）：三次均返回 false，板仍无任何类型 | 是 | 5/5 | 0 |
| C6 | 第二命名板干扰：板A 写 A、板B 写 B；板B 写入不改变板A 的 changeCount；两板内容不同；板B 再次替换后板A 仍为 A | 是 | 12/12 | 0 |
| C7 | 非 PNG 源（合成 TIFF）：源类型字节原样回读；应用附加的 public.png 为重新编码表示（不要求与源相等） | 是 | 4/4 | 0 |

合计 52 条断言，失败 0；`all` 运行退出码 0，C1–C7 单独运行退出码均为 0。**命令成功不等于断言通过**：每条断言单独打印 PASS/FAIL，进程退出码仅在全部断言通过时为 0。

必过条件逐条对照：

- 同一 PNG 写入后可原字节回读：C1（第 4–6 条：长度、SHA-256、逐字节相等；第 7–9 条：解码尺寸、原始像素、alpha）、C2（第 3–4 条：逐字节与 SHA-256；第 5–7 条：alpha、尺寸、像素）。
- 第二命名板不受影响：C6（第 4–12 条）。
- 不能出现上一次的旧图：C3（第 6–12 条）。
- 未支持输入不得谎报成功：C4、C5（写入均返回 false，板未被写入）。
- 每项标清是否真正经过应用接口：上表「是否经过应用接口」列；独立探针（04）**不**经过应用接口，仅用于系统命名板层对照。

## 6. 步骤 3 结果：与立项日证据对照与归因

详见 `13-legacy-comparison.txt`。

- **系统命名板层**：立项日 `probe.txt` 为 `board: false same: false`；本次独立探针与立项日同码探针（原样不改）复跑均为 `board: true same: true`、退出码 0。立项日失败点在本次 Aqua 普通桌面会话**未复现**。
- **宿主实现层**：立项日 `mac.txt` / `compare.txt` 为 `FAIL: 剪贴板未保留原始 PNG 字节`、`preview=2`；本次三段 PASS、退出码 0。
- **夹具层**：与立项日同一份合成 Office 文件（散列见 02、13），未变，故立项日失败不能归因于夹具。

按工单「实际失败建本卡可复测缺陷单」的条件，本次没有实际失败，因此**不新建缺陷单，MAC-02 不置 BLOCKED**。立项日失败根因仍未确定（未在 ssh、launchd 后台等其他会话类型复跑），本卡不据此修改源码、不改断言、不降级门槛，也不通过改用文件、通用剪贴板或修改断言放行。

## 7. 观察（不影响本卡通过条件，不代修、不跨任务改公用协议）

- **OBS-01**　`mac/ArchiveApp.swift:572` 的 `defer{board.releaseGlobally()}` 位于 `do` 块内，而成功路径在第 577 行调用 `exit(0)` 直接终止进程，`defer` 不执行，因此自检成功时该命名板不会被显式释放。`09-release-timing-observation.txt` 用**本卡自建命名板**复现了这一释放时机：进程 A 写入后不释放直接退出，进程 B 仍可读到 715 字节且与源逐字节相等，进程 B 释放后进程 C 读到空板。影响（**源码依据加机制复现得出的推断，本卡未直接观测应用自检板**）：自检每次成功运行可能在系统粘贴板服务中留下一个内容为本卡测试 PNG 的 `labarchive.previewcopy.<UUID>` 命名板（本次最多 3 个），名称随机、不与用户内容冲突、不触及通用剪贴板。**本卡不修改应用源码、不清理这些板**，仅登记；建议独立验收判断是否需要单独开清理卡。
- **OBS-02**　截断 PNG（源字节的 1/4，178 字节）经 `OfficeImageClipboard.write` 返回 `true`，板上回读为截断字节本身（逐字节相等），但该字节**不可解码**。原因是应用以 `CGImageSourceCreateWithData` + `UTType` 判定「是否为图像」，截断 PNG 仍带可识别的图像类型头。本卡必过断言不含截断输入，该行为不影响「同一 PNG 原字节回读」结论；仅如实记录（07 的 C5 OBS 段）。
- **OBS-03**　写入非 PNG 源类型时，应用额外附加一个重新编码的 `public.png` 表示（C7 实测 162 字节，与源 TIFF 3458 字节不等，但解码后原始像素 SHA-256 相同）。本用例不要求字节相等，仅记录行为。

## 8. 未测范围

- **通用剪贴板**：本卡全程未触碰，因此不对「通用剪贴板是否被改动」作任何断言；自检输出的 `user clipboard untouched` 是应用自身文案，本卡未独立验证。
- **UI 层**：未启动图形界面，未覆盖 `PreviewClipboard.board`（UI 路径返回 `.general`）、复制按钮回调、Quick Look 渲染与「已复制图片」反馈。
- **会话类型**：只在 Aqua 普通桌面会话取证，未在 ssh、launchd 后台等其他会话类型复跑，不能断言立项日失败的机制。
- **并发**：未覆盖跨进程第二写入者对同一命名板的竞争。
- **其他**：未验完整 Xcode 工程级构建（仅 Command Line Tools）、WinUI 与 Windows 实机、Room 原型界面、第 27 节性能与稳定性门槛。
- 未使用任何真实实验目录。

## 9. 下一步与回退

- **下一步（独立验收）**：按工单要求另建临时目录与命名板，从 BASE-01 快照独立恢复并重跑第 3 节全部命令；**另做不同 PNG 的替换与串板负测**（不得复用本卡夹具数据与本卡命名板）；签署真实读回相等与来源隔离的逐条结果，并核对 `10`、`11` 中的首轮失败确为本卡隔离测试侧错误；核对原分支、HEAD、索引与工作副本无变更。
- **回退**：删除 `docs/workstation/evidence/MAC-02/MAC-02-build-01/` 与专属临时目录；把 `tasks.json` 中 MAC-02 恢复为 `state=TODO`、`owner=""`、`evidence=[]`、`resume` 复原后运行 `python3 docs/workstation/check.py --sync`；`HANDOFF.md` 保留本次记录（历史不删）。
- 本次施工结束前已删除专属临时目录 `$MAC02WORK`（其中的恢复副本、两份 Classic.app、三个隔离测试二进制、合成夹具副本与原始日志均为本次生成，脱敏日志已归入本目录）；每用户临时目录本次运行未新增 `labarchive-single-*`。

## 10. 证据清单（相对 `docs/workstation/`）

| 文件 | 内容 |
|---|---|
| `evidence/MAC-02/MAC-02-build-01/WORKLOG.md` | 本文件 |
| `evidence/MAC-02/MAC-02-build-01/01-env-and-session.txt` | 系统、工具链、会话与进程权限 |
| `evidence/MAC-02/MAC-02-build-01/02-snapshot-restore.txt` | 快照哈希、恢复、独立校验与 mac 源逐文件散列 |
| `evidence/MAC-02/MAC-02-build-01/03-build-sign-version.txt` | 构建两次、签名、版本、entitlements |
| `evidence/MAC-02/MAC-02-build-01/04-independent-probe.txt` | 独立命名板探针两次运行、立项日同码探针复跑与 probe.txt 对照 |
| `evidence/MAC-02/MAC-02-build-01/05-preview-copy-self-test.txt` | 自检链路静态核实、三次运行与退出码、临时目录残留、mac.txt 对照 |
| `evidence/MAC-02/MAC-02-build-01/06-harness-compile.txt` | harness 最终版编译命令、静态核实、产物散列与退出码 |
| `evidence/MAC-02/MAC-02-build-01/07-harness-all.txt` | harness 7 用例 52 断言完整输出 |
| `evidence/MAC-02/MAC-02-build-01/08-harness-per-case-exit.txt` | 逐用例退出码、回收计数与目录清点 |
| `evidence/MAC-02/MAC-02-build-01/09-release-timing-observation.txt` | 命名板释放时机观察（仅本卡自建命名板） |
| `evidence/MAC-02/MAC-02-build-01/10-probe-first-run.txt` | 独立探针首轮编译失败原始输出（保留） |
| `evidence/MAC-02/MAC-02-build-01/11-harness-first-compile.txt` | harness 首轮编译失败原始输出（保留） |
| `evidence/MAC-02/MAC-02-build-01/12-worktree-unchanged.txt` | 施工后分支、HEAD、索引、状态、baseline 与临时目录清点 |
| `evidence/MAC-02/MAC-02-build-01/13-legacy-comparison.txt` | 与 probe.swift.txt / probe.txt / mac.txt / compare.txt 逐项对照与三层归因 |
| `evidence/MAC-02/MAC-02-build-01/mac02-pasteboard-probe.swift` | 独立命名板探针源文件 |
| `evidence/MAC-02/MAC-02-build-01/mac02-clipboard-harness.swift` | 隔离剪贴板 harness 源文件 |
| `evidence/MAC-02/MAC-02-build-01/mac02-residue-probe.swift` | 命名板释放时机观察探针源文件 |

证据中的路径已脱敏：`$REPO` = 仓库根，`$MAC02WORK` = 本卡专属临时目录，`$USERTMP` = 每用户临时目录，`USER` = 当前用户名。

## 11. 本卡隔离测试首轮失败与判定（保留原始失败证据）

两次首轮失败**全部为本卡隔离测试自身的编译错误，不是应用缺陷**，修正只改本卡隔离测试源文件，未改应用源码、未改自检断言、未改写入策略：

1. `mac02-pasteboard-probe.swift` 第 56 行：`item.types` 的 `map` 误用（`NSPasteboard.PasteboardType` 无 `map` 成员），且 `item.types` 在本 SDK 为非可选数组。原始失败输出保留在 `10-probe-first-run.txt`（其中还包含随后两次因二进制不存在导致的退出码 127）。最终修正为 `item.types.map { $0.rawValue }.sorted()`；`04-independent-probe.txt` 为最终版源码的编译与两次运行结果（退出码 0，输出逐行相同）。
2. `mac02-clipboard-harness.swift` 两处：① `CGDataProviderCopyData` 在 Swift 3 起被 `CGDataProvider.data` 取代；② `NSPasteboard.Name` 无 `hasPrefix`，改用 `.rawValue`。原始失败输出保留在 `11-harness-first-compile.txt`（其中的行号对应修正前的源码版本）。修正后编译成功；随后为补充回收记录与 C5 观察段再次修改本卡隔离测试并重新编译，两次编译退出码均为 0。

`06-harness-compile.txt`、`07-harness-all.txt`、`08-harness-per-case-exit.txt` 均为**最终版**隔离测试的产物；最终 harness 二进制 SHA-256 为 `7612ac52f21b88b0a84e7690e4ae9ea329d210e87299362f07f19e940f8d4e2f`。
