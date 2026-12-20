# tools/ext_a04/ — EXT-A04 测试套件实现

`run_ext_a04_tests.py` 为 EXT-A04（GAP-01 子卡 `GAP-EXT-excel-A04-macos-arm64`，Excel A04 筛选排序）的 20 断言套件实现，纯标准库 + 既有 `editors.grid`/`core.links`/`core.project`/`adapters.grid_formats` 公开接口；只读 `contracts/` 与 prestate，不修改仓库证据/任务/夹具；合成工作簿、STORE 沙盒与临时夹具只写入全新 `--workdir`，场景输出只写入全新 `--out-dir`；无 GUI/网络/第三方/外部桌面软件，不读取真实工作簿/配置。

薄入口为 `tests/ext_a04/run_tests.py`（仅标准库无第一方导入），用法与输出见 `tests/ext_a04/README.md`。实际扩展实现位于 `editors/grid/views.py`（筛选/排序校验与类型语义、稳定排序键、能力差异/外部未验报告）、`editors/grid/workbook.py`（可选 `rowIdentities`/`viewState` 快照状态与旧快照兼容）与 `editors/grid/editor.py`（`apply_filter/clear_filter/get_filter/sort_rows/visible_row_ids/hidden_row_ids/row_identity_map/row_records`、公式平移/重算与 PACT 事务信封）。
