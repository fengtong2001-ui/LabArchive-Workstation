# tools/ext_c04/ — EXT-C04 测试套件实现

`run_ext_c04_tests.py` 为 EXT-C04（GAP-01 子卡 `GAP-EXT-prism-C04-macos-arm64`，Prism 分组数据与子列）的 25 断言套件实现，纯 Python 3.9 标准库 + 既有 `editors.prism`/`workers.stats`/`schema_validator` 公开接口；只读 `contracts/`、prestate 与旧证据，不修改仓库证据/任务/夹具；无 GUI/网络/第三方依赖/外部桌面软件，不读取真实用户数据/配置；不写工作目录外文件，场景 JSON 只写入全新 `--out-dir`。

薄入口为 `tests/ext_c04/run_tests.py`（仅标准库、无第一方导入），用法与输出见 `tests/ext_c04/README.md`。扩展实现位于 `editors/prism/layouts.py`（新增：GroupedTable/XYTable、映射、配对校验、C04 能力 profile/外部未验报告）、`editors/prism/session.py`（建表/布局/单元格/配对校验/快照分发 API）、`editors/prism/__init__.py` 与 `editors/prism/README.md`；既有 `table.py`/`graph.py`/`envelope.py` 与 `workers/stats` 未修改。

## 断言分组（25 项）

- **B01–B05**：契约版本；冻结 `contracts/` 56 文件 0 差异；EXT-C04 prestate 1454 受保护旧文件 0 差异、3 个允许既有 editors/prism 文件实际变更、16 个守卫 runner 实际变更、参考夹具 7/契约 56/catalog 104 行与 SHA 不变；editors/prism 仅标准库+同目录、无禁用 token/文件系统导入、薄入口仅标准库；全部记录错误信封 PACT 1.0.0 `ErrorResponse` Schema 合法。
- **G01–G04**：Grouped 创建与稳定 group-/sub- ID/名称/顺序/组→子列映射；value/excluded/empty 三态、排除/恢复/清空/写入；未知组/子列/越界行/非法类型/空单元格错误原子性；重复/空/缺子列/非法 valueType 建表拒绝。
- **X01–X03**：XY 创建、X→Y 映射与行配对查询；空 X 行写 Y 的存储/查询/未配对/拒绝计算/补齐后对齐；XY 三态与未知 series/列/行/类型/布局错误原子性。
- **R01–R02**：从 `table_layout()` 的组/子列/行/配对映射重建每个单元格唯一归属；编辑/撤销/重做下映射与 ID 稳定。
- **P01–P05**：Grouped 对齐配对映射返回；配对子列数不一致拒绝（验证/`run_analysis(pairing=...)`）且 stats 引擎 0 调用、版本/快照/撤销栈/结果不变；索引越界/重复/类型不兼容/缺子列拒绝；XY 行缺失/空/排除/行数不一致/索引越界/重复拒绝、对齐映射与对齐后 `run_analysis(pairing=...)` 返回 `paired_statistics_unverified` 不伪造数值；既有 Column 结果在配对请求被拒时完整保留且不调用引擎。
- **C01–C03**：Grouped/XY 快照重开 exact（含布局映射/状态）与重开后撤销/重做、建表替换撤销/重做；旧 Column 表 `prism.column-table.v1` 快照键集合/形状与独立双样本 t 检验 smoke 保持兼容。
- **U01–U02**：中文/Unicode 组名子列名、单组/多组边界；大行号、文本子列、非法行/值类型/表 ID/未知子列原子错误；声明 valueType 强制（数字列不接受文本/布尔，文本列保留字符串）。
- **A01**：C04 profile/能力差异矩阵 7 项（supported 3 内部无头、unsupported 2、unverified_external 2）与外部未验报告 `verified=false`/全部外部功能 false/不启动真实软件声明。

## 输出（全新 `--out-dir`）

`02-ext-c04-tests.json`（含 `ranAt`，A/B 去 `ranAt` 一致）与 `03-c04-grouped.json`、`04-c04-xy-replicates.json`、`05-c04-mapping-pairing-reject.json`、`06-c04-snapshot-undo-errors.json`、`07-c04-unicode-boundary-static.json`、`08-c04-capabilities-external.json`（场景文件不含时间/临时路径，A/B 逐字节一致）。证据 `09-boundary-guard-sync.json` 与 `10-final-check.txt` 由最终检查脚本生成。
