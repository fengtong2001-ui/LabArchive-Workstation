# MAC-02 独立验收矩阵（工单 MAC-02-review-01）

- 卡号：MAC-02　图片复制复验　阶段 M0　职责 宿主
- 验收员（实名签署）：CodeBuddy M4 xhigh c20e8573-ba3a-4a5f-9b7a-d251a9bc84a7
- 日期：2026-12-15　被验对象：工单 MAC-02-build-01 的交付与证据
- 结论：**独立验收通过，置 DONE**

## 1. 结论摘要

本会话另建临时目录与证据目录，从已验收 BASE-01 快照独立解包、比对并复建 Classic，
用**本会话自己生成**的合成 PNG、无效输入与非 PNG 源，重跑两套独立入口
（独立 AppKit 探针、应用自检）并另做不同 PNG 的替换与串板负测。
四项必过条件逐条通过；工单列出的必过断言全部通过；立项日失败点未复现；
被验对象（应用源码、夹具、快照、施工证据、分支、HEAD、索引）未发生任何改动。

## 2. 必过条件逐条

| 必过条件 | 实测 | 证据 | 结论 |
|---|---|---|---|
| 真实桌面自检通过 | Aqua 会话中 `--preview-copy-self-test` 三次运行均三段 PASS、退出码 0 | `11-preview-copy-self-test.txt` | PASS |
| 应用链路通过 | 与恢复副本 `mac/*.swift` 同源编译的 harness，写入全部经 `OfficeImageClipboard.write`；R1–R9 共 82 条断言、失败 0，`all` 与逐用例退出码均为 0 | `08`、`09`、`10` | PASS |
| 探针通过 | 独立 AppKit 探针四次运行：`writeObjects` 均 true、回读与源逐字节相等、退出码 0、板名非 general | `07-independent-probe.txt` | PASS |
| 记录回收结果 | 本会话自建且**记录了板名**的 28 块命名板全部只读复查为空并释放；释放时机跨进程复现；释放机制由 R8 验证；每用户临时目录 `labarchive-single-*` 运行前后均为 0。逐用例运行新建的板由 harness 在用例结束时释放，但板名未记录，无法按名字复查（见 `13` 第 E 节） | `13-release-and-recycle.txt`、`09`、`11` | PASS |

## 3. 前置与环境（A1）

| 项 | 实测 | 证据 |
|---|---|---|
| 系统 | macOS 27.2.1（26B131）arm64 | `03` |
| 工具链 | Apple Swift 6.4（swiftlang-6.4.0.34.1）；仅 Command Line Tools，`xcodebuild -version` 退出 1（requires Xcode） | `03` |
| 会话 | `launchctl managername = Aqua`；`/dev/console` 属主为当前用户；WindowServer 进程 3 个；无 SSH 变量；uid=euid=501，未提权 | `03` |
| 归档 | 自行复算 SHA-256 `a6e4d6aa…214aad`，与 `snapshot.sha256` 一致；129 个成员，无路径穿越、链接、非常规文件、setuid/setgid，uid/gid 全为 0 | `03`、`04` |
| 前置 | BASE-01 状态 DONE（`tasks.json` 与 `STATUS.md` 一致，`check.py` 退出 0） | `01`、`15` |

## 4. 复建与一致性（A2–A4）

| 编号 | 断言 | 预期 | 实测 | 证据 | 结论 |
|---|---|---|---|---|---|
| A2 | 独立恢复 | 129 项逐项一致 | 自写 `mac02r_compare.py`：listed 129 / found 129，missing 0、extra 0、散列·权限·大小不符 0、符号链接 0、非常规 0；权限分布 0644×80、0600×47、0755×2；快照自带 `verify_snapshot.py` 另报 `VERIFY OK` 退出 0；`shasum -a 256 -c` 129 行 OK | `04` | PASS |
| A3 | 源码与工作副本一致 | 不同 0 | 恢复副本 129 个文件与当前工作副本逐文件 SHA-256 全部相同（其中 `mac/**.swift` 29 个） | `04`、`15` | PASS |
| A4 | Classic 可复建 | 退出 0、1.0.5/110、签名校验通过 | 两次构建退出 0；产物散列两次同为 `0361b66c…`；`CFBundleShortVersionString=1.0.5`、`CFBundleVersion=110`；`Signature=adhoc`、`TeamIdentifier=not set`、无 entitlements；`codesign --verify --strict` 退出 0 | `05` | PASS |

