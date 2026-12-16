# ADR-01 独立验收矩阵

| 项 | 值 |
|---|---|
| 任务号 | ADR-01（宿主离线对照） |
| 验收工单 | ADR-01-review-01 |
| 日期 | 2026-12-15（验收执行约 22:50–23:20 +08:00） |
| 验收员 | CodeBuddy DeepSeek V4.1 Flash max `0c8e5768-d8f4-4f37-8a2f-32ce87fb183c` |
| 被验对象 | ADR-01-build-01-continue-03（施工负责人 CodeBuddy DeepSeek V4.1 Flash max `a4491c22-c584-4711-999a-f4e76d88aafd`；续接 ADR-01-build-01，原负责人 `9ae61224-9121-418a-8a95-552049b3eca3`） |
| 系统与工具链 | macOS 27.2.1（26B131）arm64，Mac16,12，Apple M4，16 GB；Apple Swift 6.4，cargo 1.98.1，node v24.22.3，Python 3.9.6；仅 Command Line Tools，`xcodebuild` 不可用；Aqua 会话但**屏幕锁定** |
| 分支与 HEAD | main，`c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`（落后 origin/main 2 个提交）；工作树与验收前一致 |
| 构筑来源 | 验收员新目录 `构建/工作站-M0/ADR-01/ADR-01-review-01/` 从当前工作副本源码离线重建；A 二进制 SHA-256 `7d60f26567f014439f36fbc856dd36385f3c90487a4c4375b3dad95a56c9d0d6`（304080B），B `a10a456dd1075b280c9fa052e2b62f45932b28c6d1640437b12d5e5ca3d93fe1`（7118128B），均版本 0.1/1、ad-hoc 签名校验 0 |
| 夹具 | 验收员自写生成器 `adr01r_fixtures.py` 在 `<TMP>/<case>-<route>/` 生成含 4×3 单元格的合成 `ADR01-DOC 1` 三文档（同名 `记录.md`，不同路径）：甲 `83778b3771b56ac6bc35f2e980f606546fff0637ab3b541c21a36c02124d4582`(252B)、乙 `a3503d4f1628ad191c777246e03a91886f1a42a3b08843910cfa4d666fc14759`(258B)、丙 `0ce4973b39d601fd11157235c4dc59fccdb9a5c27e5e7b1840329937a88f168f`(252B) |
| 环境前置 | 验收前只读检查 `IOConsoleLocked=True`、`CGSSessionScreenIsLocked=True`、`CGSSessionScreenLockedTime=2026-12-15T22:44:16+08:00`（见 `01-pre-state.txt`、`12-after-scenario-state.txt`、`20-final-residue.txt`） |
| **结论** | **阻塞（BLOCKED）**：离线构建、离线启动退出、双实例数据隔离、崩溃恢复、测量与权重复算、文档审计可独立完成；但系统锁屏导致系统焦点/keyWindow/菜单快捷键路由/保存写盘/身份错配拒绝/关窗重开/可操作冷启动不可实测，必过条件 MC-04、MC-05、MC-09 未通过，MC-06、MC-10 部分未达。未放行 ADR-02。 |

## 1 必过条件逐条结果

