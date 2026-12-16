# QA-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：QA-01 接入持续验证（前置 LINK-01/SHELL-01/ARCH-01 均 DONE；接手时 `current` 从 ARCH-01 切到 QA-01）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `tests/m1/`（`run_m1.py`、`m1-suite.json`、`self_test.py`、`fixtures/failing_step.py`、`fixtures/summary_mismatch_step.py`、`README.md`）与本证据目录 `docs/workstation/evidence/QA-01/QA-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有各套 `tests/` 断言与行为、`tools/arch/`、正式应用源码、旧证据、旧 `.github` 工作流、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/安装依赖，未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. 肥鱼复核 ARCH-01 通过：先把 ARCH-01 置 DONE（reviewer 照抄「肥鱼独立复跑 tools/arch/check_deps.py 退出 0、0 违规；tests/arch/run_tests.py 新 workdir/out-dir exit 0，20 PASS / 0 FAIL；旧代码例外与冻结契约核对通过」），保留 10 项证据；`current` 改 QA-01；`check.py --sync` 通过。
2. 读 QA-01 任务卡（scope「tests/ 与自动化配置」；accept「模拟重放、契约和依赖检查能在干净目录执行，失败可定位」；resume「接入 M1 回放，分开报告环境不可用」）、PLAN 第 11/12/14/27/29/30 节、PLAN 第 12 节自动检查顺序（依赖规则、契约旧/新消费者、回放）及既有 `tests/contracts`、`tests/shell`、`tests/store`、`tests/links`、`tests/arch`、`tools/arch` 的入口/参数/输出格式。
3. 先记录 `00-pre-state.json`：分支 `main`（HEAD `c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`）、`check.py --sync` 输出 `OK 33 tasks, 104 cases, current QA-01`、冻结 `contracts/` 56 文件 0 差异、407 个受保护既有文件散列、`tests/m1` 不存在；再设 QA-01 ACTIVE（owner 我，工单 QA-01-build-01），`check.py --sync` 通过。
4. 设计：在 `tests/m1/` 新增统一入口与外部配置；配置声明 6 个 M1 步骤（依赖检查 + 契约/旧消费者/模拟回放 + shell + store + links + arch 边界负测）；runner 只编排既有入口、解析其标准输出与退出码，不改任何被测模块或断言；预检与步骤前置失败单独归为 `ENV_UNAVAILABLE`/`environmentIssues`，与 `FAIL`/`testFailures` 分开，退出码 1/2 区分。因边界不允许改旧 `.github` 工作流且本地未联网，不新增 CI 工作流，以 `m1-suite.json` 外置步骤/期望作为自动化配置，任意 CI 可调用 `run_m1.py`。

## 2. 实现内容

- `tests/m1/m1-suite.json`：suiteVersion 1、task QA-01、python `python3`、`minFreeMb` 50、预检必需路径 10 项；步骤：
  - `arch-checker` → `tools/arch/check_deps.py`（expected exit 0、stdoutContains `ARCH CHECK PASS`、`violations: 0`、timeout 60s）
  - `contracts` → `tests/contracts/run_tests.py --out-dir {out}/contracts`（expectedPass 97、expectedFail 0）
  - `shell` → `tests/shell/run_tests.py --workdir {work}/shell --out-dir {out}/shell`（expectedPass 46、expectedFail 0）
  - `store` → `tests/store/run_tests.py --workdir {work}/store --out-dir {out}/store`（expectedPass 27、expectedFail 0）
  - `links` → `tests/links/run_tests.py --out-dir {out}/links`（expectedPass 25、expectedFail 0）
  - `arch` → `tests/arch/run_tests.py --workdir {work}/arch --out-dir {out}/arch`（expectedPass 20、expectedFail 0）
