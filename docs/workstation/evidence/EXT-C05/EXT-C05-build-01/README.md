# EXT-C05-build-01 证据入口（Prism 方差分析与多重比较 / C05 扩展）

工单：EXT-C05「Prism 方差分析与多重比较（C05 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C05-macos-arm64 立卡）」；accept「C05 通过：对固定样本进行单、双因素与多重比较；自由度、比较族、校正方法和调整后 P 值可核对」；resume「在 editors/prism 增量实现单因素/双因素方差分析与多重比较（明确比较族、校正方法、调整后 P 值、效应量与错误信封），保持 tests/prism 50/0、tests/ext_c04 25/0、tests/ext_c06 23/0 与既有回归」）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-C05-build-01）。

路线：在既有 `editors/prism/` 增量实现 C05 内部无头范围：新增 `editors/prism/anova.py`（纯模型：单因素/平衡双因素固定样本 ANOVA、eta²/partial eta²、Bonferroni/Holm 多重比较、F/t 分布 survival/two-sided p、C05 能力与外部未验报告）；最小修改 `editors/prism/{session.py,__init__.py,README.md}`。既有 `editors/prism/{layouts.py,figure.py,graph.py,table.py,envelope.py}`、`workers/stats/`、16 个既有守卫 runner、既有 `tests/prism`/`tests/ext_c04`/`tests/ext_c06`/`tests/ext_a06`/`tests/grid`/`tests/ext_a04` 行为断言、契约/夹具/旧证据/其他 39 项任务未改；仅按先例在 `tools/ext_a06/run_ext_a06_tests.py` 的 B03 守卫豁免段透明新增 `ext_c05_scope`（不改 A06 断言 ID/计数 23）。设计、公式、错误 reason、守卫与边界说明见 [ADR-20-prism-anova-comparisons.md](ADR-20-prism-anova-comparisons.md)，施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。纯标准库/公开 API，无第三方统计库/下载/安装/联网/GUI/Prism/SPSS/Office/外部桌面软件；不读写真实用户数据/项目/配置。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py --workdir "$TMP/w-c05" --out-dir "$TMP/o-c05"       # 24/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"    # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-c04" --out-dir "$TMP/o-c04"      # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-c06" --out-dir "$TMP/o-c06"      # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-a06" --out-dir "$TMP/o-a06"      # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"       # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea" --out-dir "$TMP/o-ea"        # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-contracts"                     # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-links"                             # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-shell" --out-dir "$TMP/o-shell"    # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-store" --out-dir "$TMP/o-store"    # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"     # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"         # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"        # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"          # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"   # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"    # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"         # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"     # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"       # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"         # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"         # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"         # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"      # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"          # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fio" --out-dir "$TMP/o-fio"       # 31/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"                # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                      # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-C05 未下载/安装依赖、未联网、未启动任何 GUI/Prism/SPSS/Office/外部桌面软件、未读写真实用户数据/项目/配置；合成数据只在全新内存/临时 `--workdir`，测试输出只写全新 `--out-dir`。

## 交付位置与验收映射

