# ADR-01 独立验收矩阵（续派补验）

| 项 | 值 |
|---|---|
| 任务号 | ADR-01（宿主离线对照） |
| 验收工单 | ADR-01-review-01-continue-01 |
| 日期 | 2026-12-15（本会话执行约 23:06–23:40 +08:00） |
| 验收员 | CodeBuddy DeepSeek V4.1 Flash max `b209d108-734b-439f-b82d-2460ff1b77fe` |
| 被验对象 | ADR-01-build-01-continue-03（施工负责人 CodeBuddy DeepSeek V4.1 Flash max `a4491c22-c584-4711-999a-f4e76d88aafd`） |
| 续接 | ADR-01-review-01（上一验收员 `0c8e5768-d8f4-4f37-8a2f-32ce87fb183c` 因锁屏置 BLOCKED；本次按该证据矩阵第 3 节补验并复核不回归） |
| 系统与工具链 | macOS 27.2.1（26B131）arm64，Mac16,12，Apple M4，16 GB；Apple Swift 6.4，cargo 1.98.1，rustc 1.98.1，node v24.22.3，Python 3.9.6；仅 Command Line Tools，`xcodebuild` 不可用 |
| 会话/锁屏状态 | 解锁普通 Aqua 会话：`launchctl managername=Aqua`、`IOConsoleLocked=false`、`CGSSessionScreenIsLocked=nil/null`、`kCGSSessionOnConsoleKey=true`（验收前 `01-pre-state.json` 与运行中多个证据均记录；未改系统设置） |
| 分支与 HEAD | main，`c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`（落后 origin/main 2 个提交）；工作树、HEAD、索引与验收前一致 |
| 构筑来源 | 验收员新目录 `构建/工作站-M0/ADR-01/ADR-01-review-01-continue-01/` 从当前工作副本源码离线重建：A 二进制 SHA-256 `7d60f26567f014439f36fbc856dd36385f3c90487a4c4375b3dad95a56c9d0d6`（304080B，3.66s），B `a10a456dd1075b280c9fa052e2b62f45932b28c6d1640437b12d5e5ca3d93fe1`（7118128B，46.15s，`CARGO_NET_OFFLINE=true`+`--offline`）；均版本 0.1/1、ad-hoc 签名校验 0 |
| 夹具 | 验收员自写 `c01_fixtures.py` 在专属临时根生成合成 `ADR01-DOC 1` 三份同名不同路径 `记录.md`：甲 258B `66b75b69…e40951`、乙 258B `682330d8…5c36f`、丙 264B `50228d3c…95c3f`（4×3 单元格，未使用用户数据） |
| **结论** | **退回返工（REWORK，ADR-01 退回 ACTIVE）**：解锁后上一轮锁屏阻塞项（焦点/命令路由、写盘、身份错配拒绝、关窗重开、离线提交）两路线均已实测通过；但发现施工可复现的阻断缺陷 **DEF-ADR01-R01**：路线 B 直接冷启动时未成为前台应用、无系统 keyWindow，`app.ready` 为 `keyWindow=""、appActive=false`，冷启动可操作 **0/30**（A 30/30），且两路线归一化事件不再逐条一致。必过条件 MC-10（冷启动至可操作）与 MC-02 的事件一致性未通过；不得置 DONE，不放行 ADR-02/PACT-01。 |

## 1 必过条件逐条结果

