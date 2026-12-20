# tests/prism/ — MOD-C Prism 统计与图形测试

仅 Python 3.9 标准库；无 GUI、无网络、无第三方依赖。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据。`tests/prism/run_tests.py` 为薄入口，套件实现位于 `tools/prism/run_prism_tests.py`（保持 ARCH-01 既有 copied-workspace 夹具与 M1 arch 步骤不变绿，无需修改既有 tests）。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/prism/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测：**50 PASS / 0 FAIL**，退出 0（`SUMMARY MOD-C pass=50 fail=0 contractVersion=1.0.0`）。输出：

- `02-prism-tests.json`：全部断言结果（脱敏后进证据）
- `03-q01-worker-ttest.json`：Q01 等方差/Welch 数值、REF-01 独立基准、排除/空值诊断
- `04-c01-column-exclusion.json`：C01 表格/排除/空值/重开
- `05-c02-ttest-parameters.json`：C02 参数切换/元数据/版本/撤销
- `06-c03-graph-version-style.json`：C03 图样式/编辑撤销同版/冻结/重开/结构化输出
- `07-store-hooks.json`：STORE-01 快照 hooks

## 覆盖

- **B01–B08 边界**：版本；冻结 `contracts/` 56 文件 0 差异；MOD-C 前 577 个受保护既有文件（含 MOD-A 产物与旧证据）散列 0 变化；REF-01 四个统计基准文件散列未变；`editors/prism` 仅标准库白名单+同目录、无 `workers/core/shell/hosts/adapters` 导入与 UI/网络/统计库 token；`workers/stats` 仅标准库白名单+同目录、无 `editors/core/...` 导入与第三方库 token；二者无 os/pathlib/tempfile/shutil 文件访问；错误码属于冻结集合。
- **Q01（`Q01_01–06`）**：等方差 r1 `t=-3.6742346141747673, df=4, P=0.02131164112875673`、r2 `t=-1.224744871391589, df=4, P=0.2878641347266906` 与 PLAN 第 04/26 节参考值和 REF-01 基准（t/P/CI）在容差内；Welch r1 `df=4.0` 同 t/P，r2 `df=2.56, P=0.3213418550431948` 与 REF-01 独立基准一致；结果通过 PACT `RunResult` Schema 校验；Welch CI 仅结构核对并记录无独立基准。
- **W01–W08 worker 边界**：排除 B4 与 REF-01 排除基准一致（n=2/3、df=3、t=-4.2、P=0.024632078176939243）且 `exclusions`/`emptyCells` 与 `inputDigest` 区分排除和空值；全相等零方差等方差/Welch 均明确 `validation_failed/zero_variance`、无 NaN；单样本/单组/全空 `insufficient_samples`/`invalid_group_count`；文本 `"6"` → `non_numeric_value` 不转 0；NaN/Inf → `non_finite_value`；单侧替代 `unsupported_operation`、v2 `unsupported_version`、非法 alpha `validation_failed`；一组常数另一组变化可计算；引擎/参数/精度/输出列表完整。
- **C01（`C01_01–07`）**：粘贴两列（B/C 行 2–5，含空行）；排除 B4 保留值 3 且状态 `excluded`，B5 空值状态 `empty` 可区分；空值不可排除报错；分析丢弃排除且报告 `exclusions=[B4]` 与 `emptyCells=[B5,C5]`，n=2/3、t=-4.2、P=0.024632078176939；快照重开保留排除标志/空值/结果；恢复 B4 得到原始 P=0.02131164112875673；清除 C4 变空值可撤销恢复。
- **C02（`C02_01–07`）**：S1 等方差首轮结果与 PLAN 一致；结果含方法/参数/输入摘要/排除空值/引擎/精度/版本；切 Welch 输入摘要不变、参数/方法/paramsDigest 变化 r1 结果不变；改 B4 3→6 自动重算等方差 r2；切 Welch r2 与 REF-01 基准一致；撤销恢复 B4=3 与 r1 结果且 `resultVersion==documentVersion==graph.resultVersion`；排除至样本不足时旧结果清空、返回 `validation_failed/insufficient_samples`、图无结果版本。
- **C03（`C03_01–09`）**：图系列 B/C 点值与默认样式；改样式（B 方形/颜色/点大小/线宽）不改数据版本且 SVG 含方形/颜色，非法点形拒绝；改数据后结果与图同版本 `r3`、样式保留、冻结结果/图不变；撤销后数据/结果/图回到 r1 数值且版本一致、样式仍保留；重做后回到 r2 且样式保留；`result_public`/`document_field`/`graph_public` 纯 JSON 可消费且含字段来源；快照重开保留图样式/参数/结果/冻结；空撤销/重做错误信封契约通过。
- **ST01–ST05 STORE-01 hooks**：注册 `prism.session.v1` 资产；`open_from_store` 恢复排除标志/样式/结果（t=-4.2）；恢复 B4 后 `persist_draft` 写沙盒日志、原件散列不变；新 store `resume_from_store` 恢复草稿并重算；`commit_to_store` r2 幂等回放；`attempt_original_write` 返回 `read_only/original_write_disabled`；新 store 重开 r2 保留结果/值/样式。

## 边界与未验

- 不启动 GUI/Prism 参考软件；无真实 Prism 对照、无界面/输入法/布局导出来录屏；统计仅独立双样本双侧 t 检验；Welch CI 无独立基准；无 C04–C08；无 PLAN 第 27 节性能基准。
- 临时文件只在 `--workdir` 内创建（STORE-01 沙盒与原件副本），不写仓库或旧证据；静态检查针对 `editors/prism`、`workers/stats` 实现目录。
