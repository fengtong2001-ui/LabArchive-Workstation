# ADR-20 Prism 方差分析与多重比较（EXT-C05）

- 决策编号：ADR-20
- 日期：2026-12-17
- 关联任务：EXT-C05「Prism 方差分析与多重比较（C05 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C05-macos-arm64 立卡）」；accept「C05 通过：对固定样本进行单、双因素与多重比较；自由度、比较族、校正方法和调整后 P 值可核对」；resume「在 editors/prism 增量实现单因素/双因素方差分析与多重比较（明确比较族、校正方法、调整后 P 值、效应量与错误信封），保持 tests/prism 50/0、tests/ext_c04 25/0、tests/ext_c06 23/0 与既有回归」）。
- 状态：已实现并交付复核（REVIEW，待独立复核）；不修改外围模块/契约/夹具/旧证据。
- 依据：GAP-01 子卡 `GAP-EXT-prism-C05-macos-arm64`；`docs/workstation/catalog.tsv` C05 行（「方差分析 / 对固定样本进行单、双因素与多重比较 / 核对自由度、比较族、校正方法和调整后 P 值」）；`docs/workstation/PLAN.md` C05 行；`editors/prism/{session,layouts,figure,table,envelope}.py` 与 README；`workers/stats/ttest.py` 只读分布参考（未修改）；`docs/workstation/evidence/EXT-C05/EXT-C05-build-01/00-pre-state.json`。

## 1. 背景与范围

MOD-C（`editors/prism`）当前有列/分组/XY 表、独立双样本 t 检验注入 worker、C04 分组布局/配对校验、C06 多图布局/SVG，但没有固定样本方差分析（ANOVA）或事后两两比较/多重比较校正。`workers/stats` 只有独立双样本 t 检验，本卡不修改该包（只读参考 t/不完全 beta 记号，按纯标准库在 `editors/prism/anova.py` 本地实现 F/t 分布），也不实现真实 Prism/SPSS 桌面对话框、Tukey/Dunnett/Games-Howell、非参数/加权/不平衡 Type III/重复测量、GUI/图表标注或项目导出。

本卡新增 `editors/prism/anova.py`；最小修改既有 `editors/prism/{session.py,__init__.py,README.md}`（这 3 个文件已被 16 个既有守卫 runner 的 `ext_c04_scope` 覆盖）；新增 `tests/ext_c05/`、`tools/ext_c05/`、15 项证据。未修改 `editors/prism/{layouts.py,figure.py,graph.py,table.py,envelope.py}`、`workers/stats/`、既有 `tests/prism`/`tests/ext_c04`/`tests/ext_c06`/`tests/ext_a06`/`tests/grid` 行为断言与计数、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据、其他 39 项任务；无第三方依赖/下载/安装/联网/GUI/Prism/SPSS/Office/外部桌面软件，未读写真实用户数据/项目/配置；未提交/推送。

### 守卫透明同步