| 编号 | 条件 | 判定 | 期望 vs 实测与证据 |
|---|---|---|---|
| MC-01 | 两路线在验收员新目录从源离线独立构建运行，有重放命令 | **通过** | A `bash experiments/ADR-01/route-a-wkwebview/build.sh <本会话构建>/Adr01RouteA.app` exit 0（3.66s）；B `bash experiments/ADR-01/route-b-tauri/build.sh <本会话构建>/Adr01RouteB.app <本会话构建>/target` exit 0（46.15s，离线缓存）。两产物版本 0.1/1，`codesign --verify --strict` exit 0，du/codesign/otool 核对：A 328KB/317169B/21 依赖；B 6964KB/7121428B/18 依赖、Cargo.lock 432 包、Tauri 2.12.6。证据 `02-build-route-A.log`、`03-build-route-B.log`、`04-build-verify.txt`、`05-boundary.txt`。 |
| MC-02 | 两条真实不同宿主、同一逻辑数据/交互/测量，不是换壳 | **未通过（事件一致性部分；同 DEF-ADR01-R01）** | 架构真实不同且同源通过：A Swift/AppKit+WKWebView 自建消息桥；B Rust+Tauri 2.12.6 IPC+ACL（仅 `core:default`）+`incognito(true)`+CSP；核心 `AdrCore.swift`/`adr_core.rs` 无宿主 API；共享页面四文件 A 打包逐字节同源、B 嵌入；行为全部一致的 33 条中仅 1 条不同。但同一数据根重置夹具重跑同一 `drive-full` 的归一化事件：原始 A 34 条、B 33 条不一致（A 在 `app.ready` 前多发 `window.key(w2)`）；对齐启动激活事件后仍差 1 条：A `app.ready{appActive:true,keyWindow:"w2"}` vs B `{appActive:false,keyWindow:""}`。按规格第 6/9 节不能忽略该字段。证据 `05-boundary.txt`、`21-cross-route-compare.txt`。 |
| MC-03 | 并行双实例各双窗、不同路径同名文档，互不串扰 | **通过** | 每路线同一数据根并行 2 实例×2 窗共 4 窗 4 份不同路径 `记录.md`：同时存活采样 71/71（约 3.96s，A）、70/71（约 3.89s，B）；两实例 exit 0；docKey 集合各自等于期望且不相交；dump 状态仅含各自 locator/编辑/备注；`sessions/i1|i2` journal 各 3 条且 docKey 不交叉；无 commit 时文件全未变。仍观测到同实例双窗 journal `seq=[1,1,2]` 重复（OBS-ADR01-R02，未阻塞）。证据 `16-dual-assertions.txt`、`16-dual-route-A/B.txt`。 |
| MC-04 | 双窗焦点/keyWindow、真实键盘、中文组合态、选区、命令只到当前 keyWindow、跨实例夺焦拒绝与恢复、不同草稿、撤销、事件 | **通过**（另：启动时首帧前焦点字段的失败归 MC-10/DEF） | 两路线均 exit 0；`window.focus_request` 均 `ok=true,appActive=true`；`window.key` 含 w1/w2 且 `appActive=true`；菜单/快捷键/页面命令 routed 三元组 `(w2,save,menu)`、`(w1,undo,menu)`、`(w1,save,key)` 且全部 `window==keyWindow`，无 rejected；键盘 NSEvent 输入产生 w1 setNote；原生输入法 `ime.marked ""→zhong` 期间无 edit/commit/command，`ime.committed` 含“中”，path=native-input-client；cell/note 选区、w1 撤销仅回退 w1 备注；首次 dump w1 committed=false/w2=true，最终 w1 备注“验收合成文档甲。q”、w2 备注“验收合成文档乙。”，甲/乙文件按预期写入、丙不变。跨实例夺焦：i1 首次 save 在 i2 聚焦期间被 `command.rejected reason=no_focus_window` 拒绝且未写盘，重新聚焦后 save routed 成功，仅 i1/甲 变化，i2 无命令事件且其余 5 文件不变。注：`drive-full` 的额外检查 `B.ready_app_active_key` 因 B 冷启动未激活失败，已计入 DEF。证据 `10-scenario-route-A/B.txt`、`11-cross-route-A/B.txt`。 |
| MC-05 | 关窗、资源释放与重开恢复草稿，重复开关稳定 | **通过** | 单次：两路线 `close` 后 `window.closed=1(w1)`，重开 w1 `window.opened` 次数 w1=2/w2=1，`draft.recovered{records:1,torn:false,skipped:0}`，w1 状态 `141.5/rev1/committed=false`、w2 保持 `201.0/rev0`，文件未变，exit 0。重复 5 次：`window.closed` 5 次均 w1，w1 打开 6 次、w2 1 次；关窗后每次恢复 records `1,2,3,4,5` 且无撕裂；最终 w1 `155.5/rev5`、w2 `242.5/rev1`、文件未变、无 rejected、exit 0。证据 `12-close-assertions.txt`、`12-close-route-A/B.txt`、`13-repeat-route-A/B.txt`。 |
| MC-06 | 实际可证明离线启动、交互/提交与退出，未改系统网络/安全提示 | **通过（沙箱内实测；B 首帧前非前台归 DEF）** | 127.0.0.1 回环对照：沙箱外 exit 0 `CONNECT_OK`，`sandbox-exec -p '(version 1)(allow default)(deny network*)'` 内 exit 0 `CONNECT_FAIL PermissionError [Errno 1] Operation not permitted`。两路线在沙箱内启动双窗 exit 0，编辑 2 条 `setCell`，`save`(w1 menu/w2 key) 均 routed 且 2 条 `commit.done`，甲乙磁盘散列变化且含 `191.5`/`292.5`，丙不变，数据根无临时文件。额外断言 `B.offline_ready_operable` 失败（B `app.ready` keyWindow 空/appActive false），与 DEF-ADR01-R01 同因；随后 drive 的 focus 步骤内保存提交均成功。证据 `15-offline-assertions.txt`、`15-offline-route-A/B.txt`。 |
| MC-07 | 退出后无新增残留 | **通过** | 6 个主目录 WebKit/Caches/SavedState 路径均不存在；TMPDIR 中 8 条历史 adr01 条目名称与 mtime（02:43:29–02:54:30）与上一轮完全一致，未删改；无 `Adr01Route` 残留进程；自建数据根无隐藏临时文件（0 条）。证据 `24-residue-check.txt`（对照上一轮 `20-final-residue.txt`）。 |
| MC-08 | 异常退出另一实例不受影响；干净/撕裂草稿恢复；原件不损坏 | **通过** | 每路线仅对自建 victim PID 发 SIGKILL（exit -9）；0.3s 后 survivor 存活并完成 404.5/“验收幸存实例继续”与 exit 0，无 victim docKey 事件；victim 重启 `records=2,torn=false` 恢复 303.5/“验收崩溃前草稿”/rev2/committed=false；追加截断尾行后 `records=2,torn=true` 状态相同；甲/乙/丙散列未变。证据 `17-crash-assertions.txt`、`17-crash-route-A/B.txt`。 |
| MC-09 | 故意错配文档身份拒绝且不覆盖；未打开旧数据不变 | **通过** | 应用打开原文件后验收员线程在 `doc.opened` 后外部改写甲（base `66b75b69…` → 外部 `dc1b8a3d…`），再经 w1 焦点保存：两路线先 `command.routed{name:save,keyWindow:"w1"}` 后 `command.rejected{reason:"fingerprint_mismatch",diskFingerprint:"dc1b8a3d…"}`，无 `commit.done`；磁盘保持外部散列、草稿 c00=505.5/committed=false 保留、乙/丙未变，exit 0。证据 `14-identity-assertions.txt`、`14-identity-route-A/B.txt`。 |
| MC-10 | 冷启动至可操作、峰值内存、体积依赖测量可复算、口径诚实 | **未通过（B 可操作冷启动 0/30；其余通过）** | 验收员新测冷启动 N=30/路线（解锁会话）：A 有效 30/30、exit0、可操作 **30/30**（`pagesReady=2,keyWindow="w2",appActive=true`），外部 min 368.50/中位 388.30/P95 437.72/max 496.55ms；B 有效 30/30、exit0，但可操作 **0/30**（全部 `keyWindow=""、appActive=false`），外部 min 250.04/中位 267.50/P95 369.49/max 405.35ms（仅记录，未达可操作门槛）。最小复现三连：A 3/3 `appActive:true,keyWindow:w2` 且 `app.ready` 前 `window.key(w2)`；B 3/3 `appActive:false,keyWindow:""` 且无预就绪 `window.key`。内存 N=30 两路线完整 exit0+1 条 metrics：外部 RSS 最大 A=104368KB/B=105536KB，phys_footprint 中位 A=28617.1/B=28913.2KB（仅宿主主进程、不含 WebKit XPC；采样 100ms；与施工解锁值不同属不同会话，不覆盖施工值）。新构建体积依赖与施工一致。独立重算施工原始 JSON 完全吻合：启动 N30 可操作 30/30、P95 A=393.29/B=338.73；内存 RSS 最大 111696/118032、phys 中位 30777.2/34209.2；体积 328/6964KB 等；权重 11/11 复算 A=85.00/B=75.00。证据 `18-startup-raw.json`、`18-measure-startup.txt`、`18-startup-assertions.txt`、`19-memory-raw.json`、`19-measure-memory.txt`、`19-memory-assertions.txt`、`20-weights-recompute.txt`、`23-defect-b-startup-repro.txt`。 |
| MC-11 | 第 05 节权重 30/25/20/15/10、1–5 分制复算一致；建议/有限路线不冒充放行 | **通过** | 独立读施工 `weights.json`/`scores.json`：权重和 100 且键为 保真度30/可联动25/交互20/性能15/维护成本10；分数均 1–5 整数；Σ分×权重/5：A=(4×30+4×25+4×20+5×15+5×10)/5=425/5=85.00，B=(4×30+4×25+4×20+3×15+3×10)/5=375/5=75.00；保真度仅评宿主承载层并注明办公引擎待 ADR-02；ADR 状态“建议（有限路线）”不构成发布或阻塞结论。证据 `20-weights-recompute.txt`。 |
| MC-12 | 交付物完整（候选/兼容/迁移/退出、矩阵、ADR 边界、第二平台风险、撤换演练、许可/平台待确认、UI 缺口留证）；专用 API 仅在适配层 | **通过（静态审计；运行时声明见 DEF）** | 独立审计 27/27 通过：候选 A/B/B'、兼容、迁移、路线级与试验级退出；ADR 第 05 节准入/硬门槛、权重公式、软硬件与样本口径、第二平台（Windows/WebView2/WIN-01/WinUI）、原生桥边界、最小文件授权、sandbox 离线证据、资源释放与关窗顺序、宿主桥撤换演练（办公引擎属 ADR-02 未做）、失败回退、许可/公证/平台待确认、UI 缺口按第 28 节留证；矩阵 28 项含 Windows/办公引擎/UI/分发 UNTESTED 与 B' 未启用；专用 API 仅在适配层、共享页面经受限桥。限制：候选“实现前”时序未纳入版本控制无法独立证明（LIM）；矩阵/ADR 声称两路线启动激活对齐与 B 可操作 30/30 与本会话实测不符（并入 DEF-ADR01-R01）。证据 `22-static-doc-audit.txt`、`05-boundary.txt`。 |
| MC-13 | 未触碰旧入口/用户文件/全局工具链/正式写入策略；证据脱敏且只用合成数据 | **通过** | 验收前后 10109 个受保护文件（experiments、施工及既有证据、上一轮验收证据、mac/win/qa/fixtures、规划/校验器/任务原表、既有构建等）SHA-256 与 mtime 0 变更 0 缺失；分支/HEAD/索引散列不变；未安装依赖、未断网、未改系统权限；自写夹具仅合成文档；本会话证据扫描个人主目录绝对路径前缀与个人用户名 0 命中、无密钥字面、无真实数据/录制。证据 `01-pre-state.json`、`25-worktree-and-manifest.txt`。 |
| MC-14 | 独立验收不改被验对象、不代修、不覆盖施工/上一轮证据；只操作授权路径与自建进程 | **通过** | 新增仅本会话证据目录、本会话构建目录、专属 `/tmp/adr01-review-01-continue-01/` 与规则允许的任务记录；未改 experiments 源码、施工测试/制品/证据、上一轮验收证据、校验器；仅关闭自建 Popen 或对自建 victim PID 发 SIGKILL；未操作他人窗口/进程。自身脚本失败保留于 `30-review-failures.txt`。 |
| MC-15 | 交接与看板一致，状态如实，下一就绪卡按依赖判定 | **通过（按 REWORK 交接）** | 因 MC-02/MC-10 未通过，不置 DONE；按可返工规则将 ADR-01 退回 `ACTIVE`、保留施工 owner、清空 blocker、写本轮 reviewer 意见与新证据、resume 指向 DEF-ADR01-R01 修复与复测；current 保持 ADR-01；ADR-02/PACT-01 仍 TODO 不放行；`python3 docs/workstation/check.py --sync` 与无参数检查退出 0（见 `26-final-handoff-check.txt`）。 |

