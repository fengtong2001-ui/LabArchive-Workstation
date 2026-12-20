# tests/ext_a04/ — EXT-A04 Excel 筛选与多列排序测试入口

`tests/ext_a04/run_tests.py` 为仅标准库薄入口（不导入第一方模块）；实际套件位于 `tools/ext_a04/run_ext_a04_tests.py`（20 断言：B01–B04、F01–F04、S01–S05、C01–C05、U01、A01）。纯 Python 3.9 标准库 + 既有表格/链接/存储/格式适配层；无 GUI、无网络、无下载/安装/第三方依赖、不启动任何外部桌面软件、不读写真实工作簿/配置；合成工作簿、STORE 沙盒与临时夹具只在全新 `--workdir` 生成；场景 JSON 只写入全新 `--out-dir`。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY EXT-A04 pass=20 fail=0 contractVersion=1.0.0
```

输出：
- `02-ext-a04-tests.json`：20 条断言结果；
- `03-a04-filter.json`：筛选隐藏/可见查询/类型操作符/清除恢复/错误原子性场景；
- `04-a04-multisort-identity-formula.json`：隐藏部分行后多列稳定排序、整行身份与 0007/日期/布尔/公式跟随、公式平移/重算/绝对引用/错误回滚、外部引用保持与自动刷新；
- `05-a04-filter-sort-clear-snapshot-errors.json`：筛选+排序+清除策略、快照与 STORE 草稿重开、撤销/重做链、排序后编辑交互、非法筛选/排序错误信封；
- `06-a04-unicode-boundary-static.json`：Unicode/casefold/0007/日期/空值/多字母列/混合类型排序边界、旧快照兼容、xlsx 适配器兼容、静态边界；
- `07-a04-capabilities-external.json`：A04 能力差异（supported=4/limited_degradation=1/unsupported=1/unverified_external=1）与未启动真实 Excel/WPS 的外部未验报告。

## 覆盖（20 条断言）

- **B01–B04**：契约 1.0.0 与冻结 contracts 56 文件 0 差异；EXT-A04 prestate 1423 受保护旧文件/参考夹具 7/catalog 0 变化（另记录 `allowedScopeOriginalHashes` 3 个允许修改的 editors/grid 原稿散列与 `authorizedRegressionGuardOriginalHashes` 13 个既有回归套件 B03 保护检查 runner 原稿散列）；`editors/grid` 仅标准库+同目录导入、无文件系统/GUI/网络/第三方 token，薄入口仅标准库，README 齐备，`adapters/grid_formats` 未破坏；21 类非法筛选/排序与 5 类查询错误均 PACT 1.0.0 `ErrorResponse` Schema 合法且无部分修改/不烧状态；旧无 `rowIdentities/viewState` 的 `grid.workbook.v1` 快照保持原顶层形状可读且仅在扩展操作后追加可选键。
- **F01–F04**：`apply_filter` 隐藏部分行不删底层行/值/公式/行身份，可见/隐藏行查询精确，ApplyResult Schema 合法；16 个操作符/类型语义用例（文本 `0007` 不转数字、数值/日期/布尔/公式缓存、contains/in/not_in/is_empty/not_empty、空值语义）；`clear_filter` 恢复全部原行/公式/行身份与 ApplyResult Schema，重复清除 `noChange=True/cleared=False`；激活筛选后再发非法筛选保持既有筛选/快照/revision 不变。
- **S01–S05**：筛选隐藏 2 行后按 C desc + A asc 两列排序，可见行占据原可见槽位、隐藏槽位与内容逐字段不变、`beforeRowIds/afterRowIds/rowMapping/visibleRowMapping` 精确；整行记录（文本 `0007`、日期、数字、布尔、公式文本+缓存）随 `rowId` 移动无拆行/无丢失；多趟稳定 tie-break（相等键保留排序前物理顺序）、空值 asc/desc 均最后、重复排序无丢失；公式相对行引用按 `toRow-fromRow` 平移、`$` 绝对引用不变、隐藏行公式重算、绝对行引用物理语义变化，非法平移（`A1→A0`）返回 `invalid_ref` 且快照/revision/undo 栈不变；真实 `LinkEngine` + `GridLinkHub` 外部引用（绝对范围保持、相对引用随行平移并重连、改源自动各更新一次、再次 refresh `up_to_date` 不重复更新）。
- **C01–C05**：筛选+排序+清除完整流程（清除后可见行保留已排序物理槽位、原隐藏行留在原槽位，全部 6 行可见无丢失/无重复、公式缓存正确、sort/lastSort 保留）；筛选+排序快照重开 exact 相等（rowIdentities/viewState/filter/lastSort/查询一致）并经既有 `ProjectStore` `persist_draft`/`resume_from_store` 保留视图状态且 `originalWriteEnabled=false`；filter→sort→clear 后 undo 三次逐个恢复 exact 快照再 redo 三次逐个重放，ApplyResult/UndoResult Schema 全部合法；排序后编辑可见行公式重算、筛选与 lastSort 保留、undo 编辑恢复且视图状态不变；能力差异 profile/7 项 4-1-1-1 与外部未验（未启动 Excel/WPS/GUI、不读写真实工作簿/配置）。
- **U01/A01**：中文/大小写 casefold/文本 `0007`/日期排序/空值/多字母列 `AA`/混合类型确定顺序（number<date<text<boolean<error<empty）；带 `rowIdentities/viewState` 的排序快照经既有 xlsx 适配器导出/重开后恢复物理排序后的整行值/公式缓存/日期/布尔。

## 未验/边界

- 真实 Microsoft Excel/WPS 筛选排序行为对拍、GUI/快捷键/筛选下拉/打印/录屏、多条件自动筛选/命名表/按颜色或自定义列表/自然排序未验/未实现；A04 仅内部无头范围，未启动任何外部桌面软件、未读写真实工作簿/配置。
- 既有 `tests/grid` 的 56 条断言、`tools/grid`、`contracts/`、`core/`、`shell/`、`hosts/`、其他模块、`demo/`、`catalog.tsv`、`tasks.json` 其他 34 项任务定义/依赖/状态均未修改；既有 A01–A03/Q05 行为、快照兼容与全部回归保持通过。因 EXT-A04 授权修改 `editors/grid/existing` 3 文件，按 FIX-DOCVER-01 先例仅更新 13 个既有回归套件 runner 的 B03 跨任务 prestate 保护检查（豁免 EXT-A04 授权范围含这些 runner，要求 3 个 editors/grid 文件确已变更，其余受保护文件逐一散列比对；不改任何行为断言/旧证据），13 套件仍保持原断言计数全过；`tests/grid` 自身 B03 不含 editors/grid 旧文件故 56/0 未改。
