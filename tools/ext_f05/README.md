# tools/ext_f05/ — EXT-F05 测试套件实现

`run_ext_f05_tests.py` 为纯标准库 + 公开无头 `editors/document` API 的 27 断言套件（B01–B05、C01–C04、R01–R03、T01–T04、A01–A03、S01–S03、U01–U03、K01–K02），输出 `02-ext-f05-tests.json` 与场景 `03`–`10` JSON 到全新 `--out-dir`；不修改仓库、旧证据、业务数据，不启动 GUI/Word/WPS/外部桌面软件或读写真实文档/配置。预期 `SUMMARY EXT-F05 pass=27 fail=0 contractVersion=1.0.0`。说明见 `tests/ext_f05/README.md`、证据 README 与 ADR-23。
