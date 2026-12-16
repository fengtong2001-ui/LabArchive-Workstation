# MAC-02 独立验收计划（工单 MAC-02-review-01）

- 卡号：MAC-02　图片复制复验　阶段 M0　职责 宿主
- 验收员：CodeBuddy M4 xhigh c20e8573-ba3a-4a5f-9b7a-d251a9bc84a7
- 日期：2026-12-15　被验对象：工单 MAC-02-build-01 的交付与证据
- 前置：BASE-01 已由 BASE-01-review-01 独立验收 DONE；本卡独立于 MAC-01

## 0. 流程如实说明

工单要求「先记录自己会如何判定每条断言」。本会话的判定标准在读取工单与任务原表后、
执行任何命令之前即已确定（下列第 1–3 节），但**本文件是在全部实测完成后才落盘**，
没有在开工前生成时间戳证据。这是本会话的流程缺口，如实登记，不补造时间。

## 1. 我如何判定每条断言（开工前确定）

| 编号 | 断言 | 判定方式 | 通过标准 |
|---|---|---|---|
| A1 | 普通桌面会话可用 | `launchctl managername`、`/dev/console` 属主、WindowServer 进程、无 SSH 变量 | managername=Aqua、console 属主为当前用户、WindowServer 在运行、无 SSH |
| A2 | 快照可独立恢复 | 自写 `mac02r_compare.py` 对恢复目录与 `manifest-detail.tsv` 比对路径全集、数量、SHA-256、权限位、大小 | missing 0、extra 0、不符 0、符号链接 0 |
| A3 | 应用源码与快照一致 | 恢复副本 129 个文件与工作副本逐文件 SHA-256 | 不同 0 |
| A4 | Classic 可复建 | 在本会话目录用 `qa/build-mac-candidate.py` 构建两次 | 退出 0、版本 1.0.5/110、`codesign --verify --strict` 退出 0 |
| A5 | 系统命名板层可用（不经过业务代码） | 自写独立 AppKit 探针写入本会话自建命名板并回读 | `writeObjects` 返回 true、回读与源逐字节相等、退出 0 |
| A6 | 真实桌面自检通过 | 在 Aqua 会话运行 `--preview-copy-self-test` | 三段 PASS、退出 0 |
| A7 | 应用链路可原字节回读 | 自写 harness 与恢复副本 `mac/*.swift` 同源编译，写入全部经 `OfficeImageClipboard.write` | 返回 true、回读长度/SHA-256/逐字节相等、解码尺寸与原始像素一致 |
| A8 | 替换后无旧图 | 同一命名板先后写入两张不同 PNG | 第二次回读等于第二张、不等于第一张、changeCount 递增、解码像素为第二张 |
| A9 | 第二命名板不受影响 | 另建第二、第三块命名板写入与替换 | 第一块 changeCount 不变、内容不变 |
| A10 | 未支持输入不谎报成功 | 空数据与三种无效输入经应用接口写入 | 返回 false、板未被写入、changeCount 不变 |
| A11 | 来源隔离 | 静态核实本会话全部隔离测试源与自检链路；运行时打印本板是否为 general | 无任何 `NSPasteboard.general` 的创建/读取/写入/清空调用；板名均非 general |
| A12 | 回收结果 | 记录本会话自建命名板清单，逐块只读复查并释放 | 复查可读类型为空、释放退出 0 |
| A13 | 施工首轮失败归因 | 读施工 `10`、`11` 原文并用最小片段独立复现该编译错误 | 确认为施工自写隔离测试的 SDK API 用法错误，非应用缺陷 |
| A14 | 被验对象未变 | 验收前后比对分支、HEAD、索引清单散列、工作副本与施工证据 18 个文件散列 | 全部一致 |
| A15 | 与立项日对照 | 原样复跑 `evidence/probe.swift.txt`，对照 `probe.txt`、`mac.txt`、`compare.txt` | 立项日失败点是否复现；三层归因分别记录 |

## 2. 必过条件（工单原文）

1. 真实桌面自检通过；
2. 应用链路通过；
3. 探针通过；
4. 记录回收结果。