| 编号 | 条件 | 判定 | 期望 vs 实测与证据 |
|---|---|---|---|
| MC-01 | 两路线可在验收员新目录从源离线独立构建运行，有重放命令 | **通过** | 执行 `bash experiments/ADR-01/route-a-wkwebview/build.sh 构建/工作站-M0/ADR-01/ADR-01-review-01/Adr01RouteA.app` exit 0（3.56s，仅编译器告警）；`bash experiments/ADR-01/route-b-tauri/build.sh 构建/工作站-M0/ADR-01/ADR-01-review-01/Adr01RouteB.app 构建/工作站-M0/ADR-01/ADR-01-review-01/target` exit 0（43.67s，`CARGO_NET_OFFLINE=true` + `--offline` 仅用本机缓存）。版本 0.1/1，`codesign --verify --strict` 均 exit 0，动态依赖清单（`otool -L`）A 21 条/B 18 条、Cargo.lock 432 包、Tauri 2.12.6。证据 `02-build-route-A.log`、`03-build-route-B.log`、`04-build-verify.txt`。 |
| MC-02 | 两条路线为真实不同宿主、同一逻辑数据/交互/测量，不是同宿主换壳 | **通过** | 静态核对：A 为 Swift/AppKit+WKWebView 自建 `WKScriptMessageHandler`/`evaluateJavaScript` 桥，B 为 Rust+Tauri 2.12.6 IPC+最小 ACL（仅 `core:default`）+ `incognito(true)` + CSP；核心 `AdrCore.swift`/`adr_core.rs` 无宿主/网络 API；`shared-web` 四文件 A/B 同源且 A 打包页逐字节一致；B' AppKit 未启用未计票。验收员在共享同一数据根、同驱动脚本下两路线各跑一次，归一化事件 27 条逐字段完全相同（忽略 `host.metrics`、非 dump `host.note`、`app.ready.t_ready_ms`），文件未变。证据 `04-build-verify.txt`、`11-boundary.txt`、`21-cross-route-compare.txt`、`22-static-doc-audit.txt`。 |
| MC-03 | 并行双实例与双窗口打开不同路径同名合成文档，实例/窗口互不串扰 | **通过（限进程/数据层，焦点见 MC-04）** | 每路线并行启动 2 个自建实例、每实例开 2 窗（共 4 窗、4 个不同路径的同名 `记录.md`）：A 同时存活采样 67/67（3.76s）、B 67/68（3.75s）；两实例均 exit 0；i1/i2 docKey 集合各自等于期望且互不相交；各实例 dump 仅含自己的 2 窗及其路径/编辑/备注；`sessions/i1` 与 `sessions/i2` journal 各 3 条且 docKey 不交叉；文件因无提交保持未变。证据 `14-dual-assertions.txt`、`14-dual-route-A/B.txt`。 |
| MC-04 | 双窗焦点/keyWindow、真实键盘、中文组合态、选区、命令只到当前窗、跨实例夺焦拒绝、不同草稿、撤销、事件 | **未通过（环境阻塞）** | 两路线各执行自写 `drive-full.json`：期望 focus `ok=true` 3 次、出现 `window.key`、菜单/快捷键命令按 keyWindow 路由并保存、撤销与提交隔离。锁屏实测：focus 3/3 均 `ok=false, appActive=false`，`window.key=[]`，`app.ready.keyWindow=""`，3 个命令全部 `command.rejected reason=no_focus_window`，w1/w2 均 `committed=false`，甲乙文件未变；仅键盘 NSEvent 输入 `x`、原生输入法组合态（`ime.marked ""`→`zhong` 期间无编辑/命令、`ime.committed` 含“中”，path=native-input-client）、选区、页内编辑/撤销栈隔离通过。证据 `10-scenario-assertions.txt`、`10-scenario-route-A/B.txt`。跨实例夺焦拒绝与恢复同因不可达。 |
| MC-05 | 关窗、资源释放与重开恢复草稿，重复开关稳定 | **未通过（环境阻塞）** | 期望 focus 后 `command close` 产生 `window.closed=1` 并可 reopen/5 次重复。实测两路线 `command.rejected reason=no_focus_window`、`window.closed=0`，无法触发关窗与重开；文件未变。静态核对 A `dispose()` 顺序（stopLoading、清代理、移除消息处理器、清空 contentView）与 `isReleasedWhenClosed=false`、非持久存储，B `incognito(true)` 与 `CloseRequested` 移除状态。证据 `16-close-blocked-route-A/B.txt`、`16-blocked-interactions-assertions.txt`、`22-static-doc-audit.txt`。 |
| MC-06 | 实际可证明离线启动与退出，未改系统网络/安全提示 | **部分通过（离线启动/编辑/退出实测；离线提交未达）** | 自建 127.0.0.1 监听对照探针：沙箱外 `CONNECT_OK` exit 0，`sandbox-exec -p '(version 1)(allow default)(deny network*)'` 内 `CONNECT_FAIL PermissionError [Errno 1] Operation not permitted`。两路线在沙箱内启动双窗 exit 0，`app.ready` 1 次 `pagesReady=2`（但 keyWindow 空/appActive=false 见阻塞），页内编辑 `setCell`+`setNote` 2 条 applied，数据根无临时文件，丙未变。因锁屏 `save` 被 `no_focus_window` 拒绝，离线提交未能验证。证据 `13-offline-assertions.txt`、`13-offline-route-A/B.txt`。 |
| MC-07 | 退出后无新增残留（主目录 WebKit/Caches/SavedState、TMPDIR、进程、数据根） | **通过** | `01-pre-state.txt` 与 `20-final-residue.txt` 对比：6 个主目录应用路径均不存在；TMPDIR 中 8 条历史 adr01 条目名称与 mtime（02:43:29–02:54:30）完全不变，本轮未删除未改动；无 `Adr01Route` 残留进程；各数据根无 `*.adr01-tmp`/隐藏临时文件；场景运行后与全部运行后结果一致。 |
| MC-08 | 异常退出另一实例不受影响；干净/撕裂草稿恢复；原件不损坏 | **通过** | 每路线只对自建 victim PID 发 SIGKILL（exit -9）：0.3s 后 survivor 仍存活并继续完成后续编辑、dump（状态 404.5/幸存实例继续）、exit 0，且无 victim docKey 事件；victim journal 2 条，重启 `draft.recovered {records:2,torn:false,skipped:0}` 状态恢复 303.5/崩溃前草稿/rev2；向自建临时 journal 追加截断尾行后重启 `{records:2,torn:true,skipped:0}` 同样恢复；甲/乙/丙散列全程未变。另独立验证同实例双窗口各 2 条草稿恢复正确（`15b-multiwindow-recovery.txt`）。证据 `15-crash-assertions.txt`、`15-crash-route-A/B.txt`。 |
| MC-09 | 故意错配文档身份拒绝且不覆盖；未打开旧数据不变 | **未通过（环境阻塞）** | 外部改写甲后经菜单保存：期望 `command.rejected reason=fingerprint_mismatch` 且磁盘保持外部散列。锁屏实测两路线均 `reason=no_focus_window`（未进入身份校验），磁盘保持外部改动后散列 `44f6d4b6…004e`、草稿保留（c00=505.5, committed=false）、乙/丙未变。不覆盖安全不变量成立但身份校验路径未实测。证据 `16-identity-blocked-route-A/B.txt`、`16-blocked-interactions-assertions.txt`。 |
| MC-10 | 冷启动至可操作、峰值内存、体积依赖测量可复算、口径诚实 | **部分通过（复算与内存/体积通过；可操作冷启动阻塞）** | 独立复算施工原始 JSON 全部吻合：启动 N=30、可操作 30/30（施工解锁数据）、P95 A=393.29ms/B=338.73ms（下标28）、中位 370.54/314.14；内存 N=30、RSS 每次峰值最大 A=111696/B=118032KB、phys_footprint 中位 30777.2/34209.2KB；体积 du 328/6964KB、exact 317169/7121428B、deps 21/18、Cargo 包 432；口径明示仅宿主主进程、不含 WebKit XPC。验收员自身新测：启动 N=30 两路线均有效 30/30、exit0，但合法可操作 **0/30**（`keyWindow=""`、`appActive=false`，锁屏），外部 ready 中位 324.35/253.16ms 仅作锁定环境观测；内存 N=30 两路线全 exit0 且各 1 条 metrics，外部 RSS 最大 99680/105504KB、phys_footprint 中位 26857.1/29169.2KB（锁屏环境低于解锁施工值，属不同会话条件，不覆盖施工值）；新构建体积依赖与施工一致。故 P95/内存/体积可复算，但“冷启动至可操作”未能在当前环境复现。证据 `17-startup-raw.json`、`17-measure-startup.txt`、`17-startup-assertions.txt`、`18-memory-raw.json`、`18-measure-memory.txt`、`18-memory-assertions.txt`、`19-weights-recompute.txt`、`04-build-verify.txt`。 |
| MC-11 | 第05节权重 30/25/20/15/10、1–5 分制，复算与依据一致，建议/有限路线不冒充放行 | **通过** | 独立重算：权重和 100 且键为保真度30/可联动25/交互20/性能15/维护成本10；分数均为 1–5 整数；`Σ分×权重/5` A=(4×30+4×25+4×20+5×15+5×10)/5=85.00，B=(4×30+4×25+4×20+3×15+3×10)/5=75.00。测量差异复算：P95 B 快 54.56ms（13.87%），RSS 最大 A 低 5.37%，phys 最大 A 低 8.97%，du B/A=21.23、exact=22.45；保真度仅评宿主承载层并明示办公引擎待 ADR-02；ADR 明确“建议（有限路线）”非 PASS、不阻断 ADR-02。证据 `19-weights-recompute.txt`、`19-weights-recompute.json`。 |
| MC-12 | 交付物完整：候选/兼容/迁移/退出；矩阵；ADR 各项边界与限制；UI 缺口按28节留证 | **通过（静态审计，含限制与观测）** | 独立文档审计 23 项通过：00-CANDIDATES 第1–5节候选（A/B/B'）、兼容、迁移、路线级/试验级退出；ADR 含第05节准入、权重、第二平台风险（Windows/WebView2/WIN-01/WinUI）、原生桥边界、最小文件授权、资源释放/关窗顺序、撤换演练（仅宿主桥替换并明示办公引擎属 ADR-02）、失败回退、许可/公证/平台待确认；矩阵 28 行含 UNTESTED/LIMITED；UI 录屏/三档截图/视觉/可访问性标未验并归第28节；专用 API 仅在适配层。限制：候选“实现前”时序因未纳入版本控制无法独立证明（LIM-ADR01-R01）；标题 fp 前8位文字差异 OBS-ADR01-R01；journal 跨窗 seq 重复 OBS-ADR01-R02。证据 `22-static-doc-audit.txt`、`11-boundary.txt`。 |
| MC-13 | 未触碰旧入口/用户文件/全局工具链/正式写入策略；证据脱敏、只用合成数据 | **通过** | 验收前记录 555 个被保护文件（experiments、既有证据、mac/win/qa/fixtures、PLAN/catalog/check 等）的 SHA-256 与 mtime，验收过程及结束复核 0 缺失 0 改变；git 分支/HEAD/索引与验收前一致（`01-pre-state.txt`、`23-final-worktree.txt`）；施工证据 51 文件未改；未安装依赖、未断网、未改系统权限；自写生成器仅合成文档；扫描施工与本会话证据 `/Users/` 等个人绝对路径命中 0、含密钥字面未发现、无录制/图片文件（施工证据 0）。 |
| MC-14 | 独立验收不改被验对象、不代修、不覆盖施工证据；只操作授权路径与自建进程 | **通过** | 本会话新增仅限 `docs/workstation/evidence/ADR-01/ADR-01-review-01/` 与 `构建/工作站-M0/ADR-01/ADR-01-review-01/` 及专属 `/tmp/adr01-review-01/`，另仅维护 tasks.json/HANDOFF/STATUS；未改 experiments 源码、施工测试/制品/证据/校验器；仅关闭自建 Popen 或对自建 victim PID 发 SIGKILL；未操作他人窗口进程。自身脚本失败保留于 `30-review-failures.txt`。 |
| MC-15 | 交接与看板一致，状态如实，下一就绪卡按依赖判定 | **通过** | 按实测置 ADR-01 为 `BLOCKED` 并写最小阻碍与解除条件，保留 owner 与历史证据、追加本会话证据；current 保持 ADR-01（其余任务均不满足前置）；运行 `python3 docs/workstation/check.py --sync` 与 `python3 docs/workstation/check.py` 均 exit 0（见最终收尾记录）。不将 ADR-02/PACT-01 置就绪。 |

