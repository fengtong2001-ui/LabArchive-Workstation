# ARCH-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：ARCH-01 依赖方向检查（依赖 PACT-01 已 DONE；接手时 `current=ARCH-01`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `tools/arch/`（`arch-rules.json`、`check_deps.py`、`README.md`）、`tests/arch/`（`run_tests.py`、`README.md`）与本证据目录 `docs/workstation/evidence/ARCH-01/ARCH-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/project/`、`core/links/`、`shell/`、`hosts/`、正式应用源码、旧证据、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/未安装依赖；未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. LINK-01 已由肥鱼复核置 DONE（reviewer「肥鱼独立复跑 tests/links/run_tests.py：新 out-dir exit 0，25 PASS / 0 FAIL；边界、冻结契约与既有 17 文件核对通过」），`current` 切到 ARCH-01 后置 ACTIVE（owner 我，工单 ARCH-01-build-01），`check.py --sync` 退出 0。
2. 读任务卡（scope「构建规则、边界负测」；accept「故意加入编辑器互引时检查失败，删掉反例后恢复；旧代码例外可列举」；resume「按第 06 节建立导入白名单和循环检查」）、PLAN 第 06/11/12/29/30 节、现有 `contracts/`、`core/project/`、`core/links/`、`shell/`、`hosts/headless/`、各 `tests/` 的导入关系。
3. 设计：新建独立工具目录 `tools/arch/`（不放在旧版例外 `qa/` 中），规则配置外置 JSON 便于审阅；检查器只读源码，按层（contracts/core/shell/hosts/editors/adapters/workers/tests）解析 Python AST 与 JS/TS 静态导入，按白名单校验并做文件级强连通分量循环检测；`mac/ win/ qa/ experiments/` 在配置中列为显式旧代码例外并在每次报告中列举统计，不按新层规则检查也不搬迁；负测在临时工作区副本注入反例（含编辑器互引），验证检查器非 0 退出与明确违规码，再删除反例验证恢复通过，不触碰真实仓库。

## 2. 实现内容

- `tools/arch/arch-rules.json`：schemaVersion 1；扫描根 8 个；旧版例外路径 4 个；全局标准库白名单 49 项；`forbiddenExternal` 列出 GUI/网络/数据库/办公引擎模块；`allowedExternal` 空（第三方需显式白名单）；每层 `allowedFirstParty`（`contracts`→仅自身内部；`core`/`editors`/`adapters`/`workers`→`contracts`+`$self`；`shell`→`contracts`+`shell`；`hosts`→`contracts`+`hosts`+`shell`；`tests`→全部工作台层+tests）；`contracts`/`shell` 额外限定标准库白名单（shell 禁 os/pathlib 等）；违规码说明 10 个；旧代码例外的 layer/reason/owner/removal/plannedTask。
- `tools/arch/check_deps.py`：
  - 文件收集（排除 `__pycache__` 等）与层/域分类（`core.<domain>`、`editors.<id>`、`hosts.<host>`、`adapters.<engine>`、`workers.<domain>`、`tests.<subdir>`）；测试辅助模块按 `tests/**/<name>.py` 解析（如 `schema_validator` 解析到 `tests/contracts/schema_validator.py`）。
  - Python AST：绝对导入、相对导入（按文件所在包与 `__init__.py` 解析到具体文件）；JS/TS 正则解析静态 import/export/import() 与相对路径候选扩展解析。
  - 规则检查：第一方导入白名单匹配（含 `$self` 展开）；编辑器跨编辑器优先判 `EDITOR_CROSS_IMPORT`；核心跨域判 `CORE_DOMAIN_IMPORT`；旧版目录判 `LEGACY_IMPORT`；未解析第一方/相对导入 `UNRESOLVED_IMPORT`；标准库按层白名单 `STDLIB_NOT_WHITELISTED`；外部禁用/未白名单 `EXTERNAL_FORBIDDEN`/`EXTERNAL_NOT_WHITELISTED`；语法错误 `PARSE_ERROR`。
  - 循环检查：解析边构建文件图，Tarjan SCC，每个含环 SCC 输出一条具体路径（如 `a -> b -> a`），`IMPORT_CYCLE` 含 `cycle` 数组。
  - 旧代码例外报告：实时统计路径存在性、文件数、Python 数，附配置中的原因/责任/计划，`checkedByNewRules=false`。
  - CLI：`--root`（默认仓库根）、`--config`（默认脚本旁 `arch-rules.json`）、`--json-out`；退出码 0 通过/1 违规/2 配置或用法错误；文本与 JSON 排序确定。