- `tests/m1/run_m1.py`：
  - 预检：root 存在、配置合法（JSON、steps 列表、每步 id/script）、workdir 与 out-dir 不存在或为空（非空直接拒绝 2 且不写入）、python 可执行、磁盘空余、`preflightRequiredPaths` 存在。任一失败 → 写 `environmentIssues`/`ENV_UNAVAILABLE`/退出码 2（不进入 testFailures）。
  - 执行：子进程设置 `PYTHONDONTWRITEBYTECODE=1`，cwd=root，按步超时（捕获 `TimeoutExpired` 并保留已收 stdout/stderr），`{work}`/`{out}`/`{repo}` 占位符展开；每步写 `out-dir/_logs/<step>.log`（展示命令、cwd、exit、duration、stdout/stderr）；子进程输出不直接混入终端，统一由摘要渲染。
  - 判定：步骤脚本或前置路径缺失/无法启动 → `ENV_UNAVAILABLE`（`missing_step_script`/`missing_prerequisite`/`step_spawn_failed`）；否则检查超时、退出码等于 expected.exitCode、`stdoutContains` 全部存在、`passPattern` 匹配、expectedPass/expectedFail 与解析数字一致；返回 FAIL 时捕获失败原因、`FAIL <id> | detail` 断言列表、traceback 最后一帧 `file:line`（相对仓库路径）或断言/步骤原因作为 failureLocation；`m1-report.json` 记录每步 status/exitCode/expectedExitCode/passCount/failCount/durationMs/failedAssertions/failureReasons/failureLocation/logPath/summaryLine/stdoutTail/stderrTail，以及顶层 `environmentIssues`、`testFailures`、`counts`、`assertions`、`overallStatus`、`exitCode`。汇总文本明确显示 `[PASS]/[FAIL]/[ENV_UNAVAILABLE]`、失败定位、`ENVIRONMENT ISSUES (reported separately from test failures)`、`TEST FAILURES`、`RESULT: M1 ...`。
  - 退出码：任一步骤 FAIL → 1；否则任一 ENV_UNAVAILABLE/预检失败 → 2；全 PASS → 0。
- `tests/m1/self_test.py` 与 `fixtures/`：
  - `fixtures/failing_step.py` 打印 `PASS FIXTURE_START`、`FAIL SYNTH_ASSERT | expected 2 got 3` 并在第 7 行 `raise AssertionError`；`fixtures/summary_mismatch_step.py` 打印 `SUMMARY QA-FIX pass=1 fail=0` 且退出 0。
  - 自测 S01：完整干净目录调 `run_m1.py`，核对 6 步顺序/状态/计数、断言总数 215、日志文件存在、终端摘要、退出 0。
  - S02：临时配置调用失败夹具（期望退出 0、含 `PASS FIXTURE_START`、期望 SUMMARY、expectedPass 2），核对退出 1、`testFailures`=1、`environmentIssues`=[]、原因含 `exit_code_mismatch`/`summary_missing`/`failed_assertions`、断言 `SYNTH_ASSERT`/`expected 2 got 3`、定位 `tests/m1/fixtures/failing_step.py:7`、终端含 `[FAIL] synthetic-fail` 与 `failedAssertion: SYNTH_ASSERT`。
  - S03：临时配置调用汇总不符夹具（expectedPass 5，实际 pass=1 fail=0 且退出 0），核对仍判 FAIL、原因 `summary_mismatch(field=pass expected=5 got=1)`、退出 1。
  - S04：临时配置引用不存在的脚本，核对退出 2、`ENV_UNAVAILABLE`、`missing_step_script`、`testFailures=[]`、摘要 `TEST FAILURES: none` 且 `ENVIRONMENT ISSUES` 计数 1。
  - S05/S06：非空 workdir / 非空 out-dir 预检失败（`workdir_not_empty`/`out_dir_not_empty`，退出 2，`TEST FAILURES: none`），核对原有 `existing.txt`/`keep.txt` 内容未变且 out-dir 无新增文件。
  - S07：默认配置形状（6 步顺序、无 fixtures 被引用、task/suiteVersion）。
  - 输出 `03-self-tests.json`（results/details/ranAt）。