## 2 实测命令、退出码与结果摘要

| 命令 | 退出码 | 结果 |
|---|---|---|
| `python3 docs/workstation/check.py`（验收前） | 0 | `OK 32 tasks, 104 cases, current ADR-01` |
| `bash experiments/ADR-01/route-a-wkwebview/build.sh 构建/工作站-M0/ADR-01/ADR-01-review-01/Adr01RouteA.app` | 0 | 3.56s，产物与校验通过 |
| `bash experiments/ADR-01/route-b-tauri/build.sh 构建/工作站-M0/ADR-01/ADR-01-review-01/Adr01RouteB.app 构建/工作站-M0/ADR-01/ADR-01-review-01/target` | 0 | 43.67s，离线缓存构建，产物与校验通过 |
| `python3 .../adr01r_suite.py boundary` | 0 | 14/14 PASS |
| `python3 .../adr01r_suite.py scenario` | 1 | 两路线焦点/路由/保存/可操作失败，其余键盘/IME/选区通过；`10-scenario-assertions.txt` |
| `python3 .../adr01r_suite.py offline` | 0 | 12/12 PASS（离线启动/编辑/退出/网络阻断；提交未测并登记） |
| `python3 .../adr01r_suite.py dual` | 0 | 12/12 PASS（并行双实例四窗、隔离） |
| `python3 .../adr01r_suite.py crash` | 0 | 14/14 PASS（SIGKILL 另一实例存活、干净/撕裂恢复） |
| `python3 .../adr01r_suite.py blocked` | 1 | 身份错配与关窗预期失败，实际 no_focus_window；安全不覆盖成立 |
| `python3 .../adr01r_suite.py startup` | 1 | 有效启动 30/30，但可操作 0/30（锁屏） |
| `python3 .../adr01r_suite.py memory` | 0 | 两路线各 30 次完整 exit0 + 1 条 metrics |
| `python3 .../adr01r_suite.py weights` | 0 | 11/11 复算断言 PASS |
| 自写跨路线对照、静态/文档审计、多窗口恢复、残留检查 | 0 | 归一化事件 27 条一致；文档 23 项通过；多窗恢复 PASS；无新增残留 |

