# tests/wps（MOD-B WPS 配置与差异适配器测试入口）

薄入口 `tests/wps/run_tests.py` 只调用 `tools/wps/run_wps_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区夹具通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/Office/WPS/LibreOffice/Java 进程；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录，不读取/修改用户 WPS 配置或真实实验数据。

## 运行

```sh
cd <仓库根>
python3 tests/wps/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out
# 预期：exit 0；SUMMARY MOD-B pass=44 fail=0 contractVersion=1.0.0
```

`--workdir`、`--out-dir` 必须不存在或为空目录。输出：
- `02-wps-tests.json`：全部断言结果与摘要；
- `03-b01-multi-component-tabs.json`、`04-b02-sheet-habits.json`、`05-b03-word-editing-ime.json`、`06-config-capability-diff.json`、`07-external-wps-reopen-unverified.json`：场景明细（供证据归档与复核比对）。

## 覆盖（44 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B09 | 边界/静态 | PACT 1.0.0；冻结 contracts 56 文件 0 差异；MOD-B prestate 1168 个受保护旧文件 0 变化；6 个参考夹具/REF 散列 0 变化；`adapters/wps_config` 纯标准库/无文件系统/无 `editors/shell/core/adapters` 导入、无禁用 token；无 GUI/Office/WPS 主进程；git index 空；7 类错误响应 Schema 合法；适配器类仅持有 8 个配置状态属性且不访问会话私有属性/无文档存储 |
| C01–C06 | 配置/差异声明 | 3 组件/18 profile/65 命令/33 能力引用自检通过；能力差异按状态统计（13 supported、4 limited_degradation、10 unsupported、3 wps_specific、3 unverified_external）与路由声明（MOD-F/A/G、SHELL、WPS adapter）；快捷键解析（Mod+S/Ctrl+Tab、Alt+=、Mod+M）、与 SHELL 默认键冲突仅 `word Mod+B ↔ panel.toggle`、自定义快捷键不改 keymap；工具区切换只改配置态并校验非法 profile；10 类不支持特性/格式显式 `unsupported_capability` + 原因 + Schema 合法；字体 fallback 表多组替换检查（含未知字体/无可用字体/无检查模式） |
| B01_01–09 | 多组件标签 | 同时打开文字/表格/演示三标签（`pane-word`/`pane-sheet`/`pane-slides`，各自 `session-word`/`session-sheet`/`session-slides`）与初始光标/选区；标签切换（`common.tab.next/prev`、聚焦同步）保留 word 光标 `(p1,4)`、sheet 选区 `B2:B4`、slides 选中 `sh1`、焦点可见；拖动 slides 到分屏索引 0 得顺序 `[pane-slides,pane-word,pane-sheet]`、grid 2 列矩形 `720×450` 三窗格互不重叠、horizontal 矩形 `480` 宽、会话指纹/光标/选区不变，拖回原序；三组件分别编辑（word 插入"甲"、sheet B2=10、slides 新增一页）互不串写；焦点在 word 撤销只回退 word（sheet B2=10/slides 2 页保持），焦点在 sheet 撤销回 B2=1 且选区仍 `B2:B4`、重做回 10，焦点在 slides 撤销只剩 1 页而 word/sheet 不变；保存只写当前焦点文件在既有 `ProjectStore` 的独立沙盒草稿（word→draftRev1 后 sheet/slides 仍 0；sheet 用 `Mod+S` 快捷键→1；slides→1，三资产 draftHash 各异，`ORIGINAL_WRITE_ENABLED=false`）；切换 word/sheet/slides 工具区不改会话指纹/顺序/焦点/草稿、不改 shell keymap 或快捷键偏好，且自定义快捷键跨工具区切换保留；关闭/重开标签会话数据与 `slidesState` 保持、新窗格绑定原 `session-slides` |
| B02_01–09 | 表格习惯（MOD-A 公开操作） | sheet 工具区 home→data→formulas→home 切换不改变 GridSession 选区/版本/快照/摘要；框选 `B2:B4` 与扩展 `B2:B5` 走 `select_range`/`extend_selection_to`，不改版本/快照；快速求和只读返回 range `B2:B4`、sum 60、count 3、average 20、min 10、max 30、numericCells `B2/B3/B4`、不写单元格、不改选区/版本/快照；插入模式 `quickSum(insert=True)` 通过 `edit_cell` 在 B5 写 `=SUM(B2:B4)`（value 60、number、cachedValue 60、revision g10），选区仍 `B2:B4`；GridSession 公开 undo/redo 可撤销/重做 B5（None→60）；复制 B2:B4→C2:C4 通过 `copy_selection`/`paste_clipboard` 值 10/20/30、类型 number、源不变、B5=60；D2 `=SUM(B2:B3)` 经 `fill_range` 填充到 D2:D3 得 D2=30、D3 `=SUM(B3:B4)`=50；非数值选区 A1:A4 快速求和插入显式 `validation_failed/no_numeric_cells` Schema 合法，随后切到 wps 工具区仍不改变 GridSession 选区/版本/快照 |
| B03_01–09 | 文字编辑（MOD-F 公开能力） | 通过 `DocumentSession.insert_paragraph` 建立 4 段（含中文/46 ASCII/480 中文字符/样式段），`layout()` pageCount=2、p2 1 行、p3 跨 2 页；IME 组合 `zhong`+`wen` 期间 7 个命令/输入（`file.save`、`Mod+S`、`Mod+Z`、`word.paragraph.indent`、`word.style.apply`、`word.page.break`、`type_text`）全部 `suppressed=true, reason=ime_composing`，文档快照/版本/undo 栈/保存计数不变、buffer `zhongwen`；`ime_commit("中文输入")` 仅插入一次（版本 r5→r6、undo 栈 +1、光标 `(p1,4)`、文本"中文输入"），`edit.undo` 清空、`edit.redo` 恢复；`ime_cancel` 丢弃 buffer 不改文档/版本/undo 栈；`word.paragraph.indent(chars=2)` 走 MOD-F 公开 `set_cursor`+`insert_text` 在段首插入 `U+3000×2`，段落 1 行→2 行，`limited_degradation`，undo 还原文本/1 行、redo 恢复；`word.style.apply Heading1` 解析链 `Normal→Heading1`（fontSize16/bold/keepWithNext），`word.style.define WpsBody`（based_on Normal、12.5、italic）并应用，`word.preview.pagination` 的 pageCount/pages/blockSpans 与 `DocumentSession.layout()` 完全一致（pageCount 2，`MOD-F deterministic line estimate`）；`word.page.break` 使分页 2→3 且撤销回 2；字体替换检查 6 组（宋体+Songti/PingFang→Songti SC、仅 PingFang→PingFang SC、宋体可用→不替换、空可用→sans-serif、未知字体→PingFang SC、未提供可用集合→unverified_headless）不改文档，且确认 MOD-F 样式无 `fontFamily` 字段；word 工具区切换 layout/wps/home 不改文档/光标/undo/快捷键/keymap，冲突仅 `Mod+B ↔ panel.toggle` |
| E01–E02 | 原软件重开未验 | `unverified_external_report()` 三组件均 `verified=false`，明示策略（不启动 WPS/GUI、不读写用户配置/数据、不声称实机重开），软件说明为工单注明的 WPS Office 12.1.25205（未启动/未检查）；三组件 `*.external.reopen` 命令均显式 `unsupported_capability`/`external_wps_unverified`/`feature=external_wps_reopen` + 附带未验矩阵 + Schema 合法；静态扫描确认配置适配器代码无 GUI/子进程/用户配置访问 token |

## 未验

真实 WPS Office 12.1.25205 重开（文字/表格/演示分别）、GUI/系统输入法/焦点/录屏、真实 WPS 工具栏和快捷键分发、真实字体查找与排版、WPS 私有格式、云文档/登录、打印/PDF 导出、B04–B08、Windows/Linux、并发与性能门槛；既有 MOD-F 缺口（原生段落缩进、字体族字段）仅报告并由 WPS 层显式有限降级，未修改 MOD-F。