> 说明：本会话路径长度与 MAC-01-review-01 相同，产物散列与该会话一致；与 BASE-01、施工的散列不同，符合已登记 DEF-01（产物散列依赖构建路径），跨目录只比较源文件清单与构建是否通过。

## 5. 逐条断言矩阵（A5–A10）

「经过应用接口」指写入是否实际调用 `mac/SlideClickPreview.swift` 的 `OfficeImageClipboard.write`；
读取侧一律使用系统 `NSPasteboard` API 读回同一命名板。

| 编号 | 用例 | 经过应用接口 | 预期 | 实测 | 证据 | 结论 |
|---|---|---|---|---|---|---|
| A5-1 | 独立探针，PNG A（8380 字节） | 否（系统命名板层对照） | 写入 true、原字节回读 | 初始化 changeCount=0、types 空；`item.setData` true、声明类型 `["public.png"]`；`writeObjects` true、changeCount=1；回读 8380 字节、SHA-256 `9a15ccc2…95e1`、与源逐字节相等；`string(forType:.string)` 为 nil；退出 0 | `07` | PASS |
| A5-2 | 独立探针，PNG B（8788 字节） | 否 | 同上 | 回读 8788 字节、SHA-256 `ce2cf471…b466`、相等；退出 0 | `07` | PASS |
| A5-3 | 独立探针，透明小图（907 字节） | 否 | 同上 | 回读 907 字节、SHA-256 `f9343cd2…a1cd`、相等；解码 alpha=last；退出 0 | `07` | PASS |
| A5-4 | 独立探针，TIFF 源（12608 字节） | 否 | 同上 | 回读 12608 字节、SHA-256 `55362532…a795`、相等；退出 0 | `07` | PASS |
| A7-1 | R1 已知 PNG 原字节往返 | 是 | 长度、SHA-256、逐字节、解码尺寸、原始像素、alpha 一致 | 14 条断言全通过：长度 8380、SHA-256 相等、逐字节相等、**不等于 B**、解码 64x48、原始像素 12288 字节逐字节一致、alpha 语义一致（noneSkipLast）；退出 0 | `09`、`10` | PASS |
| A7-2 | R2 含透明通道小图 | 是 | 保留透明通道且像素一致 | 11 条断言全通过：长度 907、逐字节相等、解码 16x16、alpha=last、原始像素 1024 字节一致、像素中确实存在非 255 alpha；退出 0 | `09`、`10` | PASS |
| A8 | R3 同板不同内容替换 | 是 | 第二次回读必须是 B，不得出现 A | 11 条断言全通过：changeCount 1→2；第二次回读等于 B、SHA-256 等于 B、**不等于 A**；解码 96x32、原始像素等于 B 且不等于 A；退出 0 | `09`、`10` | PASS |
| A9 | R6 第二、第三命名板干扰 | 是 | 板 A 不受影响 | 15 条断言全通过：三块板名互异且非 general；板 B 写入与替换后板 A 的 changeCount 始终为 1、内容始终为 A；板 B 为 B→C；板 C 写入 A 后板 A、板 B 均不变；退出 0 | `09`、`10` | PASS |
| A10-1 | R4 空输入 | 是 | 返回 false 且板未写入 | 5 条断言全通过：返回 false、changeCount 不变、类型不变、板上仍为 A；退出 0 | `09`、`10` | PASS |
| A10-2 | R5 三种无效输入 | 是 | 均返回 false 且板未写入 | 13 条断言全通过：UTF-8 文本、伪随机 512 字节、ZIP 文件头三次均返回 false，changeCount 不变、未新增类型、板上仍为 A；退出 0 | `09`、`10` | PASS |
| 补充 | R7 非 PNG 源（TIFF、JPEG） | 是 | 源类型原样回读 | 8 条断言全通过：`public.tiff` / `public.jpeg` 原字节回读相等；板上另有可解码的 `public.png` 表示（TIFF 262 字节、JPEG 3606 字节）；退出 0 | `09`、`10` | PASS |
| 补充 | R8 释放后同名板为空 | 是 | 释放后读不到内容 | 4 条断言全通过：释放前可读回 A，释放后同名板可读类型为空、读不到 `public.png`；退出 0 | `09`、`10` | PASS |
| 观察 | R9 截断 PNG | 是 | 仅记录事实 | 写入返回 **true**；板上 2095 字节与写入字节完全一致；该字节**不可解码** | `09`、`10` | 记录，见第 10 节 |

