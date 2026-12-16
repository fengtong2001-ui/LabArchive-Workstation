# ADR-01 两条宿主路线能力矩阵

工单：ADR-01-build-01-continue-03（续接 ADR-01-build-01）　日期：2026-12-15
路线 A：Swift + WKWebView（AppKit 宿主，自建 WKScriptMessageHandler 桥）
路线 B：Tauri 2.12.6（Rust + wry/WebKit 宿主，Tauri IPC 桥）
状态图例：PASS=本轮实测通过；LIMITED=已实测但有边界/未测项；UNTESTED=未测，不计通过；FAIL=实测失败。
本轮证据目录：`docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/`（下文文件名均相对该目录）。
环境：macOS 27.2.1（26B131）arm64，Mac16,12，Apple M4，16 GB，仅 Command Line Tools（xcodebuild 不可用），普通 Aqua 桌面会话且当前已解锁（`IOConsoleLocked=False`），未断主机网络、未操作他人窗口/进程。全部数据为可重建合成夹具，位于专属临时数据根。

| # | 验收项（对应原工单/第 05 节） | 路线 A | 路线 B | 证据 |
|---|---|---|---|---|
| 1 | 离线从源独立构建两目标（不联网安装依赖） | PASS | PASS | build-route-A.log、build-route-B.log（均 exit 0，codesign 校验 0）；首次 B 失败见 20-session-failures.txt |
| 2 | 同一双窗本地数据工作样例（同名不同路径 甲/乙，未打开旧数据 丙） | PASS | PASS | 03-scenario-route-A/B.txt；甲/乙按预期变更、丙字节不变；草稿隔离与最终确认状态正确 |
| 3 | 两条路线使用同一逻辑数据/交互/事件，可逐条对照 | PASS | PASS | 04-cross-route-compare.txt：归一化事件 34 条逐字段完全相同=True |
| 4 | 并行双实例各开同名不同路径文档，互不影响 | PASS | PASS | 06-dual-instance-route-A/B.txt：同时存活采样 60/58 次、约 3.16/3.06 秒；docKey 集合不相交；各自只写自己的文件 |
| 5 | 双窗口系统焦点与 keyWindow 切换 | PASS | PASS | 05-focus-routing-route-A/B.txt：w1→w2→w1 focus_request 均 ok=true；window.key 序列 w2,w1,w2,w1 |
| 6 | 冷启动至可操作（N=30，P95 第 29 样本） | PASS | PASS | 12-measure-startup.txt、12-startup-raw.json：可操作 30/30；外部 P95 A=393.29ms、B=338.73ms，自报中位 357/299ms |
| 7 | 真实键盘事件输入（NSEvent 走窗口事件通道） | PASS | PASS | 03-scenario-route-A/B.txt：key 步骤产生 setNote edit.applied（追加 "a"） |
| 8 | 中文输入法组合态与提交，期间不触发命令/日志 | PASS | PASS | 03-scenario-route-A/B.txt：ime.marked('','ni') 与 ime.committed 之间无 edit.applied/commit.done/command.routed，提交后追加“你”；日志标注 path=native-input-client |
| 9 | 选区（单元格与备注选区） | PASS | PASS | 03-scenario-route-A/B.txt：selection.changed kind 含 cell 与 note；不进日志、不改 rev |
| 10 | 命令只作用于当前焦点窗口（菜单/快捷键/页面通道） | PASS | PASS | 03、05：command.routed 的 window 均等于 keyWindow；w2 保存完成时 w1 仍为草稿；Cmd+S/Cmd+Z/菜单保存结果正确 |
| 11 | 跨实例夺焦后无焦点命令拒绝与恢复 | PASS | PASS | 19-cross-instance-focus-route-A/B.txt：第二自建实例夺焦后 command.rejected reason=no_focus_window，磁盘未写入；重新聚焦后保存成功 |
| 12 | 不同草稿与撤销窗口隔离 | PASS | PASS | 03-scenario-route-A/B.txt：w1 撤销只回退 w1 备注，w2 状态/文件不变 |
| 13 | 关窗、释放与重开恢复草稿 | PASS | PASS | 10-close-reopen-route-A/B.txt：window.closed w1 → 重开 w1、draft.recovered records=1、另一窗 w2 状态不变、文件未变（未保存草稿） |
| 14 | 重复关窗/重开（5 次） | PASS | PASS | 11-repeat-close-open-route-A/B.txt：closed=5、w1 opened=6、recovered records=[0,1,1,1,1,1]，最终两窗状态正确、exit 0 |
| 15 | 实际断网沙箱启动、交互、提交与退出 | PASS | PASS | 07-offline-sandbox-route-A/B.txt：sandbox-exec `(deny network*)` 下 exit 0、app.ready、commit.done 均出现；对照探针沙箱外 CONNECT_OK、沙箱内 CONNECT_FAIL（阻断有效） |
| 16 | 退出无残留（home WebKit/Caches/SavedState、TMPDIR、进程、数据根临时文件） | PASS（见说明） | PASS（见说明） | 15-residue-check.txt：运行前后无差异、无残留进程；详见下方残留说明 |
| 17 | 异常退出（SIGKILL 自建实例）另一实例不受影响 | PASS | PASS | 08-crash-recovery-route-A/B.txt：被强杀后另一实例仍存活并继续产生事件；09 交叉命令另见 06/19 |
| 18 | 异常退出后草稿恢复（干净日志与撕裂末行） | PASS | PASS | 08-crash-recovery-route-A/B.txt：records=2、torn=false/true，恢复后状态字段与强杀前一致；原件字节未变 |
| 19 | 文档身份错配拒绝提交、不覆盖外部改动 | PASS | PASS | 09-identity-mismatch-route-A/B.txt：外部改动后 command.rejected fingerprint_mismatch，磁盘散列保持外部改动值，草稿仍在，乙/丙未变 |
| 20 | 未打开旧数据不变 | PASS | PASS | 03/05/06/07/08/19 各文件散列：丙始终不变 |
| 21 | 峰值内存（N=30，外部 100 ms RSS + 进程自报） | PASS（仅宿主主进程） | PASS（仅宿主主进程） | 13-measure-memory.txt、13-memory-raw.json：外部每次峰值 max 样本 A=111696KB、B=118032KB；phys_footprint 中位 30777.2/34209.2KB |
| 22 | 可分发体积与动态依赖 | PASS | PASS | 14-measure-size-deps.txt、14-size-raw.json：A du 328KB/317169B/二进制 304080B/21 条系统依赖；B du 6964KB/7121428B/二进制 7118128B/18 条依赖；Cargo.lock 432 包；均 ad-hoc 签名校验 0 |
| 23 | 原生桥/平台 API 边界 | PASS | PASS | 16-boundary-check.txt：核心 AdrCore.swift 与 adr_core.rs 无宿主 API 代码引用；shared-web 四文件两路线逐字节同源，A 打包页面与 shared-web SHA-256 一致，B frontendDist=../shared-web；B 能力仅 core:default |
| 24 | 第二平台（Windows）宿主可行性 | UNTESTED | UNTESTED | 本机仅 macOS；B 的 wry/WebView2 Windows 实机、WinUI 宿主均未测；详见 ADR 第 7 节 |
| 25 | 真实办公引擎/真实 XLSX/DOCX/PPTX 保真与联动 | UNTESTED | UNTESTED | 本卡只比较宿主，使用合成 ADR01-DOC；办公引擎与真实格式属 ADR-02 |
| 26 | 真实人工鼠标/触控板/拖拽、录屏、三档窗口截图、视觉基线与可访问性 | UNTESTED/LIMITED | UNTESTED/LIMITED | 交互由自建驱动脚本经窗口事件/输入法协议/页面通道注入，无人工操作录屏；按规划第 28 节登记为 UI 留证缺口 |
| 27 | 分发给最终用户（Developer ID 签名/公证、安装器、最低系统、许可合规） | UNTESTED | UNTESTED | 仅 ad-hoc 签名研究原型；许可与分发条件见 ADR 第 13 节 |
| 28 | 备选原生 AppKit 路线 B' | 未启用 | 未启用 | Tauri 2.12.6 在本机离线依赖可用并成功构建运行，因此不替换为 B'；B' 未实现、未测 |

## 残留说明（第 16 项）
- 用户主目录 `~/Library/WebKit/local.adr01.routeA|B`、`~/Library/Caches/local.adr01.routeA|B`、`~/Library/Saved Application State/...` 运行前后均为不存在；`pgrep` 无 `Adr01Route` 残留进程；数据根无 `*.adr01-tmp`。
- TMPDIR 中在本次运行前已存在 8 个属于上一施工会话（2026-12-15 02:43–02:54）的 `*adr01*` 目录条目；本轮**未删除也未修改**它们，运行前后名称集合与条目的最新 mtime 完全相同（仍在 02:43:29–02:54:30）。这是上轮锁屏/早期默认 WebKit 存储配置留下的既有残留，不归属本轮运行；已如实保留并登记，不据此声称系统 TMPDIR 绝对干净。

## 本轮断言汇总
各断言文件合计 110 条 PASS、0 FAIL（03×22、05×16、06×16、07×10、08×8、09×8、10×8、11×8、12-启动×4、19×10）。所有原始事件、散列、计时与采样值均可由 `experiments/ADR-01/tools/adr01_continue_verify.py` 在隔离目录重放，测量值可由 `adr01_weights.py` 从原始 JSON 重算。