## 2 缺陷单（可执行，施工修复范围）

### DEF-ADR01-R01　路线 B 直接冷启动未前台/无 keyWindow，冷启动可操作 0/30 且两路线事件不一致

- **等级**：S1（阻断本卡必过门槛 MC-10/MC-02；非数据错写，未发现文件覆盖或旧数据变化）
- **发现任务/版本**：ADR-01 独立验收续派 ADR-01-review-01-continue-01；被验对象 ADR-01-build-01-continue-03 / 本会话从当前工作副本新构建 B `a10a456d…3fe1`。
- **最小复现**（合成数据，解锁 Aqua；与共享复验脚本一致直接执行二进制）：
  ```sh
  python3 docs/workstation/evidence/ADR-01/ADR-01-review-01-continue-01/c01_fixtures.py <新临时根>
  <本会话构建>/Adr01RouteB.app/Contents/MacOS/Adr01RouteB \
    --root <新临时根> --instance rp1 \
    --open <新临时根>/甲/记录.md --open <新临时根>/乙/记录.md \
    --event-log <临时日志> --quit-after-ms 1200
  # 读取 <临时日志> 中 app.ready payload
  ```
  同一复现脚本另见 `c01_suite.py startup`（N=30/路线）与 `23-defect-b-startup-repro.txt`。
