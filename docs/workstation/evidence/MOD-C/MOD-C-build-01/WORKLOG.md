# MOD-C-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-C Prism 统计与图形（M2，前置 QA-01 DONE；接手时 `current=MOD-C`，MOD-A 复核通过）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-C-build-01）
- 范围：新增 `workers/`（`workers/stats/` 统计计算包）、`editors/prism/`（Prism 表/分析/图会话）、`tests/prism/`（薄入口+说明）、`tools/prism/run_prism_tests.py` 与本证据目录 `docs/workstation/evidence/MOD-C/MOD-C-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/`、`shell/`、`hosts/`、`editors/grid/`、`adapters/`、`tools/arch/`、既有各套 tests（`tests/contracts|shell|store|links|arch|m1|grid`）、正式应用源码、旧证据（含 REF-01 基准）、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/安装依赖，未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. 复核通过后先将 MOD-A 置 DONE（reviewer 照抄「肥鱼独立复跑 tests/grid/run_tests.py：新 workdir/out-dir exit 0，56 PASS / 0 FAIL；M1 回归 6/6、215 断言；tools/arch/check_deps.py 0 违规；冻结契约与既有模块核对通过」，保留 13 项证据），`current` 改 MOD-C。
2. 记录 `00-pre-state.json`：分支/HEAD、check.py、MOD-A DONE / MOD-C TODO、冻结 `contracts/` 56 文件 0 差异、577 个受保护既有文件散列（含 MOD-A 产物与旧证据）、REF-01 四个统计基准文件散列、`editors/prism`/`workers/`/`tests/prism` 起始不存在；再设 MOD-C ACTIVE（owner 我，工单 MOD-C-build-01）。
3. 读 MOD-C 卡（scope「editors/prism、计算包」；accept「C01–C03、Q01 通过，图与数据同版本」；resume「建立独立输入快照，验证两组统计值」）、PLAN 第 04/06/07/08/09/11/12/17/26/27/28/29/30 节、PACT-01 1.0.0（Schema `RunResult`/`ErrorResponse`/`Event`、errors/ports）、LINK-01、STORE-01、MOD-A 端口模式与 ARCH-01 规则（workers 仅 contracts+$self；editors 仅 contracts+$self；全局标准库白名单无 scipy/numpy）。
4. 先查 REF-01 现有证据：`REF-01-build-01/04-stats-baseline.txt`、`programs/ref01_stats_baseline.py`、`manifests/expected-values-v1.tsv`、`REF-01-review-01/05-stats-independent.txt`（独立解析闭式/scipy/自写积分）。确认等方差 r1/r2（t、df、P、CI）、Welch r1/r2（t、df、P）、排除 B4 判别值（t=-4.2、df=3、P=0.024632078176939243）、非数值/干扰/过期判别值均有既有独立基准；Welch CI 在 expected-values 中为空，故 Welch CI 无独立基准，设计上仅做有限性与区间包含差值结构核对并在证据/README/WORKLOG 登记未验（不把自算值当基准）。
5. 数值算法设计（纯标准库）：`math.lgamma` + 正则化不完全贝塔（Lentz 连分式，500 次迭代/3e-16 容差）计算双侧 P；对同一 P 函数二分求 `tCritical`（200 次迭代，≤1e-13）；等方差合并方差 df=n1+n2-2；Welch 用 Satterthwaite 公式；CI 为 diff±tCritical*SE；不引入第三方库、不降低 PLAN 第 26 节容差。输入快照用 `prism.analysis-input.v1`（每列每行显式 state/value；excluded 保留原值 + flag；empty 无值），worker 独立校验并计算 canonical JSON SHA-256 摘要。

## 2. 实现内容

- **`workers/stats/`**：
  - `envelope.py`：PACT 兼容 `ok`/`error_response`、canonical JSON/SHA-256。
  - `ttest.py`：`betacf`、`betainc`、`p_two_sided`、`t_critical`、`_mean_and_variance`、`extract_snapshot`、`validate_parameters`、`compute`；结果含 method/methodLabel、parameters（equal_variance/alternative/alpha/confidenceLevel）、engine（`labarchive.workers.stats.ttest` 1.0.0）、precision（数值格式/不舍入/容差规则/算法说明）、inputDigest、groups（id/name/n/rows/mean/variance）、sampleSizes、values（mean1/mean2/variance1/variance2/difference/t/df/pValue/ciLow/ciHigh/tCritical）、extra（pooledVariance/standardError）、exclusions、emptyCells；输入校验明确诊断（group count、insufficient_samples、zero_variance、non_numeric_value、non_finite_value、unsupported_alternative、invalid_alpha、invalid_request 等）；任何 NaN/Inf 不作为成功返回。
  - `engine.py`：`StatsEngine.analyze(request)` 校验版本主版本/方法/参数并调用 `compute`；成功返回 PACT `RunResult` 兼容信封（`ok/contractVersion/sessionId/runId/status=succeeded/inputVersions/currentVersions/paramsDigest/engine/outputs/diagnostics/applied/historyOnly` + 上述扩展字段 + `event` RunCompleted）；失败返回 PACT `ErrorResponse`。
  - `README.md`：算法、基准来源与边界。