- 扩展实现：`editors/prism/anova.py`（新增）、`editors/prism/session.py`、`editors/prism/__init__.py`、`editors/prism/README.md`；`editors/prism/{layouts,figure,graph,table,envelope}.py`、`workers/stats/` 未改（prestate 受保护 0 差异）。
- 测试：`tests/ext_c05/run_tests.py`（仅标准库薄入口）+ `tests/ext_c05/README.md`；`tools/ext_c05/run_ext_c05_tests.py`（24 断言：B01–B05、O01–O05、T01–T04、M01–M04、I01、E01、U01–U02、A01–A02）+ `tools/ext_c05/README.md`。
- 守卫透明同步：16 个既有守卫 runner（demo01…wps）未改且相对各自历史 prestate 0 差异（`ext_c04_scope` 已覆盖并验证 3 个既有 prism 文件）；`tools/ext_a06/run_ext_a06_tests.py` 的历史 B03 也保护 grid3/prism3（A06 prestate），仅在其 B03 守卫豁免段新增 `ext_c05_scope`（=3 个 prism 文件），要求这 3 文件相对 A06 prestate 实际变更、其余 A06 prestate 受保护旧文件 0 差异，不改 A06 断言/计数 23；原 pre-edit 散列在 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes`，新散列/变更记录在 `09-boundary-guard.json`、`10-final-check.txt`、`01-env-and-files.txt`；A06 旧 prestate/旧证据未改。C04/C06 守卫 runner 在 C05 prestate protectedTree 内且 0 差异。
- 交接：`tasks.json` EXT-C05 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-C05；40 任务，DONE 35、REVIEW 1、TODO 4；其余 39 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 单因素固定样本 ANOVA（SS/df/MS/F/p/eta²/恒等） | 显式 3 组不等 n（3/4/2）：`ssBetween=52.5`、`ssWithin=7.5`、`ssTotal=60`、`df=(2,6,8)`、`ms=(26.25,1.25)`、`F=21.0`、`p=0.001953125`、`eta²=0.875`；组摘要 n/mean/ssWithin/sd 与恒等全部 (1e-9) 一致；k=2 对 [1,2,3]/[4,5,6] `F=13.5` 等于 `workers/stats` 等方差 t（-3.6742346141747673）²，p 与 worker 双尾 t `0.02131164112875673` 1e-11 内一致；F/t 临界 p≈0.05（F(1,10) 4.9646027、F(2,15) 3.6823203、F(3,20) 3.0983912、t(4) 2.776445105）与单调/对称/有界；零组内方差/单元素组/等均值 p=1/负均值/极端值溢出均明确 | `03-c05-oneway-anova.json`、O01–O04 |
| 2. 双因素平衡固定样本 ANOVA（交互/效应量/分解/非法设计） | 2×2 n=2 含交互：cell 均值 1.5/3.5/5.5/9.5，`ssA=50/ssB=18/ssAB=2/ssError=2/ssTotal=72`、`df=(1,1,1,4,7)`、`ms=(50,18,2,0.5)`、`F=(100,36,4)`、`p=(5.62e-4,3.88e-3,0.1161165)`、partial η²=(0.961538,0.9,0.5)、η²=(0.694444,0.25,0.0277778)；列表/嵌套映射/乱序 cells 结果与 digest 一致；3×2 n=3 `df=(2,1,2,12,17)`、`N=18`、`msError=1`；缺格/重复数不等/n<2/空格/未知水平/重复格/水平不足/重复水平/缺因子/非数值/bool/NaN/Inf/零误差方差/溢出全部稳定错误且原子 | `04-c05-twoway-anova.json`、T01–T04 |
| 3. 多重比较（比较族/校正/调整 p/rank/并列/拒绝规则/子集） | 3 组全对 m=3：raw t 与 worker 双尾 p 一致（`-3.6742346`→0.010401720935、`-7.3484692`→0.000324974679）；Bonferroni `min(1,raw*m)` 手算逐项一致；Holm 按 `(rawP,原始索引)` rank `[4,2,1,5,3,6]`（4 组等方差并列场景）确定、adjusted 单调且并列值相同、手算一致；`reject=adjusted<=alpha` 边界 `alpha==adj` 为 true、nextafter 为 false（Bonferroni/Holm 均验）；Holm 拒绝集逐 alpha（.05/.01/.001）为 Bonferroni 超集且 adjusted≤Bonferroni；默认 `family=all_pairwise, m=k(k-1)/2` 定义与显式 subset `family=explicit_subset, m=len(pairs)` 保持请求顺序/方向；groups/result/envelope 三种 source digest 相同；未知组/重复对/同组/空/坏 pairs/非法 alpha/method/冲突/source/畸形 one-way 全部稳定 PACT 错误 | `05-c05-multiple-comparisons.json`、M01–M04 |
| 4. C04 Grouped 来源与只读/错误原子/快照兼容 | Grouped 2 组读取 usable 数值（对照组 usable 4/excluded 1/empty 2/nonNumeric 2 → n=4 mean3 ss10；处理组 usable 6 → n=6 mean17 ss166）；`N=10, ssBetween=470.4, ssWithin=176, F=21.381818, p=0.001701196, eta²=0.727723`；同表 multiple rawP 与 one-way p 一致（m=1）；Column/XY 源调用返回 `unsupported_operation/unsupported_table_kind_for_anova` 且 `tableKind` 正确，显式数据仍可用；Grouped 全空/单组/零组内方差错误；成功/错误前后 snapshot/documentVersion/graph/result/frozen/undo/redo 不变；无图旧 session 快照精确 13 键，Grouped 重开再次计算 result 相同；142 条错误全 PACT Schema 合法、39 种 reason、0 非有限/NaN 残留 | `06-c05-grouped-source-and-errors.json`、O05、I01、E01、B05 |
| 5. Unicode/边界/能力差异/外部未验 | 中文组名/因子/水平/自定义组 ID `组-1` 保持、中文 pairs 引用/拉丁大小写不敏感解析正确；组名 80/ID 64 接受、81/65 拒绝，因子水平 81 拒绝；60×3 大样本、极小 1e-9、1e12 偏移大值、负均值、等均值、极端差异均有限且 `allow_nan=False` 可序列化；C05 能力 8 项 summary supported=4/limited=1/unsupported=1/unverified_external=2，profile/task/C05/gapCard 正确；外部报告 `verified=false` 全 features false、声明未下载/安装/启动 Prism/SPSS/GUI；静态扫描 editors/prism 8 个 py 仅标准库白名单+相对导入/无禁用 token/无文件系统导入，薄入口标准库 | `07-c05-unicode-boundary-static.json`、`08-c05-capabilities-external.json`、`09-boundary-guard.json`、U01–U02、A01–A02、B04 |
| 6. 守卫/边界/全量回归 | prestate 1529 个其余受保护旧文件 0 差异（含 16 既有守卫、C04/C06 守卫、workers/stats、旧证据）；3 个允许 prism 文件实际变更；`tools/ext_a06/run_ext_a06_tests.py` 原散列留档 00、新散列留档 09/10/01，仅 B03 加 `ext_c05_scope`（3 prism 实际变更、其余旧文件 0 差异），A06 23/0；夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全量套件/ m1/arch/check 见 `10-final-check.txt` | `00-pre-state.json`、`09-boundary-guard.json`、`10-final-check.txt` |

## 证据文件（15 个）

`00-pre-state.json`（改代码/守卫前捕获：protectedTree 1529 个旧文件散列（排除任务文档、`evidence/EXT-C05`、3 个允许 prism 文件、1 个授权守卫 `tools/ext_a06/run_ext_a06_tests.py`）、allowedScopeOriginalHashes 3 文件、authorizedRegressionGuardOriginalHashes 1 守卫原散列、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、C05 子卡、40 任务/DONE 35/TODO 5/current=EXT-C05/EXT-C05 TODO、新路径 existenceBefore false）；`01-env-and-files.txt`；`02-ext-c05-tests.json/.txt`；`03-c05-oneway-anova.json`；`04-c05-twoway-anova.json`；`05-c05-multiple-comparisons.json`；`06-c05-grouped-source-and-errors.json`；`07-c05-unicode-boundary-static.json`；`08-c05-capabilities-external.json`；`09-boundary-guard.json`；`10-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-20-prism-anova-comparisons.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Prism/SPSS 桌面 ANOVA 与多重比较数值对拍、全量参考数据集容差、真实软件 GUI/分析对话框/图形/显著性括号标注/原生项目导出/目视验收；未启动任何外部桌面软件/GUI，未下载/安装第三方库或 Prism/SPSS，未读写真实用户数据/项目/配置。既有未验项（真实 Office/WPS/FlowJo/SPSS/Illustrator/Origin/ImageJ 桌面、Windows 实机、PLAN 26–30 性能门槛等）保持原状。
- 限制：仅固定样本单因素、平衡双因素（a,b≥2，每格相同 n≥2，固定效应、交互）、pooled-MSE 两两比较 Bonferroni/Holm；不含 Tukey/Dunnett/Games-Howell/非参数/加权/不平衡/Type III/重复测量/稳健方法/自动方差齐性检查；Grouped 来源只使用可用数值并按规则跳过 excluded/empty/非数值/非有限并计数；F/t 分布纯标准库连分式；C05 只读不把结果写入 session 快照/版本。
- 交接/独立复核：`tasks.json` EXT-C05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C05-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-C05；40 任务，DONE 35、REVIEW 1、TODO 4）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。复核请按上方命令在全新临时目录串行运行，抽查 02–10、ADR-20、README/WORKLOG；重点核对单因素/双因素 SS/df/MS/F/p/效应量恒等与 k=2 F=t² 基准、非法/零方差/不平衡原子错误、Holm/Bonferroni 调整 p/rank/拒绝规则/族、Grouped 跳过诊断与只读 13 键快照、ext_a06 守卫仅 `ext_c05_scope` 透明同步且原/新散列与 1529 其余旧文件 0 差异、夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/prism/anova.py`、`tests/ext_c05/`、`tools/ext_c05/`、`docs/workstation/evidence/EXT-C05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_a06/run_ext_a06_tests.py`；恢复 `tasks.json` EXT-C05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 EXT-C05 条目并运行 `check.py --sync`；16 既有守卫/旧证据/业务/契约/夹具未改，既有 `tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/ext_a06` 23/0 不受影响。