- **期望**：直接冷启动双窗后 `app.ready` 时两窗口 `pagesReady=2`，系统 `keyWindow` 非空（最后打开窗口，A 为 `w2`）、`appActive=true`；冷启动可操作 N=30 为 30/30；与 A 同一驱动下归一化事件序列一致（含 `app.ready` 的 `keyWindow/appActive` 及启动期 `window.key` 约定）。
- **实际**：本会话 B 连续 33 次直接冷启动（N=30+最小复现 3）均 `app.ready {appActive:false, keyWindow:"", pagesReady:2}`，无 `app.ready` 前 `window.key`；首次驱动 `focus` 后才 `ok=true/appActive=true`（`10-scenario-route-B.txt`）。A 同法 30/30+3/3 符合。施工原始 `12-startup-raw.json` 声称 B 可操作 30/30、`ADR-01-DECISION.md` 第 14 节声称“两路线启动激活对齐”，与本会话直接复现和当前源码不符：`experiments/ADR-01/route-a-wkwebview/HostApp.swift` 启动调用 `NSApp.activate(ignoringOtherApps: true)` 并 `makeKeyAndOrderFront`；`experiments/ADR-01/route-b-tauri/src/host.rs` 的 `setup()` 仅 `open_window(...)`，未在发出 `app.ready` 前激活应用或令最后窗口取得系统 keyWindow。
- **影响**：B 路线按规格第 9 节不可判定为“冷启动至可操作”；两路线归一化事件因 A 多 1 条启动 `window.key(w2)` 与 `app.ready` 字段不同不能逐条一致；离线沙箱内同样出现（但 drive 内 focus 后编辑/提交/退出正常）。
- **允许修改范围**：仅 `experiments/ADR-01/route-b-tauri/src/host.rs`（启动 `setup()`/`maybe_ready` 前的 Tauri/NSApplication 激活与最后窗口成为系统 keyWindow 的宿主适配实现；平台 API 仍只留适配层），必要时对应试验注释/决策文档追加变更记录；不得修改共享规格 `spec/adr01-spec-v1.md` 的可操作判定、不得改 `shared-web/` 业务逻辑、不得改施工证据/验收脚本断言来规避，不得改其他原任务文件。
- **复测要求**：在新构建目录从源离线重建 B（同时确认 A 不回归）；解锁 Aqua 会话重跑 `c01_suite.py startup`：两路线 N=30 均可操作 30/30、exit 0；重跑 `scenario`（含 `app.ready` appActive/keyWindow）、`offline`（沙箱内启动/提交/退出且 ready 可操作）、`cross-route-compare`（归一化事件完全一致）；并回归 `cross`/`close`/`identity`/`dual`/`crash`/`memory`/`weights`/边界/文档审计/residue/被保护清单。修复后由新独立验收会话复核全部必过条件，仍全部通过才可置 DONE。