- **`editors/prism/`**：
  - `envelope.py`：PACT 兼容信封与 canonical JSON/SHA-256。
  - `table.py`：`ColumnTable`（`prism.column-table.v1`）：列/行/单元格值；三态 `value/excluded/empty`；`paste_columns`（TSV 两列、空字段为空值、规范数字解析、文本保留、行号 start_row 默认 2）；`set_cell_value/set_cell_text/clear_cell/exclude_cell/include_cell`；`cell_state/is_excluded`；`input_snapshot`（`prism.analysis-input.v1` 独立确定性快照，显式每列每行 state/value）；`input_digest`；`snapshot/from_snapshot` 重开保留排除标志/空值/行列。
  - `graph.py`：`GraphModel` 系列/点数据/样式（pointShape circle/square/triangle/diamond/cross、color、pointSize、lineWidth）；`sync_from_table` 数据同步保留既有样式；`set_style` 校验并递增 `styleRevision` 不改数据版本；`to_public` 输出纯 JSON 图（dataVersion/resultVersion/inputDigest/series/points/style/analysisSummary）；`render_svg` 确定性 SVG 点图小样；`styles_snapshot/restore_styles`。
  - `session.py`：`PrismSession`：表/图/参数/历史/冻结/事件；`paste_columns/set_cell/set_cell_value/set_cell_text/clear_cell/exclude_cell/include_cell` → 单步 undo/redo（每次数据变更递增 `documentVersion`，若分析已开始自动重算；数据无效时 `result=None`、`result_error` 明确，`result_public` 返回错误信封、图 `resultVersion=None` 防止过期成功值）；`run_analysis(equal_variance/alternative/alpha/parameters)` 校验参数、`analysis_started=True`、调用注入 `stats_engine.analyze` 并校验 `inputDigest` 一致、附加 `resultVersion/documentVersion`；`result_public()` 输出纯 JSON（fields 含 t/df/pValue/ciLow/ciHigh/mean1/mean2/difference 与 source/version/digest、method/methodLabel/parameters/engine/precision/groups/exclusions/emptyCells/diagnostics）；`document_field(field, precision)` 输出纯字典 value/display/source；`graph_public()`/`render_svg()`；`set_series_style/set_series_point_shape`；`freeze_result/get_frozen`（冻结 result+graph 副本）；`to_snapshot/from_snapshot`（`prism.session.v1`：table、analysis_columns、parameters、analysisStarted、graph 样式/标题、documentVersion、versionCounter、runCounter、result/resultError、frozen；重开可保留标志/样式/参数/结果/冻结）；STORE-01 端口 `open_from_store/resume_from_store/persist_draft/commit_to_store`（JSON 快照 `setText`、幂等回执缓存，不触碰原件）。
  - `README.md`：模块、同版/结果约定、边界。
- **`tests/prism/` + `tools/prism/`**：`tests/prism/run_tests.py` 仅标准库薄入口调用 `tools/prism/run_prism_tests.py`（保持 ARCH-01 既有 copied-workspace 夹具不复制 workers/editors 时 W01 无 UNRESOLVED_IMPORT、不修改 tests/arch；同 MOD-A 分层）；50 断言（B01–B08、Q01_01–06、W01–W08、C01_01–07、C02_01–07、C03_01–09、ST01–ST05），用冻结 `schema_validator` 校验 `RunResult`/`ErrorResponse`；输出 02–07 场景 JSON 到 out-dir。

## 3. 自测失败与修正

