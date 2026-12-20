# tools/ext_c05/ — EXT-C05 测试实现（仅标准库）

`run_ext_c05_tests.py` 为纯 Python 标准库测试实现（无第三方/无 GUI/无网络/无外部桌面软件，不读写真实用户数据），只写入参数指定的全新临时 `--workdir`/`--out-dir`。

## 运行

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py \
  --workdir "$TMP/work" --out-dir "$TMP/out"
```

预期：`SUMMARY EXT-C05 pass=24 fail=0 contractVersion=1.0.0`，退出 0；输出 `02-ext-c05-tests.json` 与 03–09 场景 JSON。断言分组：B01–B05 边界/契约/守卫/静态/Schema；O01–O05 单因素；T01–T04 双因素；M01–M04 多重比较；I01 分组源/不支持类型/旧快照；E01 错误审计；U01–U02 Unicode 与边界；A01–A02 能力/外部未验。证据见 `docs/workstation/evidence/EXT-C05/EXT-C05-build-01/`。