## 3 实测命令、退出码与结果摘要

| 命令 | 退出码 | 结果 |
|---|---|---|
| `python3 docs/workstation/check.py`（验收前） | 0 | `OK 32 tasks, 104 cases, current ADR-01` |
| `bash experiments/ADR-01/route-a-wkwebview/build.sh <本会话构建>/Adr01RouteA.app` | 0 | 3.66s，version 0.1/1，codesign 0 |
| `bash experiments/ADR-01/route-b-tauri/build.sh <本会话构建>/Adr01RouteB.app <本会话构建>/target` | 0 | 46.15s，离线，version 0.1/1，codesign 0 |
| `python3 <本会话证据>/c01_suite.py buildverify` | 0 | 8 条 PASS（版本、签名、产物、共享页面、432 包） |
| `python3 <本会话证据>/c01_suite.py boundary` | 0 | 14/14 PASS |
| `python3 <本会话证据>/c01_suite.py scenario` | 1 | 两路线焦点/键盘/IME/选区/命令路由/草稿隔离/撤销/写盘全部 PASS；仅 `B.ready_app_active_key` FAIL（DEF-ADR01-R01） |
| `python3 <本会话证据>/c01_suite.py cross` | 0 | 20/20 PASS（跨实例夺焦拒绝、恢复保存、文件隔离） |
| `python3 <本会话证据>/c01_suite.py close` | 0 | 28/28 PASS（单次与 5 次关窗重开恢复；首轮因自写断言口径失败，已修自写脚本重跑） |
| `python3 <本会话证据>/c01_suite.py identity` | 0 | 18/18 PASS（外部改写后 fingerprint_mismatch 不写盘；首轮因自写断言口径失败，已修自写脚本重跑） |
| `python3 <本会话证据>/c01_suite.py offline` | 1 | 沙箱探针对照、两路线编辑/命令/commit/写盘/无残留 PASS；仅 `B.offline_ready_operable` FAIL（同上 DEF） |
| `python3 <本会话证据>/c01_suite.py dual` | 0 | 12/12 PASS（双实例四窗隔离；首轮因自写 docKey 路径口径失败，已修自写脚本重跑） |
| `python3 <本会话证据>/c01_suite.py crash` | 0 | 14/14 PASS（SIGKILL 另一实例存活、干净/撕裂恢复） |
| `python3 <本会话证据>/c01_suite.py startup` | 1 | A 30/30 有效与可操作 PASS；B 有效 30/30 但可操作 0/30 FAIL |
| `python3 <本会话证据>/c01_suite.py memory` | 0 | 两路线各 30 次完整 exit0+1 条 metrics |
| `python3 <本会话证据>/c01_suite.py weights` | 0 | 11/11 复算 PASS，A=85.00/B=75.00 |
| `python3 <本会话证据>/c01_compare.py` | 1 | 原始 27 处错位；对齐启动激活事件后仍 1 处（`app.ready` keyWindow/appActive B 不同） |
| `python3 <本会话证据>/c01_docs.py` | 0 | 27/27 PASS |
| 最小复现 B/A 直接启动 3 次各 | 0 | 脚本命令 exit 0；事件实测 B 0/3 可操作、A 3/3（详见 `23-defect-b-startup-repro.txt`） |
| 残留/清单/脱敏/文档核对脚本 | 0 | 无新增残留；10109 文件 0 变 0 缺；证据个人路径 0 命中 |

