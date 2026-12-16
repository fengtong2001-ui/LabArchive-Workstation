# MOD-A-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-A Excel 表格（M2，前置 QA-01 DONE；接手时 `current=MOD-A`，prior state QA-01 DONE/current MOD-A）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-A-build-01）
- 范围：新增 `editors/`（`editors/grid/` 表格模型/公式/会话/跨文件 hub）、`adapters/`（`adapters/grid_formats/` 纯标准库表格格式适配器）、`tests/grid/`（薄测试入口与 README）、`tools/grid/run_grid_tests.py`（测试套件实现）与本证据目录 `docs/workstation/evidence/MOD-A/MOD-A-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有各套 tests（`tests/contracts|shell|store|links|arch|m1`）、`tools/arch/`、正式应用源码、旧证据、旧 `.github` 工作流、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/安装依赖，未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. QA-01 独立复核通过：先把 `tasks.json` 的 QA-01 置 DONE（reviewer 照抄「肥鱼独立复跑 tests/m1/run_m1.py：新 workdir/out-dir exit 0，6/6 steps、215 断言；tests/m1/self_test.py exit 0，7 PASS / 0 FAIL；失败定位与环境不可用分离核对通过」），保留 10 项证据；`current` 改 MOD-A；`check.py --sync` 通过。
2. 记录 `00-pre-state.json`：分支/HEAD、check.py、QA-01 DONE / MOD-A TODO、冻结 `contracts/` 56 文件 0 差异、416 个受保护既有文件散列、fixtures 三件套散列、`editors/`、`adapters/`、`tests/grid/` 不存在；再设 MOD-A ACTIVE（owner 我，工单 MOD-A-build-01）。
3. 读 MOD-A 卡（scope「editors/grid、表格适配器」；accept「A01–A03 内部可用，Q05 通过，未支持格式显式降级」；resume「从选区、公式、跨窗引用开始」）、PLAN 第 06/07/08/09/10/11/12/15/27/28/29/30/31 节、PACT-01 `contracts/` 1.0.0（Schema/ports/errors/示例）、STORE-01 `core/project/`、LINK-01 `core/links/`、SHELL-01 接缝、ARCH-01 `tools/arch/arch-rules.json` 与既有各套 tests 的入口/断言/输出格式。
4. 架构遵守 ARCH 层规则：`editors/grid/` 只导入标准库白名单 + 同目录（不导入 core/shell/hosts/adapters/workers）；`adapters/grid_formats/` 只导入标准库白名单 + 同目录（不导入 editor/core）；跨模块通过注入端口（`GridLinkHub` 接收 LINK-01 兼容对象、`GridSession` 接收 STORE-01 兼容对象）与 PACT 兼容信封/结构交互。不新增第三方引擎依赖，`allowedExternal` 保持为空；格式适配使用纯标准库 zipfile+re+csv 的显式有限子集；工件说明限制而不是绕过检查。
5. 测试放置：套件实现放在 `tools/grid/run_grid_tests.py`，`tests/grid/run_tests.py` 作为仅标准库的薄入口（subprocess 调用）。原因：ARCH-01 已复核的 `tests/arch/run_tests.py` 在临时工作区副本中只复制 `contracts/core/shell/hosts/tests`，若 `tests/grid` 静态导入新建的 `editors/adapters` 会让 `tests/arch` W01 副本出现 UNRESOLVED_IMPORT；按“不改既有 tests 断言与行为”的边界不修改 `tests/arch`，改用 `tests/arch`→`tools/arch` 同样的入口分层，使 `tests/arch` 仍 20/0、M1 arch 步骤 0 违规。

## 2. 实现内容

- **`editors/grid/`**：
  - `envelope.py`：PACT 1.0.0 兼容 `ok`/`error_response`、canonical JSON/SHA-256（本地封装，不改 contracts）。
  - `address.py`：A1 单元格/范围解析、`$` 绝对/混合/相对引用解析与平移、边界检查（列 ≤16384、行 ≤1048576）、范围展开/格式化。
  - `formula.py`：tokenizer + 递归下降解析器（无 eval）；支持数字/字符串/布尔、单元格与 `A1:B2` 范围、外部引用 `[alias]Sheet!A1[:B2]`、`+ - * / ^ &` 与比较、括号、函数 SUM/AVERAGE/MIN/MAX/COUNT/IF/ABS/ROUND/AND/OR/NOT；`translate_formula` 保留空白与 `$` 锁定；文本字符串在数值运算中不转换（返回 `#VALUE!`）；未知函数/语法错误抛出明确错误码。
  - `workbook.py`：`Workbook` 带类型单元格记录（`text/number/boolean/date/formulaText/null`，公式带 `cachedValue/cachedType`）；`recalculate` 全公式重算、依赖 CSV/范围 DFS 环检测返回具体路径 `Sheet!A1 -> ...`；`compute_formula_cell` 单公式重算；外部依赖收集；`summary()` 确定性 SHA-256 摘要与单元格清单；空单元格不存记录（空 D5 可验证）。
  - `hub.py`：`GridLinkHub` 管理 `alias -> assetId`、节点 ID `assetId:Sheet!Addr`、目标公式的外部引用边；通过 injected LINK-01 端口 `add_node/node_state/add_link/remove_link/write/begin_recompute/submit_result` 建边/同步源节点/刷新过期目标节点；一次源修改对受影响目标只 `begin_recompute+submit_result` 一次；目标公式变化时重建边，失败（环）回滚新边并恢复旧边；派生结果通过 `apply_derived_result` 路径更新目标节点。
  - `editor.py`：`GridSession` — 选区/Shift 扩展；双击编辑会话（begin/update/commit/cancel，提交前不改模型）；`edit_cell` 类型推断（规范数字→number，`0007`/前导零/`'` 前缀→text，`=`→formulaText，日期显式 date）；`set_cell_value` 显式类型；矩形复制/粘贴（目标矩形内外验证、类型保留、公式平移、空源清除目标矩形、撤销恢复）；`fill_range` 上下左右填充；撤销/重做栈与 PACT `ApplyResult`/`UndoResult`/`ErrorResponse`/`Event` 形状（单格 `sheet.cell` / 多格 `sheet.range` selector，事件单调 seq）；`pick_external_reference` 从另一窗格选区生成 `=[alias]Sheet!A1[:B2]`；`apply_external_cache` 记录外部更新次数/日志；STORE 端口 `open_from_store`/`resume_from_store`/`persist_draft`/`commit_to_store`（JSON 快照 setText、幂等回执缓存、原件写入不触碰）。