## 3 阻塞项、解除条件与接续

- **最小阻碍**：验收会话处于 macOS 锁屏（`CGSSessionScreenIsLocked=True`、`IOConsoleLocked=True`，锁于 2026-12-15T22:44:16+08:00），任何应用无法成为前台/keyWindow（`NSApp.isActive=false`、`keyWindow=""`），导致规格要求的“按系统 keyWindow 严格路由”的所有命令（save/undo/close）在焦点解析阶段即被 `no_focus_window` 拒绝，无法实测焦点路由、保存写盘、身份错配拒绝、关窗重开、可操作冷启动；这是环境阻塞，不是施工缺陷，不降级门槛也不以进程自报代替。
- **解除条件**：由用户在正常桌面会话解锁屏幕（普通 Aqua、非锁屏，无 SSH/后台替代），保持当前工作副本与证据不变，在新的独立验收目录/临时目录重跑 ADR-01 验收；重点补测：两路线单/双实例焦点与 keyWindow、菜单/快捷键/页面命令只到当前窗、跨实例夺焦拒绝与恢复、保存写盘与撤销/草稿隔离、外部改动后 `fingerprint_mismatch` 拒绝不写盘、关窗释放与重开（含 5 次重复）、冷启动可操作 N=30（pagesReady=2 且 keyWindow 非空且 appActive=true）。解锁后同样需重新核对本节已通过的离线/崩溃/隔离/复算项未回归。
- **可做的独立部分已完成**：新目录从源离线构建两目标、离线沙箱控制探针与两路线启动/编辑/退出、双实例四窗数据隔离、SIGKILL 另一实例存活与干净/撕裂/多窗草稿恢复、峰值内存/体积依赖实测、施工原始测量统计与权重独立复算、能力矩阵/ADR 文档与边界静态审计、脱敏与未改被验对象核对。
- **不得放行**：ADR-02（依赖 ADR-01）与 PACT-01 不得启动；当前无其他就绪独立任务（其余任务前置未满足）。保持 ADR-01 为 BLOCKED、current=ADR-01。
- **下一步**：解锁后新建验收会话或在当前记录基础上按上述清单补测，全部必过条件通过后再置 DONE 并签署 reviewer；若补测出现真实实现缺陷，另开缺陷单并退回施工，不覆盖本证据。

