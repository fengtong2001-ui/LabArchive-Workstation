# ADR-01 独立验收计划（续派）

工单 ADR-01-review-01-continue-01　日期 2026-12-15
验收员 CodeBuddy DeepSeek V4.1 Flash max b209d108-734b-439f-b82d-2460ff1b77fe
被验对象 ADR-01-build-01-continue-03（施工负责人 CodeBuddy DeepSeek V4.1 Flash max a4491c22-c584-4711-999a-f4e76d88aafd）
续接 ADR-01-review-01（上一验收员 0c8e5768-d8f4-4f37-8a2f-32ce87fb183c，因锁屏置 BLOCKED）

## 0 判定标准形成时序

本计划在任何独立复核命令、构建或运行试验进程之前落盘。判定标准只来自任务原表 `docs/workstation/tasks.json`、本工单、规划书第 05/06/08/10/11/12/14/27/28/29/33/34 节与原始输入 `experiments/ADR-01/spec/adr01-spec-v1.md`、`experiments/ADR-01/00-CANDIDATES.md`、`experiments/ADR-01/ADR-01-DECISION.md`。施工和上一轮验收的记录只作定位线索，不作为通过依据；不修改被验对象、施工证据或上一轮验收证据。

## 1 前置核对与本次范围

- 先只读核对 `STATUS.md`、`HANDOFF.md`、`python3 docs/workstation/check.py`、`git status --short --branch`、tasks.json 中 ADR-01 卡与上一轮验收矩阵第 3 节。
- 只读检测本次会话锁屏状态（CoreGraphics `CGSSessionScreenIsLocked`、`kCGSSessionOnConsoleKey`、`launchctl managername`、`ioreg`）。上一轮因锁屏阻塞；本次观察到已解锁。
- 本次补验重点（上一轮矩阵第 3 节）：两路线焦点与 keyWindow、菜单/快捷键/页面命令只到当前 keyWindow、跨实例夺焦拒绝与恢复、保存写盘与撤销/草稿隔离、外部改动后 `fingerprint_mismatch` 拒绝不写盘、关窗释放与重开（含 5 次重复）、离线沙箱内的启动/交互/提交/退出、冷启动可操作 N=30（pagesReady=2 且 keyWindow 非空且 appActive=true）。覆盖/重确认 MC-04、MC-05、MC-06、MC-09、MC-10，并确认 MC-01/02/03/07/08/11/12/13/14/15 不回归。
- 验收员在新目录 `docs/workstation/evidence/ADR-01/ADR-01-review-01-continue-01/` 记录新增证据，在 `构建/工作站-M0/ADR-01/ADR-01-review-01-continue-01/` 从当前工作副本源码从源离线重建两目标，使用专属 `/tmp/adr01-review-01-continue-01/` 合成夹具与数据根；不读取、修改用户实验、凭据或个人配置。

## 2 必过条件（最终判定）

