# 施工记录　ADR-01 宿主离线对照（续派）

- 工单：ADR-01-build-01-continue-03
- 负责人：CodeBuddy DeepSeek V4.1 Flash max a4491c22-c584-4711-999a-f4e76d88aafd
- 续派溯源：原工单 ADR-01-build-01，前一施工会话负责人 9ae61224-9121-418a-8a95-552049b3eca3 于 2026-12-15 03:02 因服务端额度中断，未签施工回执；原任务记录与旧证据、旧构建目录全部保留。
- 日期：2026-12-15
- 状态：施工完成，交独立验收（REVIEW）；本会话不签 PASS、不改其他卡、不启动 ADR-02。

## 1. 领取与现场核对
- `python3 docs/workstation/check.py` 退出 0：`OK 32 tasks, 104 cases, current ADR-01`。
- `git status --short --branch`：`main...origin/main [behind 2]`；已有未提交 `mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift` 与未跟踪 `AGENTS.md`、`docs/`、`experiments/`、`mac/DeskPrototype/`，本轮未改动这些已跟踪源码/原型。HEAD=`c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`。
- 原 tasks.json 中 ADR-01 为 `ACTIVE`，owner 为前一负责人，无其他施工者冲突；已按续派工单把 owner 改为本会话并把原工单/前负责人写入 resume 与本记录/HANDOFF 溯源，执行 `--sync` 与无参数校验均退出 0。
- 阅读：AGENTS.md、STATUS.md、HANDOFF.md、PLAN 第 01/05/06/08/10/11/12/14/27/28/29/33/34 节、TEMPLATES.md、00-CANDIDATES.md、spec/adr01-spec-v1.md、旧证据目录与 experiments/ADR-01 源码/工具。
- 环境：macOS 27.2.1（26B131）arm64，Mac16,12，Apple M4，16 GB；Apple Swift 6.4，cargo 1.98.1，node v24.22.3，Python 3.9.6；无完整 Xcode；Aqua 会话；本轮会话 `IOConsoleLocked=False`、无锁定标志（上一轮 03:0x 日志为锁屏状态，这是上轮 focus/keyWindow 全为 false 的直接环境原因；本轮在解锁会话下复测）。

## 2. 上一轮已有工作与缺口盘点（只读核对，不覆盖）
- **已有可复用**：`experiments/ADR-01/` 两路线源码、spec、00-CANDIDATES、shared-web、构建脚本、旧 harness 与驱动脚本；旧构建目录 `构建/工作站-M0/ADR-01/ADR-01-build-01/`；旧证据 `docs/workstation/evidence/ADR-01/ADR-01-build-01/`（18 个文件，保留不动）。上一轮已保存基础场景、双实例、离线、崩溃、身份、关窗重开与初步体积/残留记录，但：
- **证据不足/未完成**：
  1. 锁屏导致所有 `window.focus_request ok=false`、`keyWindow=""`；命令依赖页面来源回退而非系统焦点，缺少真实焦点/键盘/跨实例交叉命令证据。
  2. 缺少 13 冷启动 N=30 测量；14 内存仅单次采样；无权重评分复算。
  3. 路线 B 未发 `window.key` 事件；两路线 `command` 路由未严格按 keyWindow（页面/快捷键通道按来源窗口回退）；启动可操作未统一；路线 A 启动未激活前台。
  4. `route-b-tauri/build.sh` 传相对 target 目录时产物路径错误（本轮实测 exit 2）。
  5. 缺最终能力矩阵、ADR 决策、限制/回退/许可登记、复验入口与 HANDOFF/看板 REVIEW 交接；缺少重复开关（仅 1 次）与跨实例夺焦负测。