1. 冒烟 `PrismSession.set_cell` 初稿 lambda 在 `set_cell_value` 返回 `None`（空单元格）时 `... and cell_state(...)` 短路返回 None 状态；改为显式 mutate 函数先写再读取状态，未放宽断言。
2. `workers/stats/engine.py` 成功响应在 `requestId` 缺失时输出 `requestId: None`，不符合 PACT `RunResult` 可选字段类型；改为仅在非空时加入 `requestId`。
3. 边界静态扫描 B06 首跑失败：`workers/stats/ttest.py` 文档字符串含 `scipy/numpy`、`engine.py` 模块字符串含 `requests` 子串被 token 扫描命中（实现并未导入）；改写文档措辞（`stdlib only`、`validates analysis calls`）后通过；未放宽静态扫描规则。
4. `W05` 非有限值最初与文本同归 `non_numeric_value`；为明确区分“非数值”和“非有限值”诊断，`extract_snapshot` 分别校验类型与有限性，NaN/Inf 返回 `non_finite_value`（断言仍为明确 `validation_failed` 错误、无 NaN）。
5. `C01_07` 首跑失败：清除 C4 后 `emptyCells` 还包含此前 row5 的空 B5/C5，测试断言原先只写 C4；改为精确断言 C4 在 `emptyCells` 且被排除的 B4 不在其中，并保留 C4 清除/撤销恢复断言（语义未放宽）。
6. `C03_08` 首跑失败：测试 setup 对空单元格 C5 调 `exclude_cell("C",5)` 无报错检查（实际返回错误，C5 仍为 empty），导致“重开后 C5 excluded”断言失败；该步骤本意是验证重开保留样式/参数/结果/冻结，改为不引入无效排除（C01 已分别验证排除标志重开）；同时保留 reopen 后结果/样式/参数/冻结断言。另 `08-ref01-baseline-compare.txt` 生成时首版对 excluded 结果缺 `emptyCells` 字段展示，在工作区 extras 中补 `emptyCells` 后重生成证据（不改变行为）。
7. 证据脱敏：递归把仓库根/临时路径/主目录替换为 `<REPO>`/`<TMP>`/`<HOME>`，grep 校验干净。

## 4. 最终验证结果

（详见 `09-final-check.txt`）
- `python3 tests/prism/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`SUMMARY MOD-C pass=50 fail=0 contractVersion=1.0.0`。
- Q01：r1 等方差 t=-3.6742346141747673、df=4、P=0.02131164112875673；r2 等方差 t=-1.224744871391589、df=4、P=0.2878641347266906；r1 Welch df=4.0、t/P 同；r2 Welch df=2.56、t=-1.224744871391589、P=0.3213418550431948；均在 PLAN/REF-01 容差内（未舍入），Welch CI 无独立基准已登记未验。
- `python3 tests/m1/run_m1.py ...`：退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（QA M1 配置与既有套件未改）。
- `python3 tools/arch/check_deps.py`：退出 0，`RESULT: ARCH CHECK PASS`，0 违规；127 文件（python 57、js/ts 1）、266 imports、76 解析边、无环；层计数 workers=6、editors=15、adapters=6、contracts=51、core=11、hosts=5、shell=7、tests=26（absentRoots 无）；旧代码例外 4 项列举。
- 冻结 `contracts/` 56 文件 0 差异；577 个受保护既有文件散列 0 变化；REF-01 4 个统计基准文件散列不变；`check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current MOD-C`、`BASELINE MATCH 122`）。
- 未提交/推送；git index 空；无 `__pycache__`；证据 13 文件脱敏干净。

## 5. 未验与边界

- 无 GUI/真实 Prism 软件对照/界面键位/PZFX/PRISM/PZF 往返/排版导出；仅内部无头模型/命令/协议层，未交付 UI 录屏/截图。
- 统计仅独立双样本双侧 t 检验（等方差/Welch）与 t 分布 CDF/临界值；无配对/单侧/方差分析/回归/生存/多重比较（C04–C08 未做）。
- Welch CI 无 REF-01 独立基准，仅结构核对并登记未验；等方差 CI 与 Welch t/df/P 基准通过。
- STORE-01 仅快照 JSON 文本，不写二进制原件；无跨进程并发/异步；未跑 PLAN 第 27 节性能/大表测试。

## 6. 交接与回退

- `tasks.json`：MOD-C 置 **REVIEW**（owner 我，evidence 13 项，reviewer 空）；`current` 保持 MOD-C；未置 DONE。
- 复核：按 README 在新临时目录运行 `tests/prism/run_tests.py`（预期 50/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 02–08/09 证据与 REF-01 基准未变；通过后置 DONE，再排下一张（IO-01/MOD-F，STAB-01 留 backlog）。
- 回退：删除新增 `workers/`、`editors/prism/`、`tests/prism/`、`tools/prism/` 与 `docs/workstation/evidence/MOD-C/MOD-C-build-01/`；任务恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 MOD-C 条目并运行 `--sync`；既有应用/契约/核心/网格/旧证据未改。