| 编号 | 条件 | 判定方式 |
|---|---|---|
| MC-01 | 两路线从源离线独立构建运行，有重放命令 | 新构建目录执行两路线 build.sh，记录退出码、耗时、版本、ad-hoc 签名校验、二进制与 .app 散列、依赖数 |
| MC-02 | 两条路线真实不同宿主、同一逻辑数据/交互/测量，不是换壳 | 静态核对源码/配置/共享页面同源；同一驱动与夹具在两路线运行，归一化事件逐字段一致 |
| MC-03 | 并行双实例各双窗、不同路径同名文档，互不串扰 | 自建数据根下 4 窗 4 不同路径同名 `记录.md`；同时存活采样、docKey 集、dump、journal、事件与文件隔离 |
| MC-04 | 双窗焦点/keyWindow、真实键盘、原生中文组合态、选区、命令只到当前 keyWindow、跨实例夺焦拒绝与恢复、不同草稿、撤销、事件齐全 | 锁定环境解锁后重跑自写 `drive-full`：focus 均 ok=true、window.key 实际发出、菜单/快捷键/页面命令 routed 且 window==keyWindow、另一窗/另一实例无对应事件与文件变化；跨实例：实例 1 获焦并改，实例 2 夺焦后实例 1 save 被 rejected(no_focus_window) 不写盘，实例 1 重新获焦后 save 成功；键盘 NSEvent 输入、原生输入法组合期静默与提交“中”、cell/note 选区、页内编辑/撤销隔离 |
| MC-05 | 关窗、资源释放与重开恢复草稿，重复开关稳定 | 当前窗 close 产生 window.closed=1，重开恢复草稿（draft.recovered 含记录、状态一致），另一窗不变；同一窗重复关/开 5 次每次 window.closed 累计与恢复状态正确；退出码 0、无残留进程/数据根临时文件 |
| MC-06 | 实际可证明离线启动与退出（含提交/写盘），未改系统网络/安全提示 | `sandbox-exec (deny network*)` 内外 127.0.0.1 探针对照；两路线在沙箱内完成双窗启动、页内编辑、focus、save 提交写盘、退出，退出码 0，磁盘散列变化且内容正确，旧文档丙不变，数据根无临时文件 |
| MC-07 | 退出后无新增残留 | 运行前后主目录 6 个应用路径、TMPDIR 中 adr01 条目、自建进程、数据根临时文件核对；既有条目只登记不删除 |
| MC-08 | 异常退出另一实例不受影响；干净/撕裂草稿恢复；原件不损坏 | 只对自建 victim PID SIGKILL，另一实例存活并完成后续编辑退出；重启恢复 records/torn 与状态；文件未变 |
| MC-09 | 故意错配文档身份拒绝且不覆盖；未打开旧数据不变 | 外部改写甲后经焦点+菜单保存，期望 `command.rejected reason=fingerprint_mismatch`，磁盘保持外部散列，草稿保留；乙/丙未变 |
| MC-10 | 冷启动至可操作、峰值内存、体积依赖测量可复算、口径诚实 | 验收员自测冷启动 N=30/路线，可操作=app.ready pagesReady==2 且 keyWindow 非空且 appActive=true，30/30；内存 N=30/路线；体积依赖实测；独立复算施工原始 JSON 统计与权重一致；口径披露核对 |
| MC-11 | 权重 30/25/20/15/10、1–5 分制复算一致；建议/有限路线不冒充放行 | 独立复算加权 A=85.00/B=75.00，依据与原始测量一致；ADR 明示建议/有限路线、办公引擎待 ADR-02 |
| MC-12 | 交付物完整（候选/兼容/迁移/退出、矩阵、ADR 边界、第二平台风险、撤换演练、许可/平台待确认、UI 缺口留证） | 独立文档与边界审计，核对第 05/06/08/11/12/14/27/28/34 节与工单要求；未验标 UNTESTED；专用 API 仅在适配层 |
| MC-13 | 未触碰旧入口/用户文件/全局工具链/正式写入策略；证据脱敏合成数据 | 验收前后被保护文件散列/mtime 清单比对；git 分支/HEAD/索引不变；证据扫描无个人绝对路径/密钥/真实数据 |
| MC-14 | 不修改被验对象、不代修、不覆盖施工与上一轮验收证据；只操作授权路径与自建进程 | 前后清单；新增仅本会话证据/构建/专属临时与任务记录；仅关闭自建 Popen/对自建 victim SIGKILL |
| MC-15 | 交接与看板一致，状态如实，下一就绪卡按依赖判定 | 全过后置 DONE、reviewer 本会话实名、current 指向 ADR-02（REF-01/ADR-01 前置均 DONE）；如实记录未验与观察；`check.py --sync` 与无参数检查均 exit 0 |

## 3 方法与禁止事项

1. 使用验收员自写脚本、自建合成夹具与驱动 JSON；施工脚本只作定位线索，不导入执行作判定；上一轮验收员自写脚本可复用但须在新目录/新临时根重跑并保留新输出。
2. 只写本会话证据目录、本会话构建目录、`/tmp/adr01-review-01-continue-01/` 及规则允许的 tasks.json/HANDOFF.md/由脚本生成的 STATUS.md。
3. 不修改实现、测试、制品、施工证据、上一轮证据、校验器；不提交、推送、发布、安装依赖、申请权限、断主机网络、操作他人窗口/进程；只关闭/强杀自建测试实例。
4. 记录实际命令、退出码、期望与实测、失败原文摘要、自身脚本失败（保留并只改自写脚本）、未测范围、下一步与回退。证据脱敏为占位符。
5. 每个必过条件逐条判定；任何一项不通过不得置 DONE；环境或真实应用阻塞则置 BLOCKED 并写解除条件；不降级门槛、不伪造结果。