## 3. 本轮改动与边界
仅改动/新增授权范围内对象，未触碰旧入口、用户文件、全局工具链、正式写入策略、分支/索引、已有构建与旧证据：
- 修改试验源码（`experiments/ADR-01/`，均为本试验自有、未跟踪）：
  - `route-a-wkwebview/HostApp.swift`：所有命令统一按系统 keyWindow 路由，无 keyWindow 拒绝 no_focus_window；启动后激活应用并让最后打开窗口取得 keyWindow（与 B 对齐）。SHA-256 `56b2cc38…194b24`。
  - `route-b-tauri/src/host.rs`：命令路由同样严格按 keyWindow；`focus` 取得 keyWindow 时先发 `window.key` 再发 `window.focus_request`；`app.ready` 前若已有 keyWindow 发 `window.key`。SHA-256 `ac5a7cb2…f09b93a`。
  - `route-b-tauri/build.sh`：将传入 target 目录规范为绝对路径，修复相对路径产物错位。SHA-256 `9de3b976…731bb6`。
  - 新增 8+N 个 `tools/drive-continue-*.json` 驱动脚本、`tools/adr01_continue_verify.py`、`tools/adr01_weights.py`；新增 `ADR-01-DECISION.md`、`README.md`；在 `00-CANDIDATES.md` 第 6 节追加变更记录（原文保留）。
- 新建独立构建目录 `构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/`（A/B .app、cargo target 与新 target）。旧构建目录未覆盖。
- 新建证据目录 `docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/`。旧证据目录未覆盖。
- 仅修改本卡 tasks.json 一条、追加 HANDOFF.md 顶部本卡条目并运行 `--sync` 重建 STATUS.md；未改校验器、未提交/推送/发布、未安装全局依赖、未断主机网络、未操作他人进程/窗口；运行过的自建测试实例均已退出或仅被本测试脚本关闭/强杀。

## 4. 构建（可独立重放）
已从源离线构建到本轮新目录，退出码均 0；构建日志已脱敏保存：
- 路线 A：`bash experiments/ADR-01/route-a-wkwebview/build.sh 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/Adr01RouteA.app` → exit 0（约 4s；二进制 SHA-256 `7d60f265…c2d9d0d6`，版本 0.1/1，ad-hoc 签名 `codesign --verify --strict` exit 0；日志 `build-route-A.log`）。
- 路线 B：`bash experiments/ADR-01/route-b-tauri/build.sh 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/Adr01RouteB.app 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/target` → exit 0（cargo 自报增量 12.50s；二进制 SHA-256 `a10a456d…93fe1`，版本 0.1/1，ad-hoc 校验 0；日志 `build-route-B.log`）。首次以相对 target 目录构建 exit 2 的原始失败日志见 `build-route-B-first-run-failed.log` 与 `20-session-failures.txt`。

## 5. 实测命令、退出码与结果摘要
统一复验脚本：`python3 experiments/ADR-01/tools/adr01_continue_verify.py --step core`（exit 0），`--step measure`（exit 0）；也可 `--step all` 或分步执行。脚本支持 `--tmp`、`--n`、`--build-dir`、`--out-dir`，独立验收可指向全新目录避免覆盖本证据。断言文件合计 110 条 PASS、0 FAIL。
- 文件/身份/草稿/焦点/输入（03/05/09）：场景与焦点路由两路线均 exit 0；34 条归一化事件逐字段完全一致（04-cross-route-compare.txt）；IME 原生输入客户端组合态期间无命令/日志；甲/乙按预期、丙不变；身份错配拒绝且不写盘。
- 双实例（06）：同时存活约 3.1s；每实例只出现自己文档 docKey，各自焦点/命令均指向自身 keyWindow，分文件互不串写。
- 离线与残留（07/15）：sandbox-exec 网络拒绝控制探针成立；两路线沙箱内 exit 0 且有 app.ready/commit.done；数据根无临时文件；主目录 WebKit/Caches/SavedState 无新增；TMPDIR 既有 8 条上轮条目未变未删；无残留进程。
- 崩溃与重开（08/10/11/19）：SIGKILL 一个自建实例后另一实例仍存活；干净/撕裂日志重启均恢复 records=2 且状态一致；单次与 5 次关窗重开均恢复草稿且另一窗/文件不变；跨实例夺焦后 no_focus_window 拒绝、恢复聚焦后提交成功。
- 崩溃/身份/重复开关/离线/守卫断言详见各 `*-assertions.txt`、`03..19-*-route-*.txt`。
- 启动（12）：N=30/路线；A 外部 P95=393.29ms（中位 370.54，最大 395.79），B 外部 P95=338.73ms（中位 314.14，最大 378.28）；可操作（pagesReady=2 且 keyWindow=w2 且 appActive=true）30/30 两路线；全部退出 0；原始值 `12-startup-raw.json`，复算 `adr01_weights.py`。
- 内存（13）：N=30/路线，主要指标（宿主主进程，外部每 100ms RSS；不含 WebKit XPC 辅助进程）：A 外部每次峰值中位/最大 110752/111696KB，phys_footprint 中位 30777.2KB；B 中位/最大 117624/118032KB，phys_footprint 中位 34209.2KB；全部 exit 0 且各有 1 条 host.metrics。原始采样在 `13-memory-raw.json`。
- 体积/依赖（14）：A du -sk 328KB、逐文件 317169B、可执行 304080B、21 条动态依赖（系统框架+Swift 运行时）；B du -sk 6964KB、逐文件 7121428B、可执行 7118128B、18 条动态依赖、Cargo.lock 432 包；均 codesign exit 0。
- 权重（17-weights-recompute.txt）：第 05 节权重 30/25/20/15/10，1–5 分制；A=425→归一化 85.00，B=375→75.00（逐项依据见 weights.json/scores.json 与 ADR）。注意保真度仅评宿主承载层，办公引擎保真度未验，待 ADR-02。