## 4 观测与缺陷候选（非本次阻塞原因，供解锁复测时核对）

- **OBS-ADR01-R01**：`spec/adr01-spec-v1.md` 第2节要求窗口标题显示“文件名、docKey 与 fingerprint 前 8 位”；两路线 `window.opened` payload `title` 实测为 `记录.md · <docKey>`（`HostApp.swift:126`、`host.rs:286`），仅页面头部 `app.js` 显示 `docName/docKey/fp.slice(0,8)`，OS 窗口标题与事件 title 不含 fp 前8位。建议澄清规格或补齐；属规格一致性问题候选，不单独据此阻塞（本卡已因环境阻塞）。
- **OBS-ADR01-R02**：同实例双窗口共用 `<root>/.adr01/sessions/<instance>/journal.jsonl` 时，`seq` 按窗口各自从 1 起，实测出现重复 `[1,1,2,2]`；按 docKey 过滤重放两窗口状态正确，但跨窗口总序不唯一，建议规格明确 `seq` 作用域或改为实例/窗口全局递增。
- **OBS-ADR01-R03**：TMPDIR 既有 8 条上一施工会话遗留 adr01 条目未删除未改动；本轮无新增。属于环境遗留，不归本轮运行。
- **LIM-ADR01-R01**：候选方案“实现前记录”的时序因文件未纳入版本控制无法独立验证，仅核对现存内容及追加节说明。
- **未测范围**：Windows/WebView2/WinUI、真实办公引擎与 XLSX/DOCX/PPTX、人工鼠标/触控板/录屏/三档截图/视觉/可访问性、Developer ID 签名/公证/安装器/最低系统与许可法务；B' AppKit 未启用未测；本卡不签任何生产放行或办公引擎保真度结论。

## 5 回退说明（本次验收）

删除本会话新增 `docs/workstation/evidence/ADR-01/ADR-01-review-01/` 与 `构建/工作站-M0/ADR-01/ADR-01-review-01/`（以及专属 `/tmp` 自建可重建临时数据），把 tasks.json 中 ADR-01 的 state 恢复为 REVIEW、清空 blocker、restore reviewer/evidence 原值、resume 恢复施工交接文本，删除 HANDOFF.md 顶部本验收条目并运行 `python3 docs/workstation/check.py --sync`；施工证据、旧构建与工作副本其他文件保持不动。
