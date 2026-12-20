# tools/ext_g05（EXT-G05 放映、演讲者视图与备注隔离测试套件）

`run_ext_g05_tests.py` 是 EXT-G05 内部无头验收套件（22 断言：B01–B04、S01–S03、N01–N02、A01–A02、P01–P02、E01–E02、R01–R02、U01–U02、K01–K02）。纯 Python 3.9 标准库；只在命令行指定的全新 `--workdir`/`--out-dir` 写入确定性输出；无 GUI/PowerPoint/WPS/LibreOffice/双屏/网络/外部软件/真实用户文件；不改既有测试/工具断言与计数、不改任何守卫 runner（G05 仅改 2 个仍被既有 19 守卫 `ext_g04_scope` 覆盖的 slides 文件并新增 `show.py`/tests/tools）。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g05/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# exit 0；SUMMARY EXT-G05 pass=22 fail=0 contractVersion=1.0.0
# 或直接：python3 tools/ext_g05/run_ext_g05_tests.py --workdir <fresh>/w --out-dir <fresh>/o
```

输出文件：`02-ext-g05-tests.json`（逐断言）与 `03`–`10` 场景 JSON（见 `tests/ext_g05/README.md`）。所有错误响应保留在 U02 语料中逐条校验 PACT 1.0.0 `ErrorResponse` Schema 与原子性（快照/版本/撤销/选择/放映态不变）；场景输出不含临时路径或运行时时间戳（`02` 除外 `ranAt`，A/B 去掉后应一致）。
