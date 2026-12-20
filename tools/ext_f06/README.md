# tools/ext_f06/ — EXT-F06 测试套件实现

`run_ext_f06_tests.py` 为纯标准库 + 公开无头 `editors/document` API 的 27 断言套件（B01–B05、M01–M03、C01–C04、X01–X04、T01–T03、S01–S04、U01–U02、A01–A02），输出 `02-ext-f06-tests.json` 与场景 `03`–`10` JSON 到全新 `--out-dir`；不修改仓库、旧证据、业务数据，不启动 GUI/Word/WPS/外部桌面软件或读写真实文档/配置。预期 `SUMMARY EXT-F06 pass=27 fail=0 contractVersion=1.0.0`。说明见 `tests/ext_f06/README.md`、证据 README 与 ADR-24。