- 16 个既有守卫 runner（demo01…wps）的 `ext_c04_scope` 已允许并验证 3 个既有 `editors/prism/{__init__.py,README.md,session.py}` 相对各自历史 prestate 已变更；本轮保持这 16 个 runner 及其余既有测试/守卫不变（`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/prism` 50/0 直接通过）。
- `tools/ext_a06/run_ext_a06_tests.py` 的 A06 历史 B03 捕获于 A06 之后，其 A06 prestate `protectedTreeHashes` 保护旧的 3 个 `editors/prism` 文件。C05 修改这 3 个文件会与 A06 prestate 的「其余受保护旧文件 0 差异」守卫冲突；按 FIX-DOCVER-01/EXT-C04/EXT-A06 先例，**仅**在该 runner 的 B03 守卫豁免段新增 `ext_c05_scope = {"editors/prism/__init__.py","editors/prism/README.md","editors/prism/session.py"}`，将其从 `protected_diffs` 排除并单独累计 `ext_c05_changed`，断言 `sorted(ext_c05_changed)==sorted(ext_c05_scope)`；其余 A06 prestate 受保护文件仍要求 0 差异，A06 断言 ID/数量 23、既有 A06 allowed/auth 守卫逻辑、所有行为断言均不变。`editors/prism/anova.py` 是本轮新文件，未进入 A06 prestate，无需豁免。
- 修改该 runner 之前已捕获 C05 `00-pre-state.json`：`authorizedRegressionGuardOriginalHashes={"tools/ext_a06/run_ext_a06_tests.py": "1a8db3d87e9ae8189834a1df3d46eab777dc8fecb7f1788a7256543b462d1a2c"}`，并把该 runner 从 C05 `protectedTreeHashes` 排除（避免自矛盾）；`protectedTreeFileCount=1529`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-C05`、3 个允许既有 prism 文件、1 个授权守卫 runner；包含其余 16 个既有守卫、`tools/ext_c04`/`tools/ext_c06` 守卫、`editors/prism` 其他既有文件、`workers/stats`、旧证据、契约、夹具、catalog）。`00-pre-state.json` 捕获后未修改；新文件 `editors/prism/anova.py`、`tests/ext_c05`、`tools/ext_c05` 不进 prestate；`existenceBefore` 均为 false。A06 旧 prestate/旧证据未被修改。同步后的 ext_a06 runner 新散列与 C05 3 文件新旧散列记录在 `09-boundary-guard.json`/`10-final-check.txt`/`01-env-and-files.txt`。

## 2. 决策

### 2.1 公共 API 与 PACT 信封

- 纯函数（`editors.prism.anova`，并从 `editors.prism` 导出）：
  - `one_way_anova(groups=None, source=None, group_metadata=None)` -> PACT `ok(analysisType="one_way_anova", method, result, inputDigest, resultDigest)` 或 `ErrorResponse`；
  - `two_way_anova(design=None)` -> 同上（`analysisType="two_way_anova"`）；
  - `compare_means(source=None, method="holm", alpha=0.05, pairs=None, correction_method=None)`（别名 `multiple_comparisons`） -> `analysisType="multiple_comparisons"` 信封；
  - `f_survival(x, df1, df2)`、`t_two_sided_p(t, df)` 纯分布函数（非法参数抛 `AnovaError`）；
  - `C05_PROFILE`/`c05_profile_info()`、`c05_capability_report()`、`c05_unverified_external_report()`。
- Session 只读方法（`PrismSession`）：`run_one_way_anova(groups=None)`（`groups=None` 读取当前 C04 Grouped 表）、`run_two_way_anova(design=None)`、`run_multiple_comparisons(groups=None, method="holm", alpha=0.05, pairs=None, correction_method=None)` 和别名 `compare_means(...)`。成功信封增加 `sessionId/documentVersion/tableId/tableKind`。全部成功/失败均不修改表格、图、既有 `result`/`frozen`、`documentVersion`、撤销/重做栈或快照（只读计算）。
- 错误信封统一 PACT 1.0.0 `ErrorResponse`：语义/类型/数值/设计错误 code=`validation_failed`，稳定 reason 见 §2.5；对 Column/XY 表调用 session 源 ANOVA 返回 code=`unsupported_operation`、reason=`unsupported_table_kind_for_anova`、`details.tableKind` 标明 `column`/`xy`。错误细节经 JSON 安全化（非有限数转字符串），不返回部分结果/NaN/Inf。

### 2.2 单因素固定样本 ANOVA（`prism.anova.oneway.v1`）

- 输入：显式 `groups=[{"name": str, "values": [number...], "groupId"?}, ...]`（k≥2；组名/ID 非空、去首尾空白、长度分别 ≤80/≤64，名称按 casefold 唯一，ID 唯一；默认稳定 ID `group-0001…`），或 session 当前 Grouped 表。显式值必须是非 bool 的有限 int/float；字符串、bool、NaN/Inf 拒绝；空组/`values` 缺失或非列表拒绝；单元素组允许，但总 N>k（否则 dfWithin=N-k≤0 拒绝）；允许组大小不等（pooled within）。
- Grouped 表提取规则（明确）：按表 groups 顺序、每组重复值子列顺序、`rows` 升序遍历 `cell_state`；`value` 状态且数值有限（非 bool）计入该组；`excluded` 单元格跳过并计入 `excludedCells`；`empty` 单元格计入 `emptyCells`；`value` 但非数值（如 text 子列的字符串/bool）计入 `nonNumericValues`；数值 NaN/Inf 计入 `nonFiniteValues`。每组 `sourceCounts` 记录 `rawCellCount/usableValues/excludedCells/emptyCells/nonNumericValues/nonFiniteValues`，`source.kind="grouped_table"` 记录 `tableId/tableName/tableKind/rowCount/groupCount/tableSnapshotDigest`。每个组 usable 值不能为空（否则 `empty_group_values`）；组数 <2 返回 `invalid_group_count`。
- 计算（全部 float64，未舍入）：
  - 组均值 `mean_g = Σx/n_g`；总均值 `grandMean = Σx/N`；
  - `ssBetween = Σ_g n_g (mean_g - grandMean)^2`；`ssWithin = Σ_g Σ_i (x_gi - mean_g)^2`（等价于 `Σ_g (n_g-1)s_g²`）；`ssTotal = ssBetween + ssWithin`；
  - `dfBetween=k-1`、`dfWithin=N-k`、`dfTotal=N-1`；`msBetween=ssBetween/dfBetween`、`msWithin=ssWithin/dfWithin`；
  - `F = msBetween/msWithin`；`pValue = P(F_{dfBetween,dfWithin} ≥ F) = I_{dfWithin/(dfWithin+dfBetween*F)}(dfWithin/2, dfBetween/2)`；
  - `etaSquared = ssBetween/ssTotal`（效应量，同时以 `effectSize={"name":"etaSquared","value", "formula":"ssBetween/ssTotal"}` 记录）；不额外输出 omega²（ADR 明确记录当前仅 eta²）。
  - 组摘要 `groupId/name/n/mean/ssWithin/sd`（`sd` 用 n-1，n=1 时为 null；Grouped 附加 `sourceCounts`）；记录 `groups/groupIds/groupNames/k/N/grandMean/ss*/df*/ms*/F/pValue/etaSquared/effectSize/distribution/assumptions/precision/inputDigest/resultDigest`。
- 边界：`msWithin <= 0`（组内全常数/全组零方差）返回 `validation_failed/zero_within_variance`（不定义 F=∞，不输出非 JSON 值；即使 ssBetween=0 也此错误）；等均值但组内有方差时 `ssBetween=0`、`F=0.0`、`p=1.0`、`eta²=0.0`；单元素组允许（如 [1] 与 [2,4] 得 F=4/3、eta²=4/7）；负均值合法；极大值溢出/非有限输出返回 `validation_failed/numeric_overflow`；不悄悄产生 NaN/Inf。

### 2.3 平衡双因素固定样本 ANOVA（`prism.anova.twoway.v1`）

- 输入 `design`：
  - `factorA`/`factorB`：`{"name": 可选, "levels": [≥2 个唯一非空名称...]}` 或直接 levels 列表；名称默认 "A"/"B"；因子名≤80、水平名≤80、水平按 casefold 唯一、顺序即水平序；稳定水平 ID `a-0001…`/`b-0001…`。
  - `cells`：要么单元格列表 `[{"a": 水平引用, "b": 水平引用, "values": [number...]}, ...]`，要么嵌套映射 `{A水平: {B水平: [number...]}}`；水平引用按名称（大小写不敏感，也接受生成 levelId）解析，未知 -> `unknown_factor_level`。
  - 平衡固定设计：a≥2、b≥2、a×b 每格必须存在且仅一次、每格重复数 n≥2 且全部相同；缺失 `missing_cell`、重复 `duplicate_cell`、n=0 `empty_cell_values`、n<2 `insufficient_replicates`、重复数不同 `unequal_replicates`；显式拒绝不平衡/缺格/不等重复（不静默套用）；值同单因素有限非 bool 数值规则；任何格均值/SS 计算溢出 -> `numeric_overflow`；`msError<=0` -> `zero_error_variance`。
- 平衡正交分解（行-列-交互，固定效应）：
  - 记 `m_ij` 为 cell 均值，`m_i.` 为 A 水平 i 边际均值（B 水平平均），`m_.j` 为 B 水平 j 边际均值，`m` 为 grand mean；
  - `ssA = b*n Σ_i (m_i. - m)^2`，`dfA=a-1`；
  - `ssB = a*n Σ_j (m_.j - m)^2`，`dfB=b-1`；
  - `ssAB = n Σ_{i,j} (m_ij - m_i. - m_.j + m)^2`，`dfAB=(a-1)(b-1)`；
  - `ssError = Σ_{i,j,k} (x_ijk - m_ij)^2`，`dfError=ab(n-1)`；`ssTotal = ssA + ssB + ssAB + ssError`（恒等式精确到浮点加法顺序），`dfTotal=N-1=abn-1`（`dfA+dfB+dfAB+dfError=dfTotal`）；
  - `msA/B/AB/Error = ss/df`；`FA=msA/msError`、`FB=msB/msError`、`FAB=msAB/msError`；各自 `pValue = f_survival(F, dfEffect, dfError)`；
  - 效应量：`partialEtaSquaredA = ssA/(ssA+ssError)`、`partialEtaSquaredB = ssB/(ssB+ssError)`、`partialEtaSquaredAB = ssAB/(ssAB+ssError)`；`etaSquaredA = ssA/ssTotal`、`etaSquaredB = ssB/ssTotal`、`etaSquaredAB = ssAB/ssTotal`，并在 `effectSizes` 中按 A/B/AB 记录公式/p 值/SS/df/MS/F/效应量，同时保留平铺字段与 `ssDecomposition` 恒等说明。
- 输出记录：`design`（a/b/replicatesPerCell/totalN/cellCount）、`factorA/factorB`（名称与水平摘要 `levelId/name/order/n/mean`）、`cells`（`cellId="cell-0001-0001"…`、a/b、水平 ID、n/mean/ssWithin）、`grandMean`、`ss*/df*/ms*`、`FA/FB/FAB`、`pValueA/B/AB`、`partialEtaSquared*/etaSquared*`、`effectSizes`、`ssDecomposition`、`distribution/assumptions/precision/inputDigest/resultDigest`。列表输入任意顺序/嵌套映射归一化后 `result` 与 digests 相同（按水平序和固定顺序 canonical 化）。`PrismSession.run_two_way_anova(design)` 只读返回同记录（附 session 元数据），不改 session 状态。

### 2.4 多重比较（`prism.anova.comparisons.v1`）

- `source`：显式 groups 列表、one-way 结果记录（`schema=prism.anova.oneway.v1`）或 one-way ok 信封；group 列表/one-way 记录均先复算或校验 `dfWithin>0`、`msWithin>0`、组摘要完整且 `Σn=N`（畸形 -> `invalid_one_way_result`/`invalid_comparison_source`）。
- 比较族：
  - 默认 `pairs=None`：`family.type="all_pairwise"`、定义 `"all k(k-1)/2 unordered pairwise comparisons among k groups"`，`m=k(k-1)/2`，按组序两两 `(i<j)`，`family.k=k`、`familySize=m`、`comparisonCount=m`、`allPairwise=true`、`pairOrder="original_group_order"`。
  - 可选 `pairs=[["refA","refB"], {"groupA":"refA","groupB":"refB"}, ...]`：`family.type="explicit_subset"`、定义明确为显式请求的子集、`m=len(pairs)`、`pairOrder="requested"`，保持请求顺序与方向；引用解析优先 `groupId` 精确、其次组名精确、再 casefold 组名；未知组 `unknown_group`、同组 `invalid_comparison_pair`、重复无序对 `duplicate_comparison_pair`、空/非列表/坏形状 `invalid_comparison_pairs`/`invalid_comparison_pair`。
- 每对比较（输出保持原始顺序，`comparisonId="cmp-0001…"`）：
  - `meanDifference = mean_A - mean_B`（`differenceDirection="groupA - groupB"`）；`standardError = sqrt(msWithin*(1/nA + 1/nB))`；`t = meanDifference/standardError`；`df = dfWithin`；`rawPValue = 2 * min(P(T_df ≤ t), 1-...) = I_{df/(df+t²)}(df/2, 1/2)`（pooled within-group MSE 双尾 Student t）。
  - 校正方法 `method`（别名 `correction_method`，两者冲突 -> `conflicting_correction_method`）：
    - **bonferroni**：`adjustedPValue = min(1, rawPValue * m)`；
    - **holm**：按 `(rawPValue, 原始索引)` 升序赋予 `rank=1..m`（输出仍保持原始比较顺序，rank 明确告知步骤），第 r 步 `stepCandidate = min(1, rawPValue_r * (m - r + 1))`，`adjustedPValue_r = max(adjustedPValue_{r-1}, stepCandidate)`（`adjustedPValue_0=0`）；并列 rawP 用原始索引确定性排序，并列值获得相同 adjustedP（单调 step-down max 保证）。
  - 每对记录 `rank`、`adjustedPValue`、`alphaThreshold`（Bonferroni `alpha/m`；Holm `alpha/(m-rank+1)`）与 `reject = (adjustedPValue <= alpha)`（统一 `<`/`<=` 采用 `<=`，见 `correction.rejectionRule="adjustedPValue <= alpha"`）；`alpha` 必须有限实数 `0<alpha<1`（bool/NaN/Inf/字符串/越界 -> `invalid_alpha`）；method 仅 `bonferroni`/`holm`（否则 `invalid_correction_method`）。
  - 记录 `methodLabel`、`family`、`correction`（method/formula/rejectionRule/adjustedAlphaRule/alpha/upperBound）、`comparisons`、`comparisonCount`、`rejectedCount`、`k/N/dfWithin/msWithin`、`oneWay` 引用（schema/digests/groups 摘要）、`methodDetails`（公式）、`source`（继承 one-way 的 source，Grouped 来源保留 grouped_table）、`inputDigest`（含 oneWayResultDigest/method/alpha/family/pairs）、`oneWayResultDigest`、`precision/resultDigest`。
- 已验证不变量：Bonferroni/Holm adjustedP 与手算公式一致、`rawP <= adjustedP <= 1`、Holm 按 rank 单调不降、Holm 拒绝集 ⊇ Bonferroni 拒绝集（相同 alpha）、并列 p 确定性 rank/adjusted、边界 `alpha==adjustedP` 时 `reject=true` 且下一更小 float 为 false；默认全对比较族与显式子集族均明确记录；source 的 groups/result dict/ok 信封三种形式结果/digest 相同。

### 2.5 分布数值精度与拒绝/错误矩阵

- 不完全 beta：Lentz 连分式（迭代上限 500，eps=3e-16，fpmin=1e-300），`I_x(a,b)` 在 `x` 较小时用连分式、否则用 `1 - I_{1-x}(b,a)` 对称式；F 上尾与双尾 t 均映射到 `I_x`。已知临界值校验：`F(1,10)=4.9646027`、`F(2,15)=3.6823203`、`F(3,20)=3.0983912` 的 `f_survival` ≈0.05（实际误差 <2e-9）；`t(4)=2.7764451051977987` 的 `t_two_sided_p` ≈0.05；F=0 -> p=1；p 随 F 单调降；t 对称；p 有界 [0,1] 且有限。k=2 单因素对 [1,2,3] 与 [4,5,6] 得 F=13.5 等于 `workers/stats` 等方差双样本 t（-3.6742346141747673）²，ANOVA p 与 worker 双尾 t p=0.02131164112875673 在 1e-11 内一致；t 分布输出/计算容差声明 `abs(actual-reference) <= 1e-9 + 1e-8*abs(reference)`（p 检验更严 1e-11/1e-12）。
- 稳定 validation_failed reason 集（实跑 142 条错误记录覆盖 39 种 reason，全部通过冻结 PACT 1.0.0 `ErrorResponse` Schema）：`invalid_groups/invalid_group_count/invalid_group/invalid_group_name/duplicate_group_name/invalid_group_id/duplicate_group_id/invalid_group_values/empty_group_values/non_numeric_value/non_finite_value/invalid_degrees_of_freedom/zero_within_variance/numeric_overflow/invalid_design/missing_factor/invalid_factor/invalid_factor_name/invalid_factor_levels/invalid_factor_level/insufficient_factor_levels/duplicate_factor_level/invalid_cells/invalid_cell_values/empty_cell_values/insufficient_replicates/unequal_replicates/missing_cell/duplicate_cell/unknown_factor_level/zero_error_variance/unknown_group/invalid_comparison_pairs/invalid_comparison_pair/duplicate_comparison_pair/invalid_alpha/invalid_correction_method/conflicting_correction_method/invalid_comparison_source/invalid_one_way_result/invalid_source_metadata/invalid_f_value/invalid_df/invalid_t_value/invalid_beta_arguments/unsupported_table_kind_for_anova`（具体可用 reason 见 `anova.py`）；所有错误原子、无副作用/部分结果，JSON 序列化 `allow_nan=False` 合法。

### 2.6 快照、兼容与只读约定

- C05 不向 session 写入新状态或顶层键；`PrismSession.to_snapshot()` 对 Column/Grouped/XY 继续精确 13 键（无 figure 时 `schema/sessionId/table/analysisColumns/parameters/analysisStarted/graph/documentVersion/versionCounter/runCounter/result/resultError/frozen`；有 C06 figure 时既有可选 `figure` 逻辑完全不变）。既有 C04 表快照/配对校验、C06 figure 快照/导出、C02 分析结果/图样式/冻结/STORE hooks 未改；C05 成功或失败后 `snapshot`/`documentVersion`/`graph_public()`/`result`/`frozen`/`undo_stack`/`redo_stack` 均不变。`PrismSession.from_snapshot` 重开 Grouped/XY/Column 后 C05 方法仍可用且对同输入得到相同结果/digests。
- Grouped/Column/XY 均可不依赖 session 的显式 groups/design 调用 C05 纯函数或 session 显式参数；只有 `groups=None` 从当前表读取时要求 Grouped（Column/XY -> `unsupported_table_kind_for_anova`）。

### 2.7 C05 能力差异与外部未验报告

- `c05_profile_info()`：`profileId="prism-anova-c05-headless"`、`task="EXT-C05"`、`catalogId="C05"`、`gapCardId="GAP-EXT-prism-C05-macos-arm64"`、`referenceKind="internal-headless-profile"`、`notRealDesktopAcceptance=True`。
- `c05_capability_report()` 8 项：supported 4（单因素固定样本 ANOVA、平衡双因素固定单元 ANOVA、Bonferroni/Holm 多重比较、F/t 分布 p 值与效应量）；limited_degradation 1（仅固定样本/平衡设计/显式样本/pooled MSE 两两比较；不含 Tukey/Dunnett/Games-Howell/非参数/加权/不平衡/Type III/重复测量/稳健方法/自动假设检验）；unsupported 1（原生 Prism/SPSS 完整模型、分析对话框/结果表、GUI/图形/标注/比较括号/原生导出）；unverified_external 2（真实 Prism 桌面 ANOVA 与多重比较数值对拍；全量数据集容差/GUI/图表/导出/目视验收）。summary=`{"supported":4,"limited_degradation":1,"unsupported":1,"unverified_external":2}`，附 disclaimer/unsupportedCodes。
- `c05_unverified_external_report()`：`verified=False`，全部 features（`oneWayAnovaDesktopParity`、`twoWayAnovaDesktopParity`、`multipleComparisonsDesktopParity`、`fullDatasetTolerance`、`tukeyDunnettGamesHowellMethods`、`unbalancedTypeIIIAnova`、`repeatedMeasuresAnova`、`guiGraphsAnnotationsExport`）均 false；声明未下载/安装/启动 Prism/SPSS/GUI 或读写真实项目/数据。

## 3. 影响、限制与回退

- 修改/新增：新增 `editors/prism/anova.py`、`tests/ext_c05/`、`tools/ext_c05/`、`docs/workstation/evidence/EXT-C05/`；最小修改 `editors/prism/{session.py,__init__.py,README.md}`；透明同步 `tools/ext_a06/run_ext_a06_tests.py` 的 B03 守卫豁免段（仅 `ext_c05_scope`）；交接 `tasks.json` EXT-C05 字段、`HANDOFF.md` 顶部条目、`STATUS.md`。
- 未修改：`editors/prism/{layouts.py,figure.py,graph.py,table.py,envelope.py}`、`workers/stats/`、16 个既有守卫 runner 与除 ext_a06 外其他既有 tests/tools 的行为断言/计数、`tests/prism`/`tests/ext_c04`/`tests/ext_c06`/`tests/ext_a06`/`tests/grid`/`tests/ext_a04` 等既有测试与旧证据/旧 prestate、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、其他 39 项任务定义/依赖/状态；无第三方/下载/安装/联网/GUI/Prism/SPSS/Office/外部桌面软件；未提交/推送。
- 限制：仅固定样本单因素、平衡双因素（每格相同 n≥2）、pooled-MSE 两两比较 + Bonferroni/Holm、F/t 上尾/双尾 p 与 eta²/partial eta²；不含 Tukey/Dunnett/Games-Howell/非参数/加权/不平衡/Type III/重复测量/稳健方法/自动方差齐性检验；Grouped 来源跳过 excluded/empty/非数值/非有限并记录计数；F/t 分布纯标准库连分式数值误差在声明容差内，极端值可能下溢为 0（有限）；原生 Prism/SPSS 模型/GUI/图表/导出/真实数据对拍未实现/未验。
- 回退：删除 `editors/prism/anova.py`、`tests/ext_c05/`、`tools/ext_c05/`、`docs/workstation/evidence/EXT-C05/`；按 C05 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_a06/run_ext_a06_tests.py`（等价逆操作移除 B03 的 `ext_c05_scope`/`ext_c05_changed`/新详情字段）；恢复 `tasks.json` EXT-C05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现单因素/双因素方差分析与多重比较（明确比较族、校正方法、调整后 P 值、效应量与错误信封），保持 tests/prism 50/0、tests/ext_c04 25/0、tests/ext_c06 23/0 与既有回归」），删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；16 个既有守卫/旧证据/业务/契约/夹具未改，既有 `tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/ext_a06` 23/0 不受影响。