合计 82 条断言，失败 0；`all` 退出 0，R1–R9 逐用例退出码均为 0。
harness 源码中不存在 `writeObjects` / `setData` / `clearContents` 直接调用，写入全部经应用接口（`08` 静态核实）。

## 6. 来源隔离（A11）

| 项 | 实测 | 证据 |
|---|---|---|
| 本会话隔离测试源 | `mac02r-probe.swift`、`mac02r-harness.swift` 中 `general` 的全部命中（3 处）均为 `board.name.rawValue == NSPasteboard.Name.general.rawValue` 形式的只读比较，用于打印「本板不是通用剪贴板」；无任何创建、读取、写入或清空调用 | `06` |
| 运行时 | 全部自建板打印 `isGeneral=false` / `board-is-general=false` | `07`、`09` |
| 自检链路 | `--preview-copy-self-test` 分支中唯一剪贴板调用为 `ArchiveApp.swift:571` 的 `NSPasteboard(name: .init("labarchive.previewcopy."+UUID().uuidString))`；`OfficePreviewCopy.swift` 剪贴板引用 0 处；`PreviewClipboard.board`（UI 路径返回 `.general`）不在自检链路；`zipPart` 仅调用 `/usr/bin/unzip` | `06` |
| 结论 | 本会话全程未创建、未读取、未写入、未清空通用剪贴板，因此不对其内容作任何断言 | — |

## 7. 反向与负测

| 编号 | 负测 | 预期 | 实测 | 证据 | 结论 |
|---|---|---|---|---|---|
| N1 | 自检夹具缺少 PPTX | 自检失败且退出码非 0 | `FAIL: PPT 顺序、文字或可复制图片不符：[]`，退出码 2 | `11` | 检出 |
| N2 | 空数据写入 | 返回 false、板未写入 | 见 A10-1 | `09` | 检出 |
| N3 | 文本 / 伪随机 / ZIP 头写入 | 返回 false、板未写入 | 见 A10-2 | `09` | 检出 |
| N4 | 串板写入与替换 | 第一块板不受影响 | 见 A9 | `09` | 检出 |
| N5 | 同板替换 | 不得出现旧图 | 见 A8 | `09` | 检出 |
| N6 | 释放后同名板 | 应为空 | 见 R8 与 `13` | `09`、`13` | 检出 |
| N7 | 快照恢复负测（工具自检） | 权限位被改动须被检出 | 默认 umask 077 解包后自写比对报 82 项权限位不符、`COMPARE RESULT: FAILED` | `04` | 检出 |
| N8 | 施工首轮编译错误 | 确为 SDK API 事实 | 三个最小片段独立复现同样编译错误 | `14` | 确认 |

## 8. 与立项日对照（A15，三层归因）

| 层 | 立项日证据 | 本会话实测 | 判定 |
|---|---|---|---|
| 系统命名板层 | `probe.txt`：`board: false same: false` | 原样不改复跑 `probe.swift.txt` 两次：`board: true same: true`，退出 0；本会话自写探针四次亦全部 true 且原字节回读 | 立项日失败点**未复现** |
| 宿主实现层 | `mac.txt` / `compare.txt`：`FAIL: 剪贴板未保留原始 PNG 字节`、`preview=2` | `--preview-copy-self-test` 三次三段 PASS、退出 0 | 立项日失败点**未复现** |
| 夹具层 | 立项日使用 `fixtures/复制预览.*` | 本会话夹具取自恢复副本，散列 `404febf3…d957`（pptx）、`20c91d26…2c114`（xlsx）、`71fea1a1…5d78b`（docx），与快照清单一致、未变；自检断言在同一份合成 Office 文件上通过 | 立项日失败**不能归因于夹具** |

