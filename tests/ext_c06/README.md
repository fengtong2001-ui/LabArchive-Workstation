# tests/ext_c06/ — EXT-C06 Prism 多图布局与 SVG 导出测试入口

仅 Python 3.9 标准库薄入口（无第一方导入）；套件实现位于 `tools/ext_c06/run_ext_c06_tests.py`。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据；预期 `SUMMARY EXT-C06 pass=23 fail=0 contractVersion=1.0.0`。覆盖多图布局/映射、误差线定义与像素坐标、显著性括号、纯矢量 SVG/缩放/确定性、快照撤销错误原子、Unicode/边界与 C06 能力差异/外部未验报告。详细说明见证据 `docs/workstation/evidence/EXT-C06/EXT-C06-build-01/README.md` 与 ADR-18。
