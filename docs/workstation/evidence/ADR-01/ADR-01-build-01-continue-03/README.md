# ADR-01 续派证据与复验入口

工单：ADR-01-build-01-continue-03（续接 ADR-01-build-01）。全部证据为本轮新目录，旧证据 `ADR-01-build-01/` 原样保留。
工作目录：仓库根。本文档内均为相对仓库路径，不含个人绝对路径。

## 文件索引
- `01-env-and-build.txt`：系统/会话解锁状态/工具链/两产物版本签名散列。
- `02-source-hashes.txt`：实验源码、共享页面、工具与合成夹具 SHA-256；本轮构建命令与退出码。
- `03-scenario-route-A/B.txt` + `03-scenario-assertions.txt`：完整双窗交互、合成文档散列变化、事件与断言。
- `04-cross-route-compare.txt`：两路线归一化事件逐字段对照（34 条完全相同）。
- `05-focus-routing-route-A/B.txt` + 断言：双窗焦点、keyWindow、命令只到当前窗。
- `06-dual-instance-route-A/B.txt` + 断言：并行双实例（同名不同路径文档、隔离与 docKey 不相交）。
- `07-offline-sandbox-route-A/B.txt` + 断言：sandbox-exec 网络拒绝对照 + 两路线离线启动/提交/退出。
- `08-crash-recovery-route-A/B.txt` + 断言：SIGKILL 一实例后另一实例存活、干净与撕裂草稿恢复。
- `09-identity-mismatch-route-A/B.txt` + 断言：外部改动后身份错配拒绝、不写盘。
- `10-close-reopen-route-A/B.txt` + 断言：单次关窗重开恢复草稿。
- `11-repeat-close-open-route-A/B.txt` + 断言：5 次关窗重开。
- `12-measure-startup.txt` + `12-startup-raw.json` + `12-startup-assertions-A/B.txt`：冷启动 N=30 原始值与统计。
- `13-measure-memory.txt` + `13-memory-raw.json`：峰值内存 N=30（每次全部采样值）。
- `14-measure-size-deps.txt` + `14-size-raw.json`：分发体积、文件散列、动态依赖。
- `15-residue-check.txt`：主目录/TMPDIR 前后状态、进程残留（含上轮既有 TMPDIR 条目说明）。
- `16-boundary-check.txt`：核心/共享页面平台 API 边界与打包资源一致性静态检查。
- `17-weights-recompute.txt` + `weights.json` + `scores.json`：测量复算与权重复算。
- `18-worktree.txt`：工作树/HEAD/索引状态记录。
- `19-cross-instance-focus-route-A/B.txt` + 断言：第二自建实例夺焦后 no_focus_window 拒绝与恢复。
- `20-session-failures.txt`：本轮自身失败与修正原文摘要。
- `CAPABILITY-MATRIX.md`：两路线能力矩阵（PASS/UNTESTED 标注）。
- `WORKLOG.md`：施工记录、未测、回退。
- `build-route-A.log`、`build-route-B.log`、`build-route-B-first-run-failed.log`：脱敏构建日志。

## 重放命令（独立验收请使用全新目录，勿覆盖本证据）
```sh
cd <仓库根>
# 1) 从源离线构建两目标到新目录
bash experiments/ADR-01/route-a-wkwebview/build.sh 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/Adr01RouteA.app
bash experiments/ADR-01/route-b-tauri/build.sh 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/Adr01RouteB.app 构建/工作站-M0/ADR-01/ADR-01-build-01-continue-03/target
# 2) 分步或全量运行统一复验（用新 --out-dir/--tmp 保存独立证据）
python3 experiments/ADR-01/tools/adr01_continue_verify.py --step core --out-dir <新证据目录> --tmp <新临时目录>
python3 experiments/ADR-01/tools/adr01_continue_verify.py --step measure --out-dir <新证据目录> --tmp <新临时目录>
# 3) 也可 --step all；若构建在验收员新构建目录，用 --build-dir <新构建目录>
# 4) 从原始 JSON 复算统计与权重（独立验收可指向新证据目录）
python3 experiments/ADR-01/tools/adr01_weights.py --evidence-dir <新证据目录>
```
夹具由 `experiments/ADR-01/tools/make-fixtures.py <数据根>` 确定性生成（合成 ADR01-DOC 1，三份同名不同路径文档）。只启动/关闭本脚本创建的自建测试实例，脚本不会读取用户实验数据或操作其他应用窗口。