## 3. 自测失败与修正

1. 首次运行 `tools/arch/check_deps.py` 报 `EXTERNAL_NOT_WHITELISTED tests/m1/run_m1.py:18 external module 'shlex'`（ARCH-01 规则 tests 层不允许未列白名单标准库 `shlex`）：删除 `shlex` 导入，日志命令头改为直接空格连接展示命令（仅日志展示，不参与执行）；随后检查器 `ARCH CHECK PASS`、0 违规（新增 tests/m1 文件使 tests 层 22 文件、总 96 文件/171 imports）。
2. `self_test.py` S02 首次失败：断言预期 `"failed_step.py:7"` 拼写错误（实际文件名 `failing_step.py`），且夹具原为 8 行 raise；修正夹具为第 7 行 raise、断言改为 `failing_step.py:7` 后通过。未放宽断言含义。
3. 首次摘要渲染预检环境问题时 `[ENV] None workdir_not_empty`（stepId 为 None）；修正 `render_summary` 用 `issue.get("stepId") or "-"`，S05/S06 输出为 `[ENV] - workdir_not_empty`。
4. `02-m1-report.json` 与 `03-self-tests.*` 脱敏脚本首次只替换 M1 临时根导致自测里 S05/S06 输出仍带系统临时路径；改为递归处理解析后 JSON 与文本，额外替换临时目录、系统临时目录前缀与用户主目录前缀为 `<TMP>`/`<HOME>`，校验 grep 干净。所有这些修正均在收尾记录，未修改既有被测模块或其它套件。

## 4. 最终验证结果

- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0) exit=0`；步骤 `arch-checker`（exit 0，`ARCH CHECK PASS`，0 违规）、`contracts` 97/0、`shell` 46/0、`store` 27/0、`links` 25/0、`arch` 20/0；`TEST FAILURES: none`、`ENVIRONMENT ISSUES ... none` 分列。
- `python3 tests/m1/self_test.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY QA-01-SELF pass=7 fail=0`（S01–S07 全 PASS）。
- `check.py --sync`、无参 `check.py`、`--baseline` 退出 0（`OK 33 tasks, 104 cases, current QA-01`、`BASELINE MATCH 122`）；冻结 `contracts/` 56 文件 0 差异；407 个受保护既有文件散列 0 变化；新增仅 `tests/m1/` 与 QA-01 证据目录（见 05-final-check.txt）。

## 5. 未验与边界

- 仅本地静态/模拟 M1 套件统一编排，不运行真实 GUI/Office/引擎；不改各套断言，摘要与断言行解析依赖既有格式；套件断言数变化需同步更新 `m1-suite.json`，否则 runner 以 `summary_mismatch` 报错（属于有意保护）。未新增/验证 CI 服务或 `.github` 工作流（边界禁止改旧工作流）；跨平台 shell/Windows 未验。

## 6. 交接与回退

- `tasks.json`：QA-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 QA-01-build-01，2026-12-16）」），登记本目录 10 个证据文件；`current` 保持 QA-01；不置 DONE。
- 下一步：独立复核按 `tests/m1/README.md` 在新临时目录运行 `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期退出 0、`RESULT: M1 PASS`、6/6 步、215 断言）与 `python3 tests/m1/self_test.py --workdir <fresh>/work --out-dir <fresh>/out`（预期退出 0、7/0），抽查 `02-m1-run.txt`/`02-m1-report.json`/`03-self-tests.json`/`04-failure-env-demo.txt`（失败定位到文件:行/断言 ID，环境不可用与测试失败分开）。通过后置 DONE，然后按依赖图找下一张前置已满足的可执行卡。
- 回退：删除新增 `tests/m1/` 与 `docs/workstation/evidence/QA-01/QA-01-build-01/`，把 `tasks.json` 中 QA-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用/旧证据/夹具/契约/被测模块/其它测试未改。
