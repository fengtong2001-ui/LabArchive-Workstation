# tools/ext_g04（EXT-G04 演示文稿主题、母版、版式与占位符测试套件）

`run_ext_g04_tests.py` 是 EXT-G04 内部无头验收套件（26 断言：B01–B04、T01–T03、M01–M03、L01–L03、P01–P03、R01–R02、S01–S04、U01–U02、A01–A02）。纯 Python 3.9 标准库；只在命令行指定的全新 `--workdir`/`--out-dir` 写入确定性输出；无 GUI/Office/网络/外部软件/真实用户文件；旧测试/守卫 runner 的断言 ID、数量与逻辑保持不变（19 个守卫仅加最小透明 `ext_g04_scope` 段）。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g04/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# exit 0；SUMMARY EXT-G04 pass=26 fail=0 contractVersion=1.0.0
# 或直接：python3 tools/ext_g04/run_ext_g04_tests.py --workdir <fresh>/w --out-dir <fresh>/o
```

输出文件：`02-ext-g04-tests.json`（逐断言）与 `03`–`10` 场景 JSON（见 `tests/ext_g04/README.md`）。所有错误响应保留在 U02 语料中逐条校验 PACT 1.0.0 `ErrorResponse` Schema 与原子性；场景输出不含临时路径或运行时时间戳（`02` 除外 `ranAt`，A/B 去掉后应一致）。
