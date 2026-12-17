# EXT-C05-build-01 施工记录（WORKLOG）

工单：EXT-C05「Prism 方差分析与多重比较（C05 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C05-macos-arm64 立卡）」；accept「C05 通过：对固定样本进行单、双因素与多重比较；自由度、比较族、校正方法和调整后 P 值可核对」；resume「在 editors/prism 增量实现单因素/双因素方差分析与多重比较（明确比较族、校正方法、调整后 P 值、效应量与错误信封），保持 tests/prism 50/0、tests/ext_c04 25/0、tests/ext_c06 23/0 与既有回归」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-C05 卡（开工时 TODO，owner/evidence 空，current=EXT-C05；40 任务/DONE 35/TODO 5）、GAP-01 子卡 `GAP-EXT-prism-C05-macos-arm64`（P1，weight 3，catalogId C05，capability 方差分析，operation「对固定样本进行单、双因素与多重比较」，passCondition「核对自由度、比较族、校正方法和调整后 P 值」）、`catalog.tsv` C05 行、`PLAN.md` C05 行、`contracts/` 1.0.0、`editors/prism/{README,session,layouts,figure,graph,table,envelope,__init__}.py`、`workers/stats/ttest.py`（只读参考不完全 beta/t 分布，不改）、既有 `tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/ext_a06` 23/0、`tests/grid` 56/0、demo/s1–s3 用法。
2. 边界决定：新增 `editors/prism/anova.py`；最小修改既有 `editors/prism/{session.py,__init__.py,README.md}`（这 3 个文件被 16 个既有守卫的 `ext_c04_scope` 覆盖）；不改 `layouts.py`/`figure.py`/`graph.py`/`table.py`/`envelope.py`、`workers/stats/`、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据、其他 39 项任务；无第三方统计库/下载/安装/联网/GUI/Prism/SPSS/Office/外部桌面软件；不提交/推送。识别 `tools/ext_a06/run_ext_a06_tests.py` 历史 B03 保护旧 prism 3 文件后，按先例仅在该 B03 守卫豁免段透明新增 `ext_c05_scope`（详见 §3.4）。
3. 修改代码/守卫前捕获 `00-pre-state.json`（先建证据目录）：
   - `protectedTreeFileCount=1529`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-C05`、3 个允许修改的既有 `editors/prism/{__init__.py,README.md,session.py}`、1 个授权守卫 runner `tools/ext_a06/run_ext_a06_tests.py`；包含 16 个既有守卫 runner、`tools/ext_c04`/`tools/ext_c06` 守卫、`editors/prism` 其他既有文件、`workers/stats`、旧证据、契约、夹具、catalog）。
   - `allowedScopeOriginalHashes` 3 文件原散列；`authorizedRegressionGuardOriginalHashes={"tools/ext_a06/run_ext_a06_tests.py": "1a8db3d87e9ae8189834a1df3d46eab777dc8fecb7f1788a7256543b462d1a2c"}` 并附说明；`contractsFrozenCheck` 56 文件 0 差异；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` C05；`tasksState` EXT-C05 TODO/current=EXT-C05/40/DONE 35/TODO 5；新路径 `editors/prism/anova.py`/`tools/ext_c05`/`tests/ext_c05` existenceBefore=false。
   - 01 capture 后未改 `00-pre-state.json`；A06 旧 prestate/旧证据未修改。
