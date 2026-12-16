# MOD-C-build-01 证据入口

工单：MOD-C Prism 统计与图形（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：
- `workers/stats/`：纯标准库统计计算包（独立双样本双侧 t 检验，等方差 / Welch，正则化不完全贝塔 + 临界值二分）
- `editors/prism/`：无头 Prism 编辑器模型（Column 表/三态单元格、分析参数、结果元数据与字段输出、图模型/点形样式、版本同步、冻结、撤销重做、快照重开、STORE-01 端口）
- `tests/prism/`：薄测试入口与说明；套件实现 `tools/prism/run_prism_tests.py`
- 本证据目录 `docs/workstation/evidence/MOD-C/MOD-C-build-01/`（13 个文件）

复验命令（仓库根，全新临时目录；仅 Python 3.9 标准库，无网络、无 GUI、无第三方依赖）：
- `python3 tests/prism/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（回归 QA-01 M1 入口）
- `python3 tools/arch/check_deps.py`

## 验收映射

| 验收项 | 交付/行为 | 验证证据 |
|---|---|---|
| **Q01 数值与基准** | `workers/stats/ttest.py` 纯标准库实现均值/样本方差、等方差合并方差、Welch/Satterthwaite 自由度、双侧 P（不完全贝塔连分式）、`tCritical` 二分、95% 差值区间；等方差 r1 `t=-3.6742346141747673, df=4, P=0.02131164112875673, CI=[-5.26695793552752, -0.7330420644724804]`；r2 `t=-1.224744871391589, df=4, P=0.2878641347266906, CI=[-6.533915871055039, 2.533915871055039]`；Welch r1 `df=4.0, t=-3.6742346141747673, P=0.02131164112875673`，r2 `df=2.56, t=-1.224744871391589, P=0.3213418550431948`；均与 PLAN 第 04/26 节参考值和 REF-01 证据（`expected-values-v1.tsv` / `05-stats-independent.txt`，独立 scipy/积分/解析基准）在 `abs<=1e-10+1e-8*abs(ref)` 内（未舍入）；Welch CI 无 REF-01 独立基准，登记未验仅结构核对。结果通过 PACT `RunResult` Schema 校验。 | 02/03/08 的 Q01_01–06；`08-ref01-baseline-compare.txt` |
| **C01 建表/录入/排除/重开** | `ColumnTable`/`PrismSession.paste_columns` 粘贴两列（B/C 行 2–5，含空行）；`exclude_cell('B',4)` 保留值 3 且状态 `excluded`，空单元格 B5 状态 `empty` 可区分且不可排除；分析丢弃排除/空值并报告 `exclusions=[B4]` 与 `emptyCells=[B5,C5]`，排除后 n=2/3、df=3、t=-4.2、P=0.024632078176939243（与 REF-01 排除基准一致）；快照重开保留排除标志/空值/结果；`include_cell` 恢复全样本 P=0.02131164112875673；`clear_cell` 变空值可撤销恢复。 | 02/04 的 C01_01–07；`04-c01-column-exclusion.json` |
| **C02 参数/元数据/版本** | S1 等方差/Welch 切换；结果含方法 `ttest_independent_two_sample`/`methodLabel`、输入摘要 `inputDigest`、排除/空值列表、参数（`equal_variance`/`alternative`/`alpha`/`confidenceLevel`）、引擎名/版本、精度与容差规则、样本量/均值/方差、t/df/P/CI/tCritical；切换参数不改变输入摘要但改变 `paramsDigest` 与方法；改 B4 3→6 自动重算 r2；撤销恢复 r1 数据与结果且 `resultVersion==documentVersion==graph.resultVersion`；无效数据（排除至 n=1）清空旧结果并报 `validation_failed/insufficient_samples`，图无结果版本。 | 02/05 的 C02_01–07；`05-c02-ttest-parameters.json` |
| **C03 图模型/样式/同版/冻结/结构化输出** | `GraphModel` 两系列点数据 + 点形（circle/square/triangle/diamond/cross）/颜色/点大小/线宽；改样式不改数据版本且 SVG 输出反映方形/颜色；改数据后结果与图同 `resultVersion=documentVersion`、样式保留；冻结结果/图副本不随编辑变化；撤销恢复 r1 数据与结果、`resultVersion` 与图一致、样式仍保留；重做恢复 r2 并保留样式；`result_public()`/`document_field()`/`graph_public()` 为纯 JSON 字典（字段含 value/source/version），消费者无需理解统计私有类型；快照重开保留样式/参数/结果/冻结项；空撤销重做错误信封合规。 | 02/06 的 C03_01–09；`06-c03-graph-version-style.json` |
| **数值边界自测** | 排除 B4 vs 空值 B4：元数据与 `inputDigest` 可区分、统计值一致；全相等组（等方差/Welch）→ `validation_failed/zero_variance`、无 NaN；单样本/单组/全空 → `insufficient_samples`/`invalid_group_count`；文本 `"6"` → `non_numeric_value` 不转 0；NaN/Inf → `non_finite_value`；单侧 → `unsupported_operation`；v2 → `unsupported_version`；非法 alpha → `validation_failed`；一组常数另一组变化仍可计算；结果元数据/精度/输出完整。 | 02/03 的 W01–W08；`03-q01-worker-ttest.json` |
| **STORE-01 集成** | `PrismSession.open_from_store/resume_from_store/persist_draft/commit_to_store` 以 `prism.session.v1` JSON 文本落沙盒：`open_from_store` 恢复排除标志/菱形样式/排除后结果（t=-4.2）；恢复 B4 后 `persist_draft` 写 `draft.edit`，原件散列与目录不变；新 store `resume_from_store` 恢复草稿并重算；`commit_to_store` r2 幂等回放；`attempt_original_write` 返回 `read_only/original_write_disabled`；新 store 重开保留结果/值/样式。 | ST01–ST05；`07-store-hooks.json` |
| **边界与回归** | `editors/prism` 仅标准库白名单+同目录，不导入 workers/core/shell/hosts/adapters；`workers/stats` 仅标准库白名单+同目录，不导入 editors/core/shell/hosts/adapters 或第三方库；均无文件系统/GUI/网络/统计库导入；冻结 `contracts/` 56 文件 0 差异；MOD-C 前 577 个受保护既有文件（含 MOD-A、旧证据、REF-01 基准）散列 0 变化；ARCH check 0 违规（127 文件/57 py/1 TS、266 imports、76 解析边、无环；layers workers=6、editors=15、tests=26 等）；M1 回归 6/6、215 断言全绿；check.py `--sync`/无参/`--baseline` 均 0。 | B01–B08；`09-final-check.txt` |

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时 git 状态/HEAD/分支、check.py、MOD-A DONE / MOD-C TODO、冻结 contracts 56 文件核对、577 个受保护既有文件散列（含 MOD-A 产物与旧证据）、REF-01 四个统计基准文件散列、`editors/prism`/`workers/`/`tests/prism` 起始不存在、工具环境 |
| `01-env-and-files.txt` | 平台/Python、`workers/`、`editors/prism/`、`tests/prism/`、`tools/prism/` 交付文件 SHA-256/字节 |
| `02-prism-tests.txt` / `02-prism-tests.json` | 全新 workdir/out-dir 运行 `tests/prism/run_tests.py` 完整输出与脱敏结构化结果（**50 PASS / 0 FAIL**） |
| `03-q01-worker-ttest.json` | Q01 等方差/Welch r1/r2 数值、REF-01 基准、排除/空值结果与元数据 |
| `04-c01-column-exclusion.json` | C01 表格/排除/空值/重开结果 |
| `05-c02-ttest-parameters.json` | C02 r1/r2 等方差/Welch 结果与元数据/版本/撤销 |
| `06-c03-graph-version-style.json` | C03 样式/同版/冻结/结构化输出/重开 |
| `07-store-hooks.json` | STORE-01 提交/回放/原件写入关闭 |
| `08-ref01-baseline-compare.txt` | Q01/排除/空值逐项实际值、REF-01 基准值、差值、容差、PASS；Welch CI 无独立基准的未验说明 |
| `09-final-check.txt` | 收尾校验：复跑与确定性、M1 回归、ARCH 检查、check.py 三模式、git 状态/索引、冻结契约/受保护散列、REF 基准散列、01 哈希一致、证据散列、脱敏与 __pycache__ 扫描 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（含自测失败与修正） |

## 关键结果（2026-12-16 实测）

- `python3 tests/prism/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY MOD-C pass=50 fail=0 contractVersion=1.0.0`。
- 关键数值：r1 等方差 t=-3.6742346141747673，df=4，P=0.02131164112875673；r2 等方差 t=-1.224744871391589，df=4，P=0.2878641347266906；r2 Welch df=2.56，t=-1.224744871391589，P=0.3213418550431948；排除 B4 t=-4.2，df=3，P=0.024632078176939243；均与 PLAN/REF-01 在容差内（未舍入）。
- `python3 tests/m1/run_m1.py ...` 退出 0：`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（未修改 tests/m1 与既有 tests）。
- `python3 tools/arch/check_deps.py` 退出 0：`RESULT: ARCH CHECK PASS`，0 违规；workers/stats 与 editors/prism 通过白名单；旧代码例外 4 项仍列举。
- `check.py --sync`、无参、`--baseline` 退出 0（`OK 33 tasks, 104 cases, current MOD-C`、`BASELINE MATCH 122`）；冻结 contracts 56 与 577 受保护文件 0 变化；证据脱敏、无 `__pycache__`。