任一不满足即不得置 DONE。出现写入 false、字节不等、跳过、自检非零或无普通桌面会话证明时保留 BLOCKED；
出现实际失败时建本卡可复测缺陷单，不得通过改文件、改通用剪贴板或改断言放行。

## 3. 本会话的独立性与禁区

- 另建临时目录 `构建/工作站-M0/MAC-02/MAC-02-review-01/` 与证据目录 `docs/workstation/evidence/MAC-02/MAC-02-review-01/`；
- 不复用施工夹具数据与施工命名板：全部 PNG、无效输入与非 PNG 源由 `mac02r_make_fixtures.py` 现场生成；
- 只用本会话自建的唯一命名板 `labarchive.mac02r.*`；
- 不修改应用源码、夹具、快照、施工证据、校验器；不提交、不推送、不发布；不申请系统权限；
- 不创建、不读取、不写入、不清空通用剪贴板；因此不对其内容作任何断言；
- 只回收本会话新建的命名板与可再生临时资源；不枚举、不清理他人或应用自检留下的板。

## 4. 证据文件（相对 `docs/workstation/`）

| 文件 | 内容 |
|---|---|
| `evidence/MAC-02/MAC-02-review-01/01-pre-state.txt` | 验收前分支、HEAD、索引、状态、未跟踪计数 |
| `evidence/MAC-02/MAC-02-review-01/02-build-evidence-fingerprint-before.txt` | 施工证据 18 个文件验收前散列 |
| `evidence/MAC-02/MAC-02-review-01/03-env-and-session.txt` | 系统、工具链、桌面会话能力、归档散列 |
| `evidence/MAC-02/MAC-02-review-01/04-restore-and-compare.txt` | 独立解包、自写比对、快照自带校验、shasum -c |
| `evidence/MAC-02/MAC-02-review-01/05-build-sign-version.txt` | 两次构建、版本、签名、entitlements |
| `evidence/MAC-02/MAC-02-review-01/06-source-isolation-static.txt` | 来源隔离静态核实 |
| `evidence/MAC-02/MAC-02-review-01/07-independent-probe.txt` | 独立 AppKit 命名板探针四次运行 |
| `evidence/MAC-02/MAC-02-review-01/08-harness-compile.txt` | 隔离 harness 最终版编译与静态核实 |
| `evidence/MAC-02/MAC-02-review-01/08a-harness-first-compile.txt` | 本会话 harness 首轮编译失败原文（保留） |
| `evidence/MAC-02/MAC-02-review-01/09-harness-all.txt` | harness 全量运行 R1–R8 |
| `evidence/MAC-02/MAC-02-review-01/10-harness-per-case-exit.txt` | 逐用例退出码 |
| `evidence/MAC-02/MAC-02-review-01/11-preview-copy-self-test.txt` | 应用自检三次运行与一项负测 |
| `evidence/MAC-02/MAC-02-review-01/12-legacy-probe-comparison.txt` | 立项日同码探针复跑与逐项对照 |
| `evidence/MAC-02/MAC-02-review-01/13-release-and-recycle.txt` | 释放时机观察与回收清点 |
| `evidence/MAC-02/MAC-02-review-01/14-build-first-run-review.txt` | 施工首轮失败复核与施工证据抽查 |
| `evidence/MAC-02/MAC-02-review-01/15-post-state.txt` | 验收后分支、HEAD、索引、工作副本、施工证据复核 |
| `evidence/MAC-02/MAC-02-review-01/mac02r_compare.py` | 自写快照比对工具 |
| `evidence/MAC-02/MAC-02-review-01/mac02r_make_fixtures.py` | 自写合成夹具生成器 |
| `evidence/MAC-02/MAC-02-review-01/mac02r-probe.swift` | 自写独立命名板探针 |
| `evidence/MAC-02/MAC-02-review-01/mac02r-harness.swift` | 自写隔离 harness |
| `evidence/MAC-02/MAC-02-review-01/ACCEPTANCE-MATRIX.md` | 验收矩阵与签署结论 |
| `evidence/MAC-02/MAC-02-review-01/REVIEW-PLAN.md` | 本文件 |
