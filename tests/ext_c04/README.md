# tests/ext_c04/ — EXT-C04 Prism 分组/XY/子列测试入口

仅 Python 3.9 标准库；无 GUI、无网络、无第三方依赖。全新 `--workdir`/`--out-dir` 运行，不修改仓库或旧证据。`tests/ext_c04/run_tests.py` 为薄入口（仅标准库 `os/subprocess/sys/pathlib`，无第一方导入），套件实现位于 `tools/ext_c04/run_ext_c04_tests.py`，保持既有 `tests/prism` 50/0 与 ARCH-01 既有测试夹具不变。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

预期退出 0：`SUMMARY EXT-C04 pass=25 fail=0 contractVersion=1.0.0`。

输出：

- `02-ext-c04-tests.json`：25 条断言结果（含 `ranAt`，A/B 去 `ranAt` 一致）
- `03-c04-grouped.json`：Grouped 建表/映射/子列三态/错误
- `04-c04-xy-replicates.json`：XY 建表/空 X 行语义/映射/三态/错误
- `05-c04-mapping-pairing-reject.json`：映射重建/配对错位拒绝/无引擎调用/原子性
- `06-c04-snapshot-undo-errors.json`：Grouped/XY 快照重开、撤销重做、旧 Column 兼容、错误信封检查汇总
- `07-c04-unicode-boundary-static.json`：Unicode/中文名/行值边界与静态扫描
- `08-c04-capabilities-external.json`：C04 能力差异/profile 与外部未验报告

## 覆盖与边界

- 仅内部无头 `editors/prism` 扩展：Grouped、XY、重复值子列、明确组/子列/XY 映射、配对错位拒绝（不调用 stats 引擎/不产生部分结果/既有状态不变）、快照/撤销/重做、错误信封、PACT ErrorResponse Schema、C04 能力/未验登记。
- 配对算法/统计数值不伪造：对齐只返回映射；`run_analysis(pairing=...)` 对齐返回 `unsupported_operation/paired_statistics_unverified`，错位返回 `validation_failed/paired_alignment_mismatch` 且引擎 0 调用。
- 未验：真实 Prism 桌面分组/XY/子列交互、原生 `.pzfx/.pzf`、GUI/拖拽/输入法/剪贴板/导出、配对统计数值对拍；未启动任何外部桌面软件/GUI，未下载/安装依赖，未读写真实用户数据/工程/配置。
- 受保护旧证据、契约、其他模块、测试夹具与 36 项其他任务定义不变；16 个既有守卫 runner 仅新增 `ext_c04_scope` 豁免（见最终证据 `09-boundary-guard-sync.json` 与 `10-final-check.txt`）。