## 4 观测、限制与未测范围

- **OBS-ADR01-R01（延续）**：`window.opened` 的 title 仅 `记录.md · <docKey>`，不满足规格第 2 节“标题显示文件名、docKey 与 fingerprint 前 8 位”；页面头部显示 fp 前 8 位。建议澄清规格或实现补齐（未据此阻塞，但请施工一并确认）。
- **OBS-ADR01-R02（延续）**：同实例双窗共用 journal 时每窗 `seq` 从 1 起，实测 `[1,1,2]`；按 docKey 重放正确，但跨窗总序不唯一。
- **OBS-ADR01-R03**：TMPDIR 既有 8 条上一施工/早期会话遗留 adr01 条目（02:43:29–02:54:30）未删改，非本会话产生；已如实登记。
- **LIM-ADR01-R01**：候选方案“实现前记录”文件未纳入版本控制，无法独立证明时序。
- **未测范围**：Windows/WebView2/WinUI 实机；真实办公引擎与 XLSX/DOCX/PPTX 往返/保真；人工鼠标/触控板/录屏/三档截图/视觉与可访问性；Developer ID 签名/公证/安装器/最低系统与许可法务确认；B' AppKit 未启用未测。本卡不构成产品发布或办公引擎保真度结论。

## 5 接续与回退

- **接续**：ADR-01 退回 `ACTIVE`，owner 仍为施工负责人；resume 写明 DEF-ADR01-R01 修复与复测。ADR-02 依赖 ADR-01（未 DONE）、PACT-01 依赖 ADR-01/ADR-02，均不放行；当前无其他就绪独立任务。
- **回退（取消本次验收记录）**：删除本会话新增 `docs/workstation/evidence/ADR-01/ADR-01-review-01-continue-01/` 与 `构建/工作站-M0/ADR-01/ADR-01-review-01-continue-01/`（以及自建 `/tmp/adr01-review-01-continue-01/` 可重建数据），把 tasks.json 中 ADR-01 恢复为本次验收前字段（state=BLOCKED、原 blocker、原 reviewer/resume/evidence），删除 HANDOFF 顶部本条并运行 `python3 docs/workstation/check.py --sync`；施工与上一轮验收证据、既有构建、源码保持不变。
