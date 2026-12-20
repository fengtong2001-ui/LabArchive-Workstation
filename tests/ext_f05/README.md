# tests/ext_f05/ — EXT-F05 Word 批注回复、作者范围与修订接受拒绝测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_f05/run_ext_f05_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-F05 pass=27 fail=0 contractVersion=1.0.0`。覆盖精确单段范围批注/作者/Unicode、批注回复线程与隔离、修订追踪插入/删除/替换、接受/拒绝/全部与接受再撤销/重做、可选审阅快照重开/旧形状兼容/严格校验、删除块 orphan、与 F04 分节/字段共存、边界错误与 F05 能力差异/外部未验报告，以及旧 comments/DOCX 兼容。详细说明见证据 `docs/workstation/evidence/EXT-F05/EXT-F05-build-01/README.md` 与 ADR-23。
