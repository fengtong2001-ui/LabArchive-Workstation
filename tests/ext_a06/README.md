# tests/ext_a06/ — EXT-A06 Excel 透视表与关联图表测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_a06/run_ext_a06_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-A06 pass=23 fail=0 contractVersion=1.0.0`。覆盖按组汇总（多键 sum/count/总计/类型标签）、图表系列引用一致、追加样本 stale→显式刷新、快照可选键/撤销/错误原子、Unicode/边界与 A06 能力/外部未验报告。详细说明见证据 `docs/workstation/evidence/EXT-A06/EXT-A06-build-01/README.md` 与 ADR-19。