4. 置 EXT-C05 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C05-build-01，2026-12-17）），current 保持 EXT-C05；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 40 tasks, 104 cases, current EXT-C05；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/prism/anova.py`（新增）**：
   - `AnovaError` 稳定 code/reason/details；`_error_from_exc` 经 `error_response` PACT 1.0.0 信封并 JSON 安全化 details；`ok` 信封含 `analysisType/method/result/inputDigest/resultDigest`。
   - 分布：`f_survival(x, df1, df2)` 映射 `I_{df2/(df2+df1*x)}(df2/2, df1/2)`；`t_two_sided_p(t, df)` 映射 `I_{df/(df+t²)}(df/2,1/2)`；`_betacf`/`_betainc` 为纯标准库 Lentz 连分式（500 迭代上限，eps 3e-16，fpmin 1e-300），校验有限/正 df 与有限 F/t。
   - 单因素：`_normalize_groups`（k≥2、唯一名称 casefold/ID≤64 名称≤80、values 非空列表、每值有限非 bool、总 N>k、允许不等 n/单元素组）、`_normalize_one_way`/`_compute_one_way`：计算组 n/mean/ssWithin/sd、grandMean、ssBetween/ssWithin/ssTotal、df、ms、F、p、etaSquared；`msWithin<=0` 返回 `zero_within_variance`，非有限中间/输出 -> `numeric_overflow`；`inputDigest` 对 canonical groups，`resultDigest` 对整条记录（不含自身）；`source`/`group_metadata` 记录 grouped 提取计数。
   - 双因素：`_normalize_factor`（levels≥2、名称≤80、casefold 唯一、稳定 `a-0001/b-0001`）、`_extract_cells_list`/`_extract_cells_mapping`（支持单元格列表与嵌套映射，水平引用按 ID/精确/ casefold 名称解析）、`_normalize_two_way`（齐全 a×b、无重复/未知、n≥2、各格 n 相同、有限数值）、`_compute_two_way`（cell/factor 摘要、SS_A/B/AB/Error/Total、df、MS、F、p、partial η²/η² 与 `effectSizes` 公式、`ssDecomposition`）；`msError<=0` -> `zero_error_variance`；溢出 -> `numeric_overflow`；列表乱序/嵌套映射结果与 digest 相同。
   - 多重比较：`_validate_one_way_record`（接受 one-way result 记录或 ok 信封，验证 groups/k/N/dfWithin/msWithin）、`_build_pairs`（默认 all_pairwise m=k(k-1)/2；显式 pairs 子集解析 groupId/名称/ casefold、未知/同组/重复/空/坏形状稳定错误）、`_compute_comparisons`（se=sqrt(msWithin*(1/nA+1/nB))、t、df、rawP=t_two_sided_p、Bonferroni min(1,raw*m)、Holm 按 (rawP,原索引) rank + 单调 step-down、`reject=adjusted<=alpha`、alphaThreshold、family/correction 元数据、digests）。
   - 能力/外部未验：`C05_PROFILE`、`C05_CAPABILITIES`（8 项：supported 4/limited_degradation 1/unsupported 1/unverified_external 2）、`C05_UNVERIFIED_EXTERNAL`（verified=false 全 features false）；`c05_profile_info`/`c05_capability_report`/`c05_unverified_external_report`。
2. **`editors/prism/session.py`**：导入 `math` 与 `.anova` 别名函数；新增只读 `_grouped_anova_input`（Grouped 表逐组/子列/行提取 usable 有限非 bool 数值，跳过 excluded/empty/非数值/非有限并记录 sourceCounts；非 Grouped 返回 `unsupported_operation/unsupported_table_kind_for_anova` + `details.tableKind`；source 含 tableId/tableName/rowCount/groupCount/tableSnapshotDigest）、`_attach_anova_session`、`run_one_way_anova(groups=None)`、`run_two_way_anova(design=None)`、`run_multiple_comparisons(...)`/`compare_means(...)`；成功信封附 sessionId/documentVersion/tableId/tableKind；不触碰表/图/结果/frozen/撤销栈/快照/版本。
3. **`editors/prism/__init__.py`**：导出 `ANOVA_ONE_WAY_SCHEMA`/`ANOVA_TWO_WAY_SCHEMA`/`COMPARISONS_SCHEMA`/`AnovaError`/`one_way_anova`/`two_way_anova`/`compare_means`/`multiple_comparisons`/`f_survival`/`t_two_sided_p`/`c05_profile_info`/`c05_capability_report`/`c05_unverified_external_report`，既有导出全保留。
4. **`editors/prism/README.md`**：标题/模块表增加 C05 与 `anova.py`；新增 C05 API、单/双因素公式、Grouped 规则、多重比较公式/族/拒绝规则、分布精度、能力/外部未验、守卫同步、只读/快照兼容与限制；修正旧「未实现方差分析/多重比较」说明。
5. **测试/证据**：`tests/ext_c05/run_tests.py` 薄入口；`tools/ext_c05/run_ext_c05_tests.py` 24 断言（B01–B05、O01–O05、T01–T04、M01–M04、I01、E01、U01–U02、A01–A02）+ 场景 02–09；`tests/ext_c05/README.md`/`tools/ext_c05/README.md`；ADR-20/README/WORKLOG/最终证据。

## 3. 自测失败与修正（保留记录）

1. **极端数值溢出安全（实现预防性修正）**：初稿单/双因素 SS 使用 `(diff) ** 2`；Python 对巨有限数幂运算会抛 `OverflowError`（而非返回 inf），不能落到 PACT `numeric_overflow`。改为显式 `diff * diff`（并保留 `_ensure_finite_outputs` 最终非有限守卫），极端值测试（单因素 ±1e308 组、双因素 ±1e308 值）实测返回 `validation_failed/numeric_overflow` 无异常/NaN；同时 `_error_from_exc` 将 details 中非有限数安全转字符串，保证错误信封 `json.dumps(allow_nan=False)` 合法。
2. **API 入口默认参数与来源校验**：为缺省调用 `one_way_anova()`/`two_way_anova()`/`compare_means()`/`PrismSession.run_two_way_anova()` 增加 `None` 默认并返回 PACT `validation_failed`（`invalid_groups`/`invalid_design`/`invalid_comparison_source`）而非 TypeError；`one_way_anova` 增加 `source`/`group_metadata` 必须为对象的校验（`invalid_source_metadata`）。
3. **测试初稿期望值错误（实现输出正确，修正测试口径）**：首次运行 `ext_c05` 为 21 PASS / 3 FAIL：
   - O04 负均值样本三组手动总均值误写 -5，实际值为 (-8,-2,-2) 均值加权 `-4.0`；修正断言后通过（F=12、p=0.008）。
   - T01/T04 双因素交互 SS 手动误算为 8；按 cell 均值 1.5/3.5/5.5/9.5、grand=5、交互效应 ±0.5，`ssAB=n*Σinteraction²=2*4*0.25=2`，`ssTotal=50+18+2+2=72`，`msAB=2`、`FAB=4`、`pAB=f_survival(4,1,4)=0.1161165`，`partialEta²AB=2/(2+2)=0.5`，`eta²AB=2/72=0.0277778`；修正测试期望（以及 T04 的 partial/eta 值）后通过；T02/T03/M 等保持通过。
4. **历史守卫 `ext_a06` 与旧 prism 文件交叉保护**：修改旧的 3 个 `editors/prism` 文件后，`tests/ext_a06` B03 因 A06 prestate 把 prism 3 文件列为受保护旧文件而报差异（`tests/prism`/`ext_c04`/`ext_c06` 直接通过）。按 FIX-DOCVER-01/EXT-C04/EXT-A06 先例，**编辑该 runner 前**已把其原散列记录进 C05 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes` 并从 C05 protectedTree 排除（1529）；仅在该 runner B03 增加 `ext_c05_scope`（3 个 prism 文件）并要求相对 A06 prestate 实际变更、其余 A06 受保护旧文件 0 差异，不改 A06 断言 ID/个数 23；修改后 `tests/ext_a06` 23/0、`tests/ext_c05` 24/0；C04/C06 守卫 runner 未改且 `tests/ext_c04` 25/0、`tests/ext_c06` 23/0。
5. **README 旧限制句与测试 B04**：旧 README 仍写「未实现方差分析、多重比较」，改为 C05 已实现范围并保留其余未实现清单；补全 `tests/ext_c05/README.md`/`tools/ext_c05/README.md` 后 B04 通过（8 个 prism py、badImports=[]、badTokens=[]、fsImports=[]、wrapperOk=True、readmeOk=True）。
6. **场景证据补全**：确认 03–09 全部非空（one-way/two-way/comparisons/groupedSource+errors+audit/unicode+boundary+static/capabilities/boundary-guard），02–09 不写临时路径/非有限数；最终由全新 A/B 运行复制进证据。

