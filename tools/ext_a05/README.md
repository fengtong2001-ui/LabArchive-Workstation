# tools/ext_a05/ — EXT-A05 测试实现（仅标准库）

`run_ext_a05_tests.py` 为纯 Python 标准库测试实现（无第三方/无 GUI/无真实打印设备/无网络/无外部桌面软件，不读写真实用户工作簿或配置），只写入参数指定的全新临时 `--workdir`/`--out-dir`。

## 运行

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a05/run_tests.py \
  --workdir "$TMP/work" --out-dir "$TMP/out"
```

预期：`SUMMARY EXT-A05 pass=23 fail=0 contractVersion=1.0.0`，退出 0；输出 `02-ext-a05-tests.json` 与 03–09 场景 JSON。断言分组：B01–B05 边界/契约/守卫/静态/Schema；S01–S02 边框；F01–F03 数值格式与公式缓存显示；Z01–Z02 冻结窗格；P01–P04 打印区域/页面设置/分页符/分页计划；R01–R02 快照重开与撤销重做；U01–U02 既有功能兼容/Unicode/大范围；A01–A02 能力/外部未验；E01 错误审计。证据见 `docs/workstation/evidence/EXT-A05/EXT-A05-build-01/`。