## 未验与边界

- 无 GUI/Prism 参考软件对照：未启动 Prism；界面/菜单/键位/PZFX/PRISM/PZF 往返、布局导出 SVG/PNG 成品与录屏均未验（C04–C08 范围）。
- 统计仅独立双样本双侧 t 检验（等方差/Welch）及学生 t 分布相关数值；无配对/单侧/方差分析/回归/生存/多重比较等。
- Welch 置信区间无 REF-01 独立基准（expected-values 为空），仅做有限性与区间包含差值结构核对，登记未验；等方差 CI 与 Welch t/df/P 有 REF-01 独立基准并通过。
- STORE-01 仅存 JSON 快照文本，不写二进制原件；无跨进程并发/异步任务；未跑 PLAN 第 27 节性能门槛（10 万行/采样等）。

## 交接与下一步

- `tasks.json`：MOD-C 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，evidence 13 项，reviewer 空）；`current` 保持 MOD-C；未置 DONE。
- 复核建议：在全新临时目录运行 `python3 tests/prism/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 50 PASS / 0 FAIL，exit 0）、`python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言、exit 0）、`python3 tools/arch/check_deps.py`（0 违规）与 `check.py`/`--baseline`；抽查 02–08 与 09-final-check、REF-01 基准文件未变；通过后置 DONE，再排下一张（IO-01/MOD-F 可排期，STAB-01 留 backlog）。
- 回退：删除新增 `workers/`、`editors/prism/`、`tests/prism/`、`tools/prism/` 与 `docs/workstation/evidence/MOD-C/MOD-C-build-01/`；把 MOD-C 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 MOD-C 条目并运行 `python3 docs/workstation/check.py --sync`；既有契约/核心/网格/旧证据未改，回退后 M1 既有 6 步仍可运行。