## 6. 本轮失败与修正（保留原文摘要）
- 路线 B 首次构建 exit 2（相对 target 路径导致 binary not found），修正 build.sh 并重建；保留脱敏日志。
- 校验脚本首轮断言误读 dump 索引、边界扫描误报注释/入口 main.swift、夺焦负测首版未先编辑导致磁盘字节未变；均只改自写校验/驱动，逐条记录于 `20-session-failures.txt`，未改写入策略或放宽核心检查。
- 上一轮路线 A 首轮关窗 SIGSEGV 的失败证据保留在旧证据 `ADR-01-build-01/12a-close-reopen-route-A-first-run-crash.txt`，本轮未覆盖旧文件。

## 7. 未测范围（不虚报）
- Windows/第二平台：未在 Windows 构建或运行 Tauri/WebView2、未测 WinUI 宿主、未验证跨平台路径/输入法/文件锁。
- 真实办公引擎与真实 Office 文件、真实软件重开与格式往返：属 ADR-02，本卡未测。
- 真实人工交互录屏、三档窗口截图、视觉基线与可访问性、多显示器/缩放/触控板拖拽/右键菜单：未做，按规划第 28 节留证缺口。
- 分发级签名/公证/安装器/最低系统与许可合规法务确认：未做，仅 ad-hoc 研究原型。
- 内存测量按 spec 只覆盖宿主主进程外部 RSS 与自报，未统计 WebKit XPC 辅助进程总内存；无 100ms 以下瞬时峰值采样。
- 备选 AppKit B' 路线未实现未测（因 Tauri 可用且已实测）；Tauri 未做完整 Tauri bundle 打包（bundle.active=false，直接用 build.sh 组 .app）。
- 未做旧数据迁移（本卡本就不迁移任何用户数据）；未做真实用户实验/凭据/个人配置访问。

## 8. 下一步、复验入口与回退
- 下一动作：独立验收会话在其他新目录从源构建 A/B（命令见 `experiments/ADR-01/README.md` 或本记录第 4 节），独立重放双实例/交叉命令/重复开关/离线与异常终止；可调用 `adr01_continue_verify.py --build-dir <验收构建目录> --out-dir <验收新证据目录> --tmp <验收临时目录> --step all` 或自写检查；复算 `adr01_weights.py --evidence-dir <验收新证据目录>`。不得改被验对象、旧证据或本证据。
- 通过后由验收员置 DONE 并衔接 ADR-02；未达标时退回 ACTIVE 并只返工指出的具体原因。
- 回退（本续派卡）：删除 `docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/`、`构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/` 与新增的 `experiments/ADR-01/tools/*continue*`、`ADR-01-DECISION.md`、`README.md`、回退 `00-CANDIDATES.md` 第 6 节追加内容并恢复 `HostApp.swift`/`host.rs`/`build.sh` 本轮改动；把 tasks.json 中 ADR-01 恢复为本轮接手前的 ACTIVE/原 owner/resume（或由验收决定），删除 HANDOFF 本卡条目并运行 `python3 docs/workstation/check.py --sync` 与无参数检查。旧 `ADR-01-build-01` 证据/构建与原工作区文件不受影响；如需整体退出 ADR-01 试验则按 `00-CANDIDATES.md` 第 5 节删除 `experiments/ADR-01/` 并清空 tasks/看板引用。
