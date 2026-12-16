# MOD-I-build-01 证据入口（SPSS 风格统计工作区）

工单：MOD-I「SPSS 统计工作区」（M4，role 统计，depends DEMO-02；scope「editors/statistics、统计计算包」；accept「I01–I03、Q04 通过，缺失和值标签语义可复验」；resume「先定义变量字典和标签显示策略」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 MOD-I-build-01）。

路线：新增纯 Python 3.9 标准库无头 `editors/statistics/`（`StatisticsSession`：稳定变量/行/输出/字典 ID、变量字典与值标签显示策略、数据/变量视图共享原始行、条件筛选隐藏不删行、重编码到新变量与 provenance、输出树、撤销重做、快照重开；不导入其他层/不读写文件/GUI）+ 独立统计计算包 `workers/statistics/`（确定性频数与描述统计引擎、缺失规则/标签语义，经注入端口调用；仅标准库+同目录）+ `tests/statistics/run_tests.py` 薄入口与 README + `tools/statistics/run_statistics_tests.py`（24 断言）+ ADR-10 与证据 14 文件。设计与有限降级/未验见 [ADR-10-spss-statistics-workspace.md](ADR-10-spss-statistics-workspace.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/work-stats" --out-dir "$TMP/out-stats"
# 预期 exit 0；SUMMARY MOD-I pass=24 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"
# 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-events" --out-dir "$TMP/o-events"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖：`editors/statistics` 与 `workers/statistics` 纯标准库、无文件/GUI/网络；测试合成 Q04 夹具只在全新 `--workdir` 内生成；`image`/`demo02` 回归复用仓库既有隔离 `构建/imagej/` headless 资产并关闭 helper，不下载/安装/启动 SPSS 或任何 GUI。本卡不读取/写入用户真实 SPSS 数据/语法/输出/配置。

## 交付位置

- `editors/statistics/`：`envelope.py`、`profiles.py`（`spss-style` 内部参考配置、10 项能力差异、外部未验）、`session.py`（`StatisticsSession`）、`__init__.py`、`README.md`。
- `workers/statistics/`：`envelope.py`、`engine.py`（`StatisticsEngine`、`compute_frequency`、`compute_descriptive`、缺失规则/值标签校验与分类）、`__init__.py`、`README.md`。
- `tests/statistics/run_tests.py`（仅标准库薄入口）+ `tests/statistics/README.md`；`tools/statistics/run_statistics_tests.py`（24 断言：B01–B08、W01–W03、I01_01–03、I02_01–04、Q04_01–04、C01–C02）。
- 证据目录本文件所在 `docs/workstation/evidence/MOD-I/MOD-I-build-01/`（14 文件，见下表）；交接 `tasks.json`（MOD-I REVIEW/owner/evidence 14 项/reviewer 空/current=MOD-I）、`HANDOFF.md` 顶部 MOD-I 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **I01 变量字典** | `add_variable` 建立 `dict-0001`/`var-0001`：名称/数值类型/measure=scale/decimals=0/width=8/label/值标签 `1:低, 3:高, 99:用户缺失`/用户缺失 `[{"kind":"discrete","values":[99]}]`；14 类非法字典操作（重复名含大小写、坏标签类型/空标签/重复标签、未知缺失规则/坏范围/重复缺失值、行数不符、坏数值、坏 measure/decimals、改保护属性 name/dataType）全部 PACT ErrorResponse Schema 合法、失败后快照逐字段不变（无部分修改/不烧编号）。`labelDisplay` 切换：显示 `1/3/./99` ↔ `低/高/./用户缺失`，原始值 `[1,3,null,99]`/`rawValuesDigest`/变量视图均不变；数据视图↔变量视图共享底层行（rowCount 4）；元数据/标签/缺失规则更新撤销重做，快照重开（去 sessionId）一致，重开后继续撤销重做且原始摘要不变。 | `03-i01-variable-dictionary.json`、I01_01–03、W01、ADR-10 §2.1–2.2 |
| **I02 数据准备** | 条件筛选 `ge 3`（99 为用户缺失不参与比较）隐藏 `row-0001,row-0003,row-0004`、仅显示 `row-0002`，底层 4 行原始值/摘要不变；`is_system_missing`→`row-0003`、`is_user_missing`→`row-0004`、`is_valid`→`row-0001,row-0002`、`or`+`in`→`row-0001,row-0003` 均准确；6 类非法条件 ErrorResponse Schema 合法且快照不变；`clear_filter` 恢复 4 行。重编码到新变量 `var-0002`（映射 1→10、range 3–99→30、else=error）得 `[10,30,null,30]`，原变量/原始值不变，新变量 provenance 含 `sourceVariableId/sourceVariableName/mapping/elseRule/sourceDataDigest/parametersDigest/matchedRows=3/systemMissingRows=1/affectedRows=4`，`recode_history` 记录 `recode-0001`；隐藏行同样被重编码。11 类非法重编码（未知来源、重名、重叠、重复来源、目标类型、非法 else、未匹配、copy 类型、坏 mapping、坏区间、坏标签）全部 Schema 合法、快照不变、随后首个合法变量仍 `var-0002`；`else=system_missing` → `[10,null,null,null]`，`else=copy` → `[10,30,null,99]`。筛选+重编码快照重开一致；重开后按筛选统计（out-0001 validN=1 mean=10、inputRowIds `[row-0001]`），撤销/重做筛选与重编码、清除筛选恢复 4 行、撤销清除恢复筛选。 | `04-i02-data-preparation.json`、I02_01–04、ADR-10 §2.2 |
| **I03 + Q04 固定夹具与输出** | 列 `[1, 3, null, 99]`，99 为用户缺失 → 有效 2、缺失 2（用户 1 + 系统 1）、总 4、均值 2、和 4、最小 1、最大 3、中位 2、样本方差 2、标准差 √2；频数有效类别 1/3 各 1，用户缺失类别 99 计 1，系统缺失 1。解除 99 缺失规则后底层仍 `[1,3,null,99]`（摘要不变）→ 有效 3、缺失 1（系统 1）、均值 103/3=34.333333333333336、和 103、中位 3、最大 99；频数有效类别 1/3/99 各 1、无用户缺失类别、系统缺失 1。输出树 `output-root` 4 个 `OutputTable` 节点（out-0001 描述/out-0002 频数/out-0003 描述/out-0004 频数）均含 variableId=var-0001、dictionaryId、parameters（missingRules/labelDisplay/filterId/inputRowIds/underlyingRowCount）、validN/missingN/mean 等、engine=`workers.statistics` 1.0.0、runId、inputDigest；`locate_output` 可反查变量与参数（当前变量 userMissing 已为 []，output 参数保留当时 [99]）。标签显示开启后频数 `display` 为 `低/高/用户缺失` 而 raw `value` 仍 1/3/99；关闭恢复 `1/3/99`；原始摘要不变。缺失规则切换 undo/redo、输出保留、快照重开一致（重开后 outputs 3 条均值 `[2.0, 34.3333, 2.0]`），重开后新输出 out-0004 均值 34.3333、撤销恢复 99 缺失规则、再次快照重开一致。 | `05-i03-q04-output.json`、Q04_01–04、W01–W03、ADR-10 §2.1–2.2 |
| **计算包与边界静态** | workers.statistics 确定性（相同请求相同 runId/inputDigest/parameters）；范围缺失（90–100 → 有效 1 均值 50、方差/标准差 null）、全缺失（有效 0、均值等 null、和 0）、单有效值方差/标准差 null、字符串离散缺失与标签显示、10 类非法请求/版本/方法/类型/规则错误 PACT Schema 合法；`editors/statistics` 仅标准库白名单+同目录（无其他层/文件 IO/GUI/网络 token）、`workers/statistics` 仅标准库+同目录；薄入口仅标准库且 README 齐备；PACT ErrorResponse Schema 校验通过；Q04 合成夹具在 workdir 生成且 SHA-256 稳定（`febe590d0ff2ed60e5fdd5f350300120505827fb443a78d796c3ca379c4765f2`，628 bytes），无 numpy/pandas/scipy/tkinter/PyQt/PySide 加载。 | `02-statistics-tests.json/.txt`、`08-boundary-static.json`、B01–B08、W01–W03、`09-final-check.txt` |
| **能力差异/外部未验/ADR-10** | 10 项能力：`supported=3`（I01/I02/I03）、`limited_degradation=1`（基础频数/描述统计与离散/范围缺失子集）、`unsupported=5`（I04 交叉表、I05 回归、I06 语法重放、I07 复杂设计、I08 SAV/ZSAV/输出格式交换）、`unverified_external=1`（真实 IBM SPSS 桌面/原生 SAV/ZSAV/SPV/输出查看器）；`spss-style` 内部参考配置、深拷贝隔离；外部未验报告 `verified=false`，明确不启动/不下载/不安装 SPSS、不读写用户数据/语法/输出/配置、原生文件未实现。冻结 contracts 56 文件 0 差异；prestate 1312 受保护旧文件 0 变化、参考夹具 7 文件 0 变化；ARCH 0 违规；无残留进程/GUI；无提交/推送。 | `06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`ADR-10-spss-statistics-workspace.md`、C01–C02、`09-final-check.txt` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（MOD-I TODO、current=MOD-I、DONE 25/34）、冻结 contracts 56 核对 0 差异、1312 个受保护既有文件散列、参考夹具 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `editors/statistics`、`workers/statistics`、`tests/statistics`、`tools/statistics` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/SPSS 启动说明 |
| `02-statistics-tests.json` / `02-statistics-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**24 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-i01-variable-dictionary.json` | 变量字典元数据/值标签/缺失规则、display-only 切换、非法字典错误、快照重开 |
| `04-i02-data-preparation.json` | 条件筛选隐藏/恢复、重编码新变量与 provenance/历史、11 类非法重编码、快照重开继续 |
| `05-i03-q04-output.json` | Q04 `[1,3,null,99]` 99 缺失与解除后统计、频数、输出树/输出对象/反查/标签显示、快照重开 |
| `06-capabilities.json` | `spss-style` 配置与 10 项能力差异计数、有限降级说明 |
| `07-external-unverified.json` | 真实 IBM SPSS 桌面/原生 `.sav/.zsav/.spv`/输出查看器未验报告 |
| `08-boundary-static.json` | B01–B08 边界静态结果 + prestate/保护文件/参考夹具/契约/ARCH 计数/回归摘要 |
| `09-final-check.txt` | 最终校验：tests/statistics A/B 24/0、M1 6/6 215、既有回归 document/grid/slides/image/wps/references/plots/events/demo01/demo02、ARCH 0 违规、check.py 三模式 0、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-10-spss-statistics-workspace.md` | ADR-10「SPSS 风格统计工作区与确定性统计计算包」 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/statistics` **24/0 exit 0**（A/B 新临时目录去 `ranAt` 一致，03–07 场景 JSON 一致）；Q04：99 缺失 → 有效 2/缺失 2/均值 2；解除后原始 99 保留 → 有效 3/缺失 1/均值 103/3≈34.3333；频数/标签显示/输出反查通过。I01 字典/标签显示/非法错误无部分修改通过；I02 筛选隐藏恢复/重编码 provenance/非法错误/snapshot 重开通过；W 计算包确定性/缺失语义/错误 Schema 通过。
- **未验**：真实 IBM SPSS Statistics 桌面软件、原生 `.sav/.zsav/.spv` 读写/输出查看器、I04 交叉表检验、I05 回归、I06 语法生成/重放、I07 权重/分组/重复测量、I08 SAV/ZSAV/输出格式交换、加权/分位数/置信区间/标准误/偏度峰度、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动 SPSS 或任何 GUI，未读取/写入用户真实数据/语法/输出/配置；无 numpy/pandas/scipy/第三方依赖。
- 交接：`tasks.json` MOD-I = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-I-build-01，evidence 14 项，reviewer 空），不置 DONE；current 保持 MOD-I，既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-10、README/WORKLOG，确认无残留进程/外部依赖/GUI/SPSS 且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `editors/statistics/`、`workers/statistics/`、`tests/statistics/`、`tools/statistics/`、`docs/workstation/evidence/MOD-I/`；恢复 `tasks.json` MOD-I 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先定义变量字典和标签显示策略」），删除 HANDOFF 顶部 MOD-I 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
