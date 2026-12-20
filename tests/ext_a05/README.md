# tests/ext_a05/ — EXT-A05 Excel 样式、冻结窗格与分页打印测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_a05/run_ext_a05_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-A05 pass=23 fail=0 contractVersion=1.0.0`。覆盖边框/独立边/清除/查询、有限数值格式矩阵与公式缓存显示、冻结窗格组合/边界/只读、打印区域/页面设置/分页符/确定性分页计划、快照重开/旧形状兼容/撤销重做/错误 PACT Schema/原子性、Unicode 与大范围边界、A05 能力差异/外部未验与 prestate/守卫边界。详细说明见证据 `docs/workstation/evidence/EXT-A05/EXT-A05-build-01/README.md` 与 ADR-21。
