# tests/ext_f04/ — EXT-F04 Word 分节、页眉页脚、页码与横向页面测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_f04/run_ext_f04_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-F04 pass=26 fail=0 contractVersion=1.0.0`。覆盖分节/分节符、每节页眉页脚与占位符、页码重启/接续、横向页面节感知分页与表格切分、快照可选 `sections` 键/旧形状兼容/重开一致、严格快照校验、Unicode/边界错误与原子性、既有字段/书签/批注兼容、F04 能力差异/外部未验报告与 DOCX 适配器旧行为。详细说明见证据 `docs/workstation/evidence/EXT-F04/EXT-F04-build-01/README.md` 与 ADR-22。
