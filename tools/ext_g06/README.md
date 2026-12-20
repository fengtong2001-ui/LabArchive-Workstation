# tools/ext_g06（EXT-G06 图片裁切与表格结构编辑测试套件）

`run_ext_g06_tests.py` 是 EXT-G06 内部无头验收套件（25 断言：B01–B04、I01–I03、C01–C03、T01–T06、S01–S03、R01–R02、U01–U02、K01–K02）。纯 Python 3.9 标准库；只在命令行指定的全新 `--workdir`/`--out-dir` 写入确定性输出；PNG 测试数据由 `zlib`/`struct` 自造，不读外部图片/不调用外部解码器/GUI/PowerPoint/WPS/LibreOffice/Office/网络/外部软件/真实用户文件；不改既有测试/工具断言 ID/计数/行为（28 个既有守卫 runner 中 27 个未改；仅 `tools/ext_g05/run_ext_g05_tests.py` 做 1 处最小透明同步：guard_files 仅统计 G05 自身 prestate 保护路径，保留原 27 计数/断言与 `EXT-G06 guard sync` 标记，原/新散列 457313ee…/92dba43a…；19 个 G04 守卫 `ext_g04_scope` 仍覆盖 2 个 slides 文件；新增 `media.py`/tests/tools）。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g06/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# exit 0；SUMMARY EXT-G06 pass=25 fail=0 contractVersion=1.0.0
# 或直接：python3 tools/ext_g06/run_ext_g06_tests.py --workdir <fresh>/w --out-dir <fresh>/o
```

输出文件：`02-ext-g06-tests.json`（逐断言）与 `03`–`10` 场景 JSON（见 `tests/ext_g06/README.md`）。所有错误响应保留在 U02 语料中逐条校验 PACT 1.0.0 `ErrorResponse` Schema 与原子性（快照/版本/undo-redo/内容/选择/show 态不变）；`export_snapshot` 对含 G06 形状显式抛出 `ValueError` 属有意拒绝（不作 PACT 错误信封）；场景输出不含临时路径或运行时时间戳（`02` 除外 `ranAt`，A/B 去掉后应一致）。