立项日失败的根因仍未确定：本会话只在 Aqua 普通桌面会话取证，未在 ssh、launchd 后台等其他会话类型复跑。
按工单条件，本次没有实际失败，因此不新建缺陷单、不置 BLOCKED，也未通过改文件、改通用剪贴板或改断言放行。

## 9. 施工首轮失败复核（A13）

施工 `10-probe-first-run.txt` 与 `11-harness-first-compile.txt` 记录的两处首轮失败，
经本会话独立取证确认为**施工方自写隔离测试源文件的编译错误**，与应用源码无关：

1. `item.types` 的 `map` 误用 —— 最小片段独立复现 `value of type 'NSPasteboard.PasteboardType' has no member 'map'`；
2. `CGDataProviderCopyData` 已废弃 —— 独立复现 `'CGDataProviderCopyData' has been replaced by property 'CGDataProvider.data'`；
3. `NSPasteboard.Name` 无 `hasPrefix` —— 独立复现同名错误。

本会话自己的 harness 首轮也遇到同一 `CGDataProvider` 问题（`08a`），互为佐证。
施工最终版隔离测试源文件静态核实：`mac02-clipboard-harness.swift` 无直接写板 API 调用、
`OfficeImageClipboard.write` 调用 18 处；三个源文件中 `general` 的命中全部为注释或打印文案。
施工未通过修改应用源码、自检断言或写入策略消除失败。

## 10. 异常、观察与缺陷候选

| 编号 | 内容 | 处置 |
|---|---|---|
| OVR-01 | 自检成功路径在 `ArchiveApp.swift` 中先 `defer{board.releaseGlobally()}`，随后成功分支调用 `exit(0)` 直接终止进程，`defer` 不执行。本会话用**自建命名板**跨进程复现该释放时机（进程 A 写入后不释放退出 → 进程 B 仍可原字节读回 → 进程 C 释放 → 进程 D 读到空板）。据此推断本会话三次自检成功运行可能在系统粘贴板服务中留下最多 3 个 `labarchive.previewcopy.<随机 UUID>` 命名板，内容为夹具合成 PNG。系统未提供枚举命名板的接口，**本会话未定位、未清理、不代修**，也不触碰他人或应用留下的板 | 记录，建议单独开清理/加固卡；不属本卡必过条件 |
| OVR-06 | 逐用例运行（`10`）新建的命名板由 harness 在用例结束时释放，但板名未记录，无法按名字复查；本会话不对这些板作「已复查为空」的断言，仅以 R8 验证释放机制有效 | 记录，见 `13` 第 E 节 |
| OVR-02 | 截断 PNG（`rev-A.png` 前 1/4，2095 字节）经 `OfficeImageClipboard.write` 返回 **true**，板上字节与写入字节完全一致，但该字节不可解码（`readback-decodable=false`）。应用以 `CGImageSourceCreateWithData` + `UTType` 判定「是否为图像」，截断 PNG 仍带可识别类型头 | 记录为缺陷候选 DEF-MAC02-R01，见下 |
| OVR-03 | 非 PNG 源（TIFF、JPEG）写入时应用额外附加重新编码的 `public.png` 表示；源类型字节原样回读 | 记录，不影响本卡结论 |
| OVR-04 | 本会话 harness 首轮编译失败（`08a`）与施工同类 | 本会话自身隔离测试问题，已保留原文并修正 |
| OVR-05 | 首轮快照解包因默认 umask 导致 82 项权限位不符 | 本会话自身解包方式问题，已保留摘要并改用 umask 022 重新解包 |