## 4. 验证结果

- `tests/ext_c05`：**24 PASS / 0 FAIL** exit 0（`SUMMARY EXT-C05 pass=24 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 0，02 JSON 去 `ranAt` 逐字段一致，03–09 场景 JSON A/B 逐字节一致且与证据一致、无绝对临时路径；142 条记录错误全部通过冻结 PACT `ErrorResponse` Schema（39 种 reason、2 种 code，invalid=[]）。
- 既有全量套件全部 exit 0：prism 50/0、ext_c04 25/0、ext_c06 23/0、ext_a06 23/0、grid 56/0、ext_a04 20/0、contracts 97/0（仅 `--out-dir`）、links 25/0（仅 `--out-dir`）、shell 46/0、store 27/0、document 47/0、slides 57/0、image 30/0、wps 44/0、references 46/0、plots 22/0、events 22/0、statistics 24/0、vector 22/0、demo01 35/0、demo02 43/0、demo03 16/0、migrate 17/0、gap 16/0、fileio 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 40 tasks, 104 cases, current EXT-C05；BASELINE MATCH 122）。（具体完整输出以 `10-final-check.txt` 为准。）
- 边界：C05 prestate 1529 个其余受保护旧文件 0 差异（含 16 个既有守卫、`tools/ext_c04`/`tools/ext_c06` 守卫、prism 其他文件、workers/stats、旧证据）；3 个允许 prism 文件实际变更；1 个授权守卫 ext_a06 原/新散列实际不同、仅 B03 新增 `ext_c05_scope`；参考夹具 7 文件 0 变化；contracts 56 文件 0 差异；catalog SHA `0ece6bac…`/104 行未变；其余 39 项任务未改；git index 空、未提交/推送；无 `__pycache__`/仓库残留目录；无残留测试启动 GUI/Prism/SPSS/Office/外部桌面/JVM 进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-c05-tests.json/.txt`、`03-c05-oneway-anova.json`、`04-c05-twoway-anova.json`、`05-c05-multiple-comparisons.json`、`06-c05-grouped-source-and-errors.json`、`07-c05-unicode-boundary-static.json`、`08-c05-capabilities-external.json`、`09-boundary-guard.json`、`10-final-check.txt`、`ADR-20-prism-anova-comparisons.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Prism/SPSS 或任何 GUI/外部桌面软件，不读写真实用户项目/数据/配置；真实 Prism/SPSS 桌面单/双因素 ANOVA 与多重比较数值对拍、全量参考数据集容差、GUI/分析对话框/图表/显著性括号标注/原生导出/目视验收均未验/未实现；能力报告 `limited_degradation`/`unsupported`/`unverified_external` 如实登记，外部报告 `verified=false` 全部 features false。
- 仅固定样本单因素与平衡双因素（每格相同 n≥2）、pooled-MSE 两两比较 + Bonferroni/Holm、F/t 分布 p 值与 eta²/partial eta²；无 Tukey/Dunnett/Games-Howell/非参数/加权/不平衡/Type III/重复测量/稳健方法/自动方差齐性检验；Grouped 来源只取可用数值并按规则跳过/计数；C05 只读不把结果加入 session 快照；未来若改其他既有 prism 文件或守卫 runner 须按先例记录原/新散列并透明更新。

## 6. 交接与回退

- `tasks.json`：EXT-C05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C05-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 EXT-C05），不置 DONE；其余 39 项任务定义/依赖/状态未改（40 任务，DONE 35、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-C05 条目；`STATUS.md` 由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_c05` 24/0 与 A/B 一致、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/ext_a06` 23/0、`tests/grid` 56/0、`tests/ext_a04` 20/0、全量既有套件/m1/arch/check；抽查 02–10/ADR-20/README/WORKLOG，核对单因素 SS/df/MS/F/p/eta² 与 F=t²/p 基准、双因素平衡 SS 分解/交互/效应量及非法设计拒绝、Holm/Bonferroni 调整 p/rank/并列/拒绝边界/拒绝集/族定义、Grouped 提取计数与只读快照 13 键/错误原子、ext_a06 守卫仅 `ext_c05_scope` 透明同步且 prestate 1529/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/prism/anova.py`、`tests/ext_c05/`、`tools/ext_c05/`、`docs/workstation/evidence/EXT-C05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_a06/run_ext_a06_tests.py`；恢复 `tasks.json` EXT-C05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现单因素/双因素方差分析与多重比较（明确比较族、校正方法、调整后 P 值、效应量与错误信封），保持 tests/prism 50/0、tests/ext_c04 25/0、tests/ext_c06 23/0 与既有回归」），删除 `HANDOFF.md` 顶部 EXT-C05 条目并运行 `check.py --sync`；16 既有守卫/旧证据/业务/契约/夹具未改，既有 `tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/ext_a06` 23/0 不受影响。
