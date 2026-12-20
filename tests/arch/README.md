# tests/arch/ — ARCH-01 边界负测与规则验证

仅使用 Python 3.9 标准库。验证 `tools/arch/check_deps.py` 在真实仓库通过、旧代码例外可列举，并在**临时工作区副本**中注入/移除反例验证检查器能明确失败并恢复通过。不修改真实工作区文件；临时反例在工作区副本中创建后删除。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/arch/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

`--workdir`、`--out-dir` 必须是全新/空目录。退出码 0 当且仅当全部断言通过（2026-12-16 实测 **20 PASS / 0 FAIL**）。输出：

- `02-check-pass.txt` / `02-check-pass.json`：真实仓库检查器文本与结构化报告（应 `ARCH CHECK PASS`，0 违规）
- `04-negative-tests.json`：真实仓库摘要、旧代码例外表、全部负测 case 的 before/after 退出码、违规码、样本违规与清理结果（含必需反例）

## 覆盖

- **R01–R05 真实仓库**：`check_deps.py` 退出 0、`ARCH CHECK PASS`、0 违规（90 文件/149 导入/38 解析边）；旧代码例外按 `mac/ win/ qa/ experiments/` 列举且均存在、文件数 >0、含原因/责任/计划且 `checkedByNewRules=false`；新层目录均被扫描（contracts/core/shell/hosts/tests；editors/adapters/workers 缺失列出）；配置覆盖全部层与违规码。
- **W01–W02 临时工作区副本**：复制 contracts/core/shell/hosts/tests 到 `--workdir/workspace` 后基线检查通过；所有反例清理后恢复 `ARCH CHECK PASS` 且无 `editors/` 残留。
- **N_editor_mutual_import（必需反例）**：在副本中临时加入 `editors/editor_a/panel.py` 与 `editors/editor_b/panel.py` 互引 → 检查器退出码 1，输出 `ARCH CHECK FAIL`，违规 `EDITOR_CROSS_IMPORT`×2 + `IMPORT_CYCLE`×1（循环路径 `editors/editor_a/panel.py -> editors/editor_b/panel.py -> editors/editor_a/panel.py`）；删除反例文件后重跑退出码 0、`ARCH CHECK PASS`、0 违规、无残留。
- **其他边界负测**：单向编辑器互引（`EDITOR_CROSS_IMPORT`）；TS 编辑器双向相对互引（`EDITOR_CROSS_IMPORT`×2 + `IMPORT_CYCLE`）；`core → shell` 反向依赖（`LAYER_NOT_WHITELISTED`）；`core.links → core.project` 跨域（`CORE_DOMAIN_IMPORT`）；`shell → hosts` 反向依赖；`hosts → core`；`shell import openpyxl`（`EXTERNAL_FORBIDDEN`）；`shell import os`（`STDLIB_NOT_WHITELISTED`）；`shell` 内双模块循环（`IMPORT_CYCLE` 含具体路径）；`core import mac`（`LEGACY_IMPORT`）；未知外部包（`EXTERNAL_NOT_WHITELISTED`）；`contracts → shell`（`LAYER_NOT_WHITELISTED`）。每个 case 均验证注入后退出码 1 + 预期违规码/文件，清理后退出码 0、0 违规、无残留；全部完成后真实仓库再次检查仍通过。

## 边界

- 负测在临时副本上创建/删除反例，不修改真实工作区；真实仓库检查前后文件数一致。
- 仅验证静态目录/导入规则与负测行为，不运行应用测试、不检查动态导入、不改被测模块行为。