### 缺陷候选 DEF-MAC02-R01（不在本卡返工范围，建议另开卡）

- 现象：损坏的受支持图像格式被报告为写入成功。
- 最小复现：取任意 PNG 的前 1/4 字节（本会话为 `rev-A.png` 前 2095 字节），经 `OfficeImageClipboard.write(_:to:)` 写入本会话自建命名板。
- 预期：无法解码的图像不应报告写入成功，或应明确降级并给出可恢复提示。
- 实际：返回 `true`，板上字节与写入字节一致，但 `CGImageSource` 无法解码。
- 影响面：UI 路径会把该结果当作「已复制图片」反馈（UI 层本卡未测，且 UI 路径使用通用剪贴板，本卡禁止触碰）。
- 与本卡必过条件的关系：工单列出的无效输入类别为空输入与无效数据（文本、伪随机、ZIP 头），本会话已逐项确认全部返回 false 且板未写入；截断 PNG 属「损坏的受支持格式」，不在工单列出的必过断言内，故**不作为本卡返工理由**，但必须登记。
- 允许修改范围（若另开卡）：`mac/SlideClickPreview.swift` 中 `OfficeImageClipboard.write` 的可解码性判定；不得改本卡断言、不得改通用剪贴板行为。
- 复测要求：重跑本卡 `09`、`10` 的 R1–R9 与 `--preview-copy-self-test`，并确认 R1–R8 仍全部通过。

## 11. 未测范围

- 通用剪贴板：全程未触碰，不对其内容作任何断言；自检输出的 `user clipboard untouched` 为应用自身文案，本会话未独立验证。
- UI 层：未启动图形界面，未覆盖 `PreviewClipboard.board`、复制按钮回调、Quick Look 渲染与「已复制图片」反馈。
- 会话类型：只在 Aqua 普通桌面会话取证，未在 ssh、launchd 后台等非桌面会话复跑，不能断言立项日失败的机制。
- 并发：未覆盖跨进程第二写入者对同一命名板的竞争。
- 其他：完整 Xcode 工程级构建（仅 Command Line Tools，`xcodebuild` 退出 1）、WinUI 与 Windows 实机、Room 原型界面、第 27 节性能与稳定性门槛均未验。
- 未使用任何真实实验目录，未打开、枚举、上传或改动用户实验、凭据或个人配置。

## 12. 被验对象未变（A14）

| 项 | 验收前 | 验收后 | 结论 |
|---|---|---|---|
| 分支 / HEAD | main / `c0ee3e87…12d3d0` | 同 | 未变 |
| 索引清单 | 100 条，散列 `fdacf919…33a8d` | 同 | 未变 |
| 已跟踪改动 | `mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift`（既有本地改动） | 同 | 未变 |
| 应用源码 | 与快照清单 129 项一致 | 再次比对 129 项一致、`COMPARE RESULT: OK` | 未变 |
| 施工证据 | 18 个文件散列（`02`） | 逐行一致（`15`） | 未变 |
| 基线 | — | `check.py --baseline`：`BASELINE MATCH 122 listed files`，退出 0 | 未变 |
| 未跟踪增量 | 143 项 | 162 项，增量全部为本会话 `evidence/MAC-02/MAC-02-review-01/` 下的文件 | 仅本卡新增 |

## 13. 签署

四项必过条件逐条通过，工单列出的必过断言逐条通过，施工首轮失败经复核确为隔离测试侧错误，
被验对象未发生任何改动，立项日失败点在普通桌面会话未复现。
**MAC-02 独立验收通过，置 DONE。** 缺陷候选 DEF-MAC02-R01 与观察 OVR-01 另行登记，不阻断本卡。

下一就绪卡：REF-01（前置 BASE-01 已 DONE）；ADR-01 前置同样已满足，可并行。DEMO-01 仍缺 MOD-A、MOD-C、MOD-F、IO-01。

签署人：CodeBuddy M4 xhigh c20e8573-ba3a-4a5f-9b7a-d251a9bc84a7（工单 MAC-02-review-01，2026-12-15）
