# tests/m1/ — QA-01 统一 M1 验证入口

仅使用 Python 3.9 标准库（无网络、无 GUI、无第三方依赖）。在**全新**的 `--workdir` 与 `--out-dir` 中依次运行当前 M1 全部验证套件并汇总：依赖方向检查、契约/旧消费者/模拟回放、shell、store、links、arch 负测；给出每项 PASS/FAIL、退出码、断言计数、证据日志位置与失败定位，并把**环境不可用**与**测试失败**分开报告。

## 文件

| 文件 | 作用 |
|---|---|
| `m1-suite.json` | 自动化配置：预检必需路径、最小空余磁盘、各步骤（id/category/script/args/timeout/requiredPaths/expected exit/passPattern/expectedPass/expectedFail/stdoutContains）。 |
| `run_m1.py` | 统一 runner：预检（root、配置、全新/空 workdir/out-dir、python 可执行、磁盘、必需路径）→ 逐步骤以子进程执行并写日志 `out-dir/_logs/<step>.log` → 解析 `FAIL <id> | detail`、`SUMMARY ... pass=N fail=M`、退出码与 traceback `File "path", line N` → 输出 `out-dir/m1-report.json`、`out-dir/m1-summary.txt` 与终端摘要。 |
| `self_test.py` | runner 自测：完整干净 M1 运行、失败定位（合成失败步骤）、汇总数不符检出、环境不可用分离（缺失脚本步骤、非空 workdir/out-dir 预检）、配置形状；输出 `03-self-tests.json`。 |
| `fixtures/failing_step.py` | 合成失败夹具（仅自测用，不在默认 M1 套件中）：打印 `FAIL SYNTH_ASSERT | expected 2 got 3` 并抛 `AssertionError`（第 7 行），用于验证断言ID与 traceback 文件:行定位。 |
| `fixtures/summary_mismatch_step.py` | 合成汇总数不符夹具：`SUMMARY QA-FIX pass=1 fail=0` 且退出 0，用于验证即使退出码 0 也能检出断言数不符。 |

## 运行

```sh
cd <仓库根>
# 完整 M1 验证（约 5 秒；退出码 0=PASS，1=测试失败，2=环境不可用）
TMP=$(mktemp -d)
python3 tests/m1/run_m1.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 可选 --root <dir> / --config <suite.json>（供自测与扩展）

# runner 自测（7 PASS / 0 FAIL）
TMP2=$(mktemp -d)
python3 tests/m1/self_test.py --workdir "$TMP2/work" --out-dir "$TMP2/out"
```

`--workdir` 与 `--out-dir` 必须是不存在或为空的目录（不覆盖旧运行/旧证据）。运行后 `out-dir` 包含：

- `m1-report.json`：预检、步骤列表（状态/退出码/耗时/断言计数/失败原因/失败定位/日志路径/失败输出尾部）、`environmentIssues`、`testFailures`、计数、总状态、退出码
- `m1-summary.txt`：同上的人类可读摘要
- `_logs/<step>.log`：每步完整 stdout/stderr 与命令/退出码/耗时
- 各套件自己的输出子目录（`contracts/`、`shell/`、`store/`、`links/`、`arch/`）

## 默认步骤（M1 回放，2026-12-16 计数）

| 步骤 | 套件 | 预期 | 说明 |
|---|---|---|---|
| `arch-checker` | `tools/arch/check_deps.py` | exit 0，`ARCH CHECK PASS`、`violations: 0` | 真实工作台依赖方向/循环检查 |
| `contracts` | `tests/contracts/run_tests.py` | pass=97 fail=0 exit 0 | PACT-01 契约、旧 v1.0 消费者、36 步模拟回放 |
| `shell` | `tests/shell/run_tests.py` | pass=46 fail=0 exit 0 | SHELL-01 T01/T06 子集/第 33 节布局 |
| `store` | `tests/store/run_tests.py` | pass=27 fail=0 exit 0 | STORE-01 日志/T04 草稿重启与崩溃/并发幂等 |
| `links` | `tests/links/run_tests.py` | pass=25 fail=0 exit 0 | LINK-01 三节点/四种粘贴/T02/T03 |
| `arch` | `tests/arch/run_tests.py` | pass=20 fail=0 exit 0 | ARCH-01 边界负测（含编辑器互引必需反例） |

合计 6 个步骤、215 条套件断言（arch-checker 为工具检查，不计入断言数）。

## 状态与退出码（环境不可用与测试失败分开）

- `PASS`：步骤退出码等于预期、必含输出存在、无 `FAIL` 断言行、若有 `SUMMARY` 则 pass/fail 计数与配置一致。
- `FAIL`：退出码不符、出现 `FAIL` 断言行、`SUMMARY` 缺失/计数不符（expectedPass/expectedFail）、必含输出缺失或超时；记入 `testFailures`，并由 `failedAssertions`、`failureReasons`、`failureLocation`（traceback 文件:行，或断言 id/脚本）定位。
- `ENV_UNAVAILABLE`：预检失败（root/配置无效、workdir/out-dir 非空、python 不可执行、磁盘不足、必需路径缺失）或步骤脚本/前置路径缺失/无法启动；记入 `environmentIssues`，不算测试失败。
- 退出码：`0` 全部 PASS；`1` 存在任何测试失败（即使同时有环境问题）；`2` 无测试失败但存在环境不可用。

## 边界与限制

- 仅调用既有各套测试入口；**不修改** `contracts/`、`core/`、`shell/`、`hosts/`、既有各套 tests 的断言与行为、`tools/arch/` 既有规则；不启动 GUI、不联网、不安装依赖；不改 `.github` 旧工作流、不提交/推送。
- 默认套件为新工作台 M1 边界模拟器（非真实 GUI/Office/引擎）；各套断言数变化时需同步更新 `m1-suite.json`（runner 会以 `summary_mismatch` 报出）。不解析除 `FAIL <id> | detail` 与配置正则之外的自定义输出格式；动态导入/真实平台环境不在本入口范围。
