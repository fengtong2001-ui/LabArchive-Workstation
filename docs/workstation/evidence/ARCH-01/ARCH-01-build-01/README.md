# ARCH-01-build-01 证据入口

工单：ARCH-01 依赖方向检查（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`tools/arch/`（规则配置 `arch-rules.json` + 检查器 `check_deps.py` + `README.md`）、`tests/arch/`（边界负测 `run_tests.py` + `README.md`）、本证据目录。
复验命令：`python3 tools/arch/check_deps.py`；`python3 tests/arch/run_tests.py --workdir <fresh> --out-dir <fresh>`（仅 Python 3.9 标准库，无网络、无 GUI，不修改被测模块/真实工作区）。

## 交付摘要

- `tools/arch/arch-rules.json`：扫描根 `contracts/core/shell/hosts/editors/adapters/workers/tests`；每层第一方导入白名单、全局/层内标准库白名单、禁止外部模块（GUI/网络/数据库/办公引擎）、`allowedExternal` 当前为空、违规码说明、旧代码例外（`mac/ win/ qa/ experiments/` 的原因/责任/退役计划）。
- `tools/arch/check_deps.py`：纯标准库检查器。Python AST 解析 `import/from ... import`（含相对导入解析到具体文件）、JS/TS 静态 `import/export/import()` 语句解析；按层检查白名单；`editors/<a> → editors/<b>` 报 `EDITOR_CROSS_IMPORT`（含绝对/相对/TS）；`core/<a> → core/<b>` 报 `CORE_DOMAIN_IMPORT`；导入旧版目录报 `LEGACY_IMPORT`；未解析相对/第一方导入报 `UNRESOLVED_IMPORT`；非白名单标准库/外部模块分别报 `STDLIB_NOT_WHITELISTED`/`EXTERNAL_FORBIDDEN`/`EXTERNAL_NOT_WHITELISTED`；对解析后的文件导入图执行强连通分量找环并输出具体路径（`IMPORT_CYCLE` + `cycle` 列表）。输出文本与 JSON（退出码 0/1/2），每次列出旧代码例外统计与文件/层计数。
- **导入白名单与循环检查**按 PLAN 第 06/12 节：contracts 仅自身+受限标准库；core 仅 contracts + 本领域（禁止跨核心领域/上层）；editors 仅 contracts + 本编辑器（禁止互引/上层/宿主）；shell 仅 shell + contracts + 纯语言标准库（禁 os/pathlib 等文件序列化与 core/hosts）；hosts 仅 hosts + shell + contracts；adapters/workers 仅 contracts + 自身；tests 可导入各工作台层与测试辅助、禁止旧版和未知外部包。新工作台导入 `mac/win/qa/experiments` 报 `LEGACY_IMPORT`。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时分支/HEAD、check.py、LINK-01 DONE / ARCH-01 TODO、冻结 `contracts/` 56 文件核对、402 个受保护既有文件散列（contracts/core/shell/hosts/tests 旧 + mac/win/qa/experiments）、`tools/arch`+`tests/arch` 起始文件散列、旧版目录存在性 |
| `01-env-and-files.txt` | 平台/Python、`tools/arch/`、`tests/arch/` 文件 SHA-256/字节 |
| `02-check-pass.txt` / `.json` | 真实仓库检查器输出（`ARCH CHECK PASS`、0 违规、90 文件/149 导入/38 解析边、层文件计数、旧代码例外列举） |
| `03-legacy-exceptions.txt` | 旧代码例外表（路径/存在/文件数/Python 数/责任/计划/原因/退役说明）与层文件计数 |
| `04-negative-tests.txt` / `.json` | 边界负测完整输出与结构化结果（20 PASS / 0 FAIL，13 个负测 case 的注入前/清理后结果与样本违规） |
| `05-final-check.txt` | 收尾校验（`check.py --sync`/无参/`--baseline`、git 状态、证据散列、脱敏、受保护文件 0 变化与范围确认） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 关键结果

- **真实仓库通过**：`python3 tools/arch/check_deps.py` 退出 0，`RESULT: ARCH CHECK PASS`，`violations: 0`；扫描 90 文件（Python 28、JS/TS 1）、149 个 import、38 条解析边、无环；层文件计数 contracts=51、core=11、shell=7、hosts=5、tests=16、editors/adapters/workers=0（缺失根列为 `absentRoots`）。
- **旧代码例外可列举**：`mac/`（60 文件）、`win/`（165 文件）、`qa/`（25 文件/14 py）、`experiments/`（64 文件/11 py）均 `exists=true`、`checkedByNewRules=false`，每项含 layer/owner/reason/removal/plannedTask；配置还包含新代码导入旧版即报 `LEGACY_IMPORT` 的规则（负测验证 `core.links import mac` 被拒）。
- **必需负测（编辑器互引 → 失败 → 删除恢复）**：在临时工作区副本加入 `editors/editor_a/panel.py` 与 `editors/editor_b/panel.py` 互引 → 检查器退出码 **1**，输出 `ARCH CHECK FAIL`，`EDITOR_CROSS_IMPORT`×2（`editors.editor_a ↔ editors.editor_b`）+ `IMPORT_CYCLE`×1（循环路径 `editors/editor_a/panel.py -> editors/editor_b/panel.py -> editors/editor_a/panel.py`）；删除反例文件与空目录后重跑退出码 **0**、`RESULT: ARCH CHECK PASS`、0 违规、无残留。
- **其余负测（13 个 case 全部通过，注入后 rc=1、清理后 rc=0）**：单向编辑器互引（EDITOR_CROSS_IMPORT×1）；TS 编辑器双向相对互引（EDITOR_CROSS_IMPORT×2 + IMPORT_CYCLE×1）；`core → shell`、`shell → hosts`、`hosts → core`、`contracts → shell`（LAYER_NOT_WHITELISTED）；`core.links → core.project`（CORE_DOMAIN_IMPORT）；`shell import openpyxl`（EXTERNAL_FORBIDDEN）；`shell import os`（STDLIB_NOT_WHITELISTED）；shell 内双模块循环（IMPORT_CYCLE 含具体路径）；`core import mac`（LEGACY_IMPORT）；tests 未知外部包（EXTERNAL_NOT_WHITELISTED）。
- **不改被测模块**：所有反例只在 `--workdir/workspace` 副本创建/删除；402 个受保护既有文件散列未变；真实仓库在负测前后检查均 0 违规且文件数一致（90）。

## 未验 / 边界

- 仅静态依赖/导入关系检查：不运行应用或测试（CI 接入属 QA-01），不判断科学结论/视觉质量；动态导入（`importlib`/`__import__`/`eval`）不被静态解析；规则扩展（新增层/允许外部包/标准库）需显式更新 `arch-rules.json` 配置并复核；旧版目录只列举不按新层规则检查、未搬迁。