- **`adapters/grid_formats/`**：
  - `envelope.py` 本地 PACT 信封；`xlsx_subset.py` 纯 stdlib 简化 OOXML 读写：允许部件 `[Content_Types].xml`、rels、workbook、worksheets/sheet*.xml、可选 sharedStrings；内联/共享字符串、数字、布尔、ISO 日期、普通公式 + 缓存值；写出确定性 ZIP（固定 ZipInfo 时间戳，按行列排序）；显式拒绝宏/样式/绘图/合并/条件格式/数据验证/筛选/共享或数组公式/未知部件/未知类型 → `unsupported_capability`；zip 损坏/不安全路径/缺部件 → `invalid_request`/`validation_failed`；从不写磁盘。
  - `delimited.py`：UTF-8 CSV/TSV 读写；读全部文本（保留 `0007`），写仅允许单 sheet 纯文本/null，含类型/公式/多表 → `unsupported_capability`。
  - `__init__.py`：`capabilities()`、`open_bytes(data, fmt)`、`serialize_snapshot(snapshot, fmt)`；未知/不支持格式（docx/xls/ods/pdf 等）返回 `unsupported_format`（带 supported 列表与 PACT ErrorResponse 形状）；operations 仅 bytes↔snapshot，不持有跨模块状态。
  - `README.md` 限制说明。
- **`tests/grid/` + `tools/grid/`**：
  - `tools/grid/run_grid_tests.py`（881 行）：56 断言，分组 B01–B08、A01_01–12、A02_01–11、A03_01–08、Q05_01–10、ST01–ST07；用冻结 `tests/contracts/schema_validator.py` 校验 `ApplyResult`/`UndoResult`/`ErrorResponse`/`Event`/`Asset`/`Revision`；输出 02-grid-tests.json + 场景 JSON 到 out-dir；临时文件只写 `--workdir` 下（夹具副本、Store sandbox）。
  - `tests/grid/run_tests.py` 薄入口；`tests/grid/README.md` 覆盖说明。

## 3. 自测失败与修正

