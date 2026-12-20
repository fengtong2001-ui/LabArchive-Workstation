# tests/ext_c05/ — EXT-C05 Prism 方差分析与多重比较测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_c05/run_ext_c05_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-C05 pass=24 fail=0 contractVersion=1.0.0`。覆盖单因素/平衡双因素固定样本方差分析（SS/df/MS/F/p/eta²/partial eta²、t 检验 F=t² 基准、F/t 分布临界与单调性）、C04 Grouped 读取与跳过诊断、Bonferroni/Holm 多重比较（比较族/调整 p/rank/并列/拒绝规则/子集）、错误 PACT Schema/原子性、Unicode 边界、C05 能力差异与外部未验报告、prestate/守卫边界。详细说明见证据 `docs/workstation/evidence/EXT-C05/EXT-C05-build-01/README.md` 与 ADR-20。