- `tests/arch/run_tests.py`：真实仓库检查 R01–R05；复制 `contracts/core/shell/hosts/tests` 到 `--workdir/workspace` 基线 W01；13 个负测 case（编辑器双向互引必需反例、单向互引、TS 编辑器双向互引、core→shell、core 跨域、shell→hosts、hosts→core、外部 openpyxl、shell os 标准库、shell 循环、legacy mac、未知外部包、contracts→shell），每个 case 注入后期望 rc=1 + 预期违规码/文件，清理后 rc=0 + 0 违规 + 无残留；全部完成后 W02 副本恢复通过、R04 真实仓库仍通过且文件数不变、R05 配置覆盖检查。

## 3. 自测失败与修正

1. 检查器首次运行前 Python 语法错误：辅助函数 `add_violation` 调用使用了关键字 `import=`（Python 保留字）。修正：参数改名 `import_` 并在条目中写回 JSON 字段 `"import"`；逻辑未变。
2. 负测脚本初稿含未使用的条件分支与临时输出文件写入；开跑前清理为直接 `R05_config_covers_all_layers_including_absent_editors` 检查并移除多余临时文件。
3. 其余核心检查与负测首轮通过（20 PASS / 0 FAIL）；`tests/arch/README.md` 中真实仓库文件数按最终加入 `tests/arch/README.md` 后更新为 90（与 `02-check-pass.json` 一致）。

## 4. 最终验证结果

命令（仓库根）：
- `python3 tools/arch/check_deps.py` 退出 0：`RESULT: ARCH CHECK PASS`，`files scanned: 90 (python=28, js/ts=1), imports checked: 149, resolved edges: 38`，`violations: 0`；层文件计数 contracts=51、core=11、shell=7、hosts=5、tests=16、editors/adapters/workers=0（`absentRoots: editors, adapters, workers`）；旧代码例外 4 项列举完整。
- `python3 tests/arch/run_tests.py --workdir <fresh> --out-dir <fresh>` 退出 0，**20 PASS / 0 FAIL**：真实仓库 R01–R05 通过；临时副本基线通过；13 个负测 case 全部「注入 rc=1（明确违规输出/期望违规码与文件）→ 清理后 rc=0、0 违规、无残留」；必需编辑器互引反例违规明细为 `EDITOR_CROSS_IMPORT`×2（`editors/editor_a/panel.py:1`、`editors/editor_b/panel.py:1`）+ `IMPORT_CYCLE`×1（`editors/editor_a/panel.py -> editors/editor_b/panel.py -> editors/editor_a/panel.py`），清理后 `RESULT: ARCH CHECK PASS`；全部完成后副本与真实仓库均无 `editors/` 残留、真实仓库通过。
- 受保护既有文件（contracts/core/shell/hosts/tests 旧 + mac/win/qa/experiments 共 402 文件）散列未变；冻结 `contracts/` 56 文件 0 差异；`check.py --sync`、无参数检查、`--baseline` 均退出 0（见 05-final-check.txt）。

## 5. 未验与边界

- 静态检查器不运行应用/测试，不接入 CI 钩子（QA-01 范围）；动态导入（`importlib`、`__import__`、`eval`）不解析；JS/TS 仅正则扫描静态 import/export/import()，不解析复杂语法/类型别名/路径别名（tsconfig paths 等）；`allowedExternal` 与标准库白名单需随新依赖显式更新配置并复核。
- 旧版目录只列举为显式例外、未按新层规则检查也未搬迁；检查器本身位于 `tools/arch/`（BASE-01 快照之外的新增构建规则工具），不改任何被测模块行为。

## 6. 交接与回退

- `tasks.json`：ARCH-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 ARCH-01-build-01，2026-12-16）」），登记本目录 10 个证据文件；`current` 保持 ARCH-01；未置 DONE。
- 下一步：独立复核按 `tools/arch/README.md` 与 `tests/arch/README.md` 执行 `python3 tools/arch/check_deps.py`（预期退出 0）与 `python3 tests/arch/run_tests.py --workdir <fresh> --out-dir <fresh>`（预期 20 PASS / 0 FAIL，exit 0），抽查 02/03/04 证据、确认必需编辑器互引反例与恢复记录、旧代码例外列举与受保护文件未变；通过后置 DONE，随后 QA-01 前置全部满足（SHELL-01/ARCH-01/LINK-01 均 DONE）可排期接入自动验证。
- 回退：删除新增 `tools/arch/`、`tests/arch/` 与 `docs/workstation/evidence/ARCH-01/ARCH-01-build-01/`；把 `tasks.json` 中 ARCH-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用/旧证据/夹具/契约/core/project/core/links/shell/hosts 未改。
