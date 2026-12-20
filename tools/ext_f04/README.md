# tools/ext_f04/ — EXT-F04 测试套件实现

`run_ext_f04_tests.py` 为纯标准库 + 公开无头 `editors/document` API 的 26 断言套件（B01–B05、S01–S04、H01–H03、N01–N03、L01–L03、R01–R03、U01–U03、A01–A02），输出 `02-ext-f04-tests.json` 与场景 `03`–`09` JSON 到全新 `--out-dir`；不修改仓库、旧证据、业务数据，不启动 GUI/Word/WPS/外部桌面软件或读写真实文档/配置。预期 `SUMMARY EXT-F04 pass=26 fail=0 contractVersion=1.0.0`。说明见 `tests/ext_f04/README.md`、证据 README 与 ADR-22。
