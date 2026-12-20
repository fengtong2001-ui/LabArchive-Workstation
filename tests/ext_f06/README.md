# tests/ext_f06/ — EXT-F06 Word 引文、图注、目录与交叉引用测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_f06/run_ext_f06_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-F06 pass=27 fail=0 contractVersion=1.0.0`。覆盖块移动与图注/表注/书签/节归属同步、引文条目/numeric 与 author-year 引文/参考文献表、图/表/标题/页码交叉引用与失效标记、多级自动 TOC 与节感知页码、可选 `documentRefs` 快照/严格校验/撤销、Unicode/边界错误与 F04/F05/字段共存、F06 能力差异/外部未验报告与旧快照/DOCX 兼容。详细说明见证据 `docs/workstation/evidence/EXT-F06/EXT-F06-build-01/README.md` 与 ADR-24。
