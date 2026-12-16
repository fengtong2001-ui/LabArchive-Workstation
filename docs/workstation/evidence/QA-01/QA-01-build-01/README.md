# QA-01-build-01 证据入口

工单：QA-01 接入持续验证（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`tests/m1/`（统一 runner `run_m1.py`、外置配置 `m1-suite.json`、自测 `self_test.py`、合成夹具 `fixtures/`、说明 `README.md`）、本证据目录。
复验命令（仅 Python 3.9 标准库，无网络、无 GUI、不修改既有模块/旧证据）：
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`
- `python3 tests/m1/self_test.py --workdir <fresh>/work --out-dir <fresh>/out`

## 交付摘要

- **统一 M1 验证入口** `tests/m1/run_m1.py`：接收 `--root`（默认仓库根）、`--config`（默认 `tests/m1/m1-suite.json`）、必需的全新 `--workdir` 与 `--out-dir`。预检（root、配置合法、workdir/out-dir 不存在或为空、python3 可执行、磁盘余量、必需路径）→ 以子进程按配置依次运行各套件，设置 `PYTHONDONTWRITEBYTECODE=1`，每步写 `out-dir/_logs/<step>.log`（命令/退出码/耗时/stdout/stderr）→ 输出 `out-dir/m1-report.json`、`out-dir/m1-summary.txt` 与终端摘要。
- **自动化配置** `tests/m1/m1-suite.json`：外置 6 个 M1 步骤（id/category/description/script/args/timeout/requiredPaths/expected exitCode/passPattern/expectedPass/expectedFail/stdoutContains）与预检路径；可被本地或后续 CI 直接调用，未修改旧 `.github` 工作流。
- **报告与失败定位**：
  - 每步状态：`PASS` / `FAIL` / `ENV_UNAVAILABLE`；记录退出码、期望退出码、耗时、pass/fail 计数（若配置 `passPattern`）、日志路径、摘要行、失败时输出尾部。
  - `FAIL`（测试/断言/退出码/计数不符/超时）进入 `testFailures`，并给出 `failureReasons`（`exit_code_mismatch` / `summary_missing` / `summary_mismatch` 含 expected/got / `stdout_missing` / `failed_assertions` / `timeout`）、`failedAssertions`（解析 `FAIL <id> | detail`）与 `failureLocation`（优先 traceback 最后一帧 `file:line`，否则断言 id 或步骤原因）。
  - **环境不可用与测试失败分开**：预检失败或步骤脚本/前置路径缺失、无法启动进入 `environmentIssues` / 步骤状态 `ENV_UNAVAILABLE`，不进入 `testFailures`；退出码 `0` 全部 PASS、`1` 存在测试失败、`2` 无测试失败但存在环境不可用。
- **自测** `tests/m1/self_test.py`：S01 完整干净 M1 运行（6/6 PASS，215 断言）；S02 合成失败夹具定位到断言 ID 与 `tests/m1/fixtures/failing_step.py:7`；S03 退出码 0 但汇总计数不符仍检出；S04 缺失步骤脚本报环境不可用且 `testFailures` 为空；S05/S06 非空 workdir/out-dir 预检拒绝且不修改已有文件；S07 默认配置形状。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时 git 状态/HEAD/分支、`check.py` 输出、ARCH-01 DONE / QA-01 TODO、冻结 `contracts/` 56 文件核对、407 个受保护既有文件散列（原 contracts/core/shell/hosts/tools/arch/tests/contracts/tests/links/tests/shell/tests/store/tests/arch/mac/win/qa/experiments）、`tests/m1` 起始不存在、环境工具可用性 |
| `01-env-and-files.txt` | 平台/Python、`tests/m1/` 交付文件 SHA-256 与字节数 |
| `02-m1-run.txt` / `02-m1-report.json` | 全新 workdir/out-dir 运行统一入口的终端摘要与脱敏后完整 JSON 报告（6/6 PASS，215 断言，0 失败，0 环境问题，退出 0） |
| `03-self-test.txt` / `03-self-tests.json` | runner 自测完整输出与脱敏结构化结果（7 PASS / 0 FAIL） |
| `04-failure-env-demo.txt` | 失败定位（S02/S03）与环境不可用分离（S04/S05/S06）的脱敏摘录（合成夹具/临时配置，非默认套件） |
| `05-final-check.txt` | 收尾校验（check.py 同步/无参/基线、git 状态与索引、冻结契约与受保护文件散列、M1 复跑与确定性、脱敏、无 `__pycache__`、任务状态与证据散列） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 关键结果（2026-12-16 实测）

- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：**退出 0**，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0) exit=0`。
  - `arch-checker`：`tools/arch/check_deps.py` 退出 0，`ARCH CHECK PASS`，`violations: 0`（扫描 96 文件：Python 32、JS/TS 1；171 imports；38 条解析边；无环；新增 `tests/m1` 使 tests 层由 16→22 文件；旧代码例外仍列 4 项）。
  - `contracts`：97 PASS / 0 FAIL；`shell`：46 PASS / 0 FAIL；`store`：27 PASS / 0 FAIL；`links`：25 PASS / 0 FAIL；`arch`：20 PASS / 0 FAIL（含必需编辑器互引反例 rc=1→清理后 rc=0）。
  - 终端摘要打印 `ENVIRONMENT ISSUES ... none`、`TEST FAILURES: none`，二者分开列出。
- `python3 tests/m1/self_test.py --workdir <fresh>/work --out-dir <fresh>/out`：**退出 0**，`SUMMARY QA-01-SELF pass=7 fail=0`；失败定位到 `tests/m1/fixtures/failing_step.py:7 [assertion SYNTH_ASSERT]`；环境不可用示例退出码 2 且 `TEST FAILURES: none`。
- **未改既有模块/测试**：407 个受保护既有文件散列 0 变化；冻结 `contracts/` 56 文件 0 差异；未改 `contracts/`、`core/`、`shell/`、`hosts/`、既有各套 `tests/` 断言与行为、`tools/arch/`、正式应用源码、旧证据、旧 `.github` 工作流、分支/索引。
- **边界**：仅标准库、无网络、无 GUI、无新依赖（新增少量 JSON/Python 文件，远小于 100MB）；不提交/推送/发布。旧版 `mac/ win/ qa/ experiments/` 不在 M1 步骤内（沿用 ARCH-01 例外清单）。

## 未验 / 边界

- M1 入口是本地验证编排，不是真实 GUI/Office/引擎端到端验证；不改各套测试断言/逻辑，断言行解析依赖现有 `FAIL <id> | detail` 与 `SUMMARY <TASK> pass=(\d+) fail=(\d+)` 输出格式；配置中的期望断言数（97/46/27/25/20）需在套件断言数变化时同步更新，否则 runner 会以 `summary_mismatch` 报失败。
- 未新增/修改 `.github` CI 工作流（边界禁止改旧工作流；纯本地与任意 CI 可直接调用 `run_m1.py`）；未验证 CD/网络环境、真实 GUI 或无 Python 环境；`m1-suite.json` 未配置超过 120–240s 的超时压力场景。
- 自测夹具 `tests/m1/fixtures/` 仅用于 runner 失败/计数不符定位验证，不在默认 M1 套件中，也不会被 `m1-suite.json` 引用。