1. 首次冒烟 `apply_external_cache` 访问 `self.workbook.cells`（不存在），应为 `self.workbook.sheets`；修正后跨文件缓存更新通过。未放宽断言。
2. `A01_02`/`A01_12`：最初 `=A1+1` 对文本 `"0007"` 做了 float 强转得到 8；为严格满足“文本编号 0007 不转数字”，`formula._to_number` 不再强转非空字符串（返回 `#VALUE!`）；文本单元格仍保持原值，测试改为断言缓存错误 `#VALUE!` 且单元格不变。
3. `A01_09`/`A02_01` 等 PACT Schema 校验失败：`changedRange.selector` 单格用了 `sheet.range`（Schema 要求 `range` 含冒号，shape `A1` 不匹配）；改为单格用 `sheet.cell`、多格用 `sheet.range` 后 `ApplyResult`/`Event` 校验通过。
4. `A02_11` 向上填充越界测试先返回 `invalid_request`（垂直填充判定仅检查 `tr1>sr1`，漏了向上扩展 `tr0<sr0`）；修正 fill_range 方向判断后正确进入平移并因越界返回 `invalid_ref`，快照无部分写入。
5. STORE 集成首版把“恢复已确认草稿”误当作新 `open_session`（STORE-01 新会话从当前修订初始化，草稿属于原会话）；新增 `GridSession.resume_from_store(store, store_session_id)` 用 `session_info` 恢复原会话草稿与 baseRev，测试在全新 `ProjectStore` 实例上验证 `draft.edit` 重放恢复。并给 `commit_to_store` 增加最近提交回执缓存使同幂等键重复提交返回 `idempotentReplay=true`（同时底层 smoke 验证 STORE 幂等键语义）。
6. 适配器 `_unescape` 初稿写法过度复杂且实体替换顺序有风险；改为单遍正则实体解码（含 `&amp;`/`&lt;`/`&gt;`/`&quot;`/`&apos;` 与数字实体）；测试验证含逗号/空格/引号/制表符文本的 CSV/TSV 与 xlsx 往返。
7. M1 回归首次发现 `arch` 步骤 15 个失败：`tests/grid` 位于 `tests/` 并被静态扫描，其顶层导入 `editors/adapters` 在 ARCH-01 仅复制 `contracts/core/shell/hosts/tests` 的临时工作区里变成 `UNRESOLVED_IMPORT`（W01/W02 及后续负测清理后比较受连带失败）。按不改既有 `tests/arch` 断言/行为的边界，将套件实现移到 `tools/grid/run_grid_tests.py`，`tests/grid/run_tests.py` 改为仅标准库薄入口（同 tests/arch→tools/arch 模式）；重跑 `tests/arch` 20 PASS / 0 FAIL、M1 6/6 PASS / 215 断言、真实仓库 arch 0 违规。
8. 证据脱敏检查：测试输出/证据 JSON 首次复制可能含临时路径；按解析后 JSON/文本递归把仓库根替换为 `<REPO>`、临时目录替换为 `<TMP>`、用户主目录替换为 `<HOME>`；grep 校验干净。
9. 测试入口搬迁误触文件覆盖（并发 `mv` 与 `write`）由 M1 临时工作区副本恢复原 881 行套件后重新落地，重跑 56/0 与 M1 6/6 通过。

## 4. 最终验证结果

（详见 `09-final-check.txt`；以下为最终复跑记录）
- `python3 tests/grid/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`SUMMARY MOD-A pass=56 fail=0 contractVersion=1.0.0`；A01/A02/A03/Q05/STORE/B 全部通过。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`（arch 20/0、contracts 97/0、shell 46/0、store 27/0、links 25/0；QA M1 配置未改）。
- `python3 tools/arch/check_deps.py`：退出 0，`RESULT: ARCH CHECK PASS`，0 违规；113 文件（python 46、js/ts 1）、227 imports、61 解析边、无环；层计数 adapters=6、contracts=51、core=11、editors=9、hosts=5、shell=7、tests=24、workers=0（absentRoots: workers）；旧代码例外 4 项完整列举。
- 冻结 `contracts/` 56 文件 0 差异；MOD-A 前 416 个受保护既有文件散列 0 变化；`check.py --sync`、无参数 `check.py`、`--baseline` 均退出 0（`OK 33 tasks, 104 cases, current MOD-A`、`BASELINE MATCH 122`）。
- 未提交/推送；git index 空；无 `__pycache__` 残留；证据 13 文件脱敏干净。

## 5. 未验与边界

- 无 GUI/窗口/真实输入法/系统剪贴板/渲染；A01–A03 为内部可用无头模型/命令/测试组合，不宣称真实 WYSIWYG 或全量 Excel 还原；未交付录屏/三档窗口截图（内部模型无 UI，PLAN 第 10 节 UI 验收留待后续真实编辑器/宿主卡）。
- 公式仅子集；无数组公式/跨本地表引用/样式/合并/筛选/排序/图表/透视/宏/外部连接；未跑 PLAN 第 27 节性能/资源门槛与大规模表。
- xlsx 子集未经真实 Excel/WPS 重开验证；复杂夹具显式拒绝；未实现样式/图表/图片保真；CSV/TSV 仅文本。
- STORE-01 层仅存 JSON 工作簿快照（非二进制 xlsx 原件写入）；IO-01 原件写入仍关闭；未跨进程并发/长时间崩溃恢复演练（STORE-01 自身已由既有测试覆盖）。
- 跨文件引用仅一层源→目标同步刷新，无异步队列/取消/多级链式；目标缓存外部更新不进入其本地撤销栈。

## 6. 交接与回退

- `tasks.json`：MOD-A 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-A-build-01，2026-12-16）」），登记 13 项证据；`current` 保持 MOD-A；未置 DONE。
- 下一步：独立复核按本目录 README 在新临时目录跑 `tests/grid/run_tests.py`（预期 56/0 exit 0）、`tests/m1/run_m1.py`（预期 6/6 215 断言 exit 0）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 02–08 与 09-final-check、冻结契约/受保护文件未变；通过后置 DONE，再按依赖选择下一张（IO-01/MOD-C/MOD-F 可推进，STAB-01 留 backlog）。
- 回退：删除新增 `editors/`、`adapters/`、`tests/grid/`、`tools/grid/` 与 `docs/workstation/evidence/MOD-A/MOD-A-build-01/`；把 MOD-A 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有契约/核心/测试/旧证据未改，回退后 M1 既有 6 步仍可运行。
