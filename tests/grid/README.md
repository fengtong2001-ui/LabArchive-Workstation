# tests/grid/ — MOD-A 表格编辑器测试（A01–A03、Q05、格式适配器、STORE-01）

仅使用 Python 3.9 标准库；无 GUI、无网络、无第三方依赖。在全新 `--workdir`（临时夹具/沙盒）与 `--out-dir` 输出下运行，不修改仓库文件或既有夹具。`tests/grid/run_tests.py` 是薄入口，套件实现位于 `tools/grid/run_grid_tests.py`（这样 ARCH-01 既有 copied-workspace 夹具无需改动即可保持 20/0 与 M1 arch 步骤通过）。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/grid/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测：**56 PASS / 0 FAIL**，退出码 0（`SUMMARY MOD-A pass=56 fail=0 contractVersion=1.0.0`）。输出：

- `02-grid-tests.json`：全部断言结果、能力声明（脱敏后进证据）
- `03-a01-selection-edit.json`：选区/编辑/粘贴/撤销/文本 0007
- `04-a02-formula-fill.json`：相对/混合/绝对引用填充、缓存值、本地环
- `05-a03-crossfile.json`：LINK-01 跨文件引用、一次更新、撤销恢复、循环路径与回滚
- `06-q05-samenames.json`：同名工作簿、类型/空单元格、摘要隔离、显式格式降级
- `07-store-draft-commit.json`：STORE-01 草稿/重启恢复/提交/幂等/原件写入关闭

## 覆盖

- **边界 B01–B08**：版本 1.0.0；冻结 `contracts/` 56 文件 0 差异；MOD-A 前 416 个受保护既有文件散列 0 变化；`editors/grid` 与 `adapters/grid_formats` 导入白名单（编辑器不导入 core/shell/hosts/adapters；适配器不导入 editor/core；二者均无 os/pathlib/tempfile/shutil 直接文件访问、无 GUI/网络/办公 SDK 导入或启动 token）；错误码属于冻结集合；公式平移单测（相对/混合/绝对/外部引用）。
- **A01**：双击进入编辑（提交前模型不变）、文本 `0007` 保持 `text`、规范数字/文本标记/日期、Shift 扩选范围（`B2:C4` 边界）、矩形复制粘贴只改目标区域（4 格）且类型/公式平移/缓存正确、空源单元格清理目标矩形、粘贴/编辑/撤销/重做返回 PACT `ApplyResult`/`UndoResult`/`Event` 校验通过、撤销逐字节恢复、空撤销栈与取消编辑。
- **A02**：公式文本 + 缓存值（`=A1*$C$1` → 10）；向下填充保留 `$C$1` 锁定并将相对引用 `A1→A2/A3` 平移（10/20/30）；改输入后缓存重算；混合引用 `$A2+B$1` 向右/向下填充为 `$A2+C$1`/`$A3+B$1`；全相对引用块填充；SUM/AVERAGE/MAX 范围缓存更新；公式空白保留；非法语法/未知函数原子拒绝；本地环（`Sheet!A1 -> Sheet!B1 -> Sheet!A1`）与范围环（`Sheet!A1 -> Sheet!B2 -> Sheet!A1`）返回 `cycle_detected` 路径且不改状态；向上填充越界引用被拒绝无部分写入。
- **A03**：`=SUM([src.xlsx]Raw!B2:B4)` 注册 3 条 LINK-01 reference 边并缓存 8；`pick_external_reference` 从另一窗格选区生成 `=[src.xlsx]Raw!B2`；改源 B4 5→6 后仅目标 D2 更新一次（8→9，`external_update_count` +1，`RunCompleted` 事件 1 次）；再次 refresh 无操作；撤销源恢复 B4=5 且目标 D2 缓存恢复 8（+1）；反向引用构造环被 LINK-01 拒绝并返回具体路径 `asset:dst:Raw!D2 -> asset:src:Raw!B3 -> asset:dst:Raw!D2`，边数/事件/两侧工作簿均回滚不变；未知别名拒绝；节点值与缓存一致。
- **Q05**：在两个不同目录写入同名 `G1.xlsx`（散列不同）；均含文本编号 `0007`、日期 `2026-12-16`、公式 `=B2*2`（缓存 6/10）、空单元格 D5；改 A 的 B2 3→6 后 A 摘要变化、B 摘要逐字段不变且 B 的公式缓存仍 10；A 经 xlsx 往返仍保留 `0007` 文本/日期/公式/缓存/空 D5；原临时文件散列不变。显式降级：`docx/xls/ods/pdf` → `unsupported_format` 且 ErrorResponse 校验通过；损坏 xlsx → `invalid_request`；含宏 zip → `unsupported_capability(macros)`；真实复杂夹具 `fixtures/复制预览.xlsx` → `unsupported_capability` 且夹具散列不变；CSV/TSV 文本往返保留 `0007`；有类型工作簿导出 CSV 显式 `unsupported_capability`。
- **STORE-01（ST01–ST07）**：在沙盒 `ProjectStore` 注册 `grid.workbook.v1` 资产（Asset/Revision 契约校验通过）；`open_from_store` 还原类型；编辑 → `persist_draft` 写 `draft.edit` 日志，原件临时文件散列不变；`resume_from_store` 在新 `ProjectStore` 实例恢复已确认草稿；`commit_to_store` 发布 r2，同幂等键重复返回同一回执且 `idempotentReplay=true`，`attempt_original_write` 返回 `read_only/original_write_disabled` 且校验通过，`ORIGINAL_WRITE_ENABLED=false`；新 store 重开 r2 内容与单元格一致；日志前缀顺序 `project.init, asset.register, session.open, draft.edit, revision.commit` 且目录仅 `original/`、`sandbox/`。

## 边界与未验

- 不启动 GUI/不写仓库文件；临时文件仅在工作区 `--workdir` 内创建（测试夹具副本、STORE-01 沙盒）。测试静态检查只针对 `editors/grid`、`adapters/grid_formats` 实现文件。
- 未验证真实 GUI/输入法/剪贴板系统集成、样式/合并/图表/透视/宏/高级工作簿、完整 OOXML/Office 重开保真、跨进程/网络/并发刷新、性能门槛（PLAN 第 27 节）；跨文件仅一层源→目标同步刷新，详见 `editors/grid/README.md` 与 `adapters/grid_formats/README.md`。
