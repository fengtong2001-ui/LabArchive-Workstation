# tests/slides（MOD-G 测试入口）

薄入口 `tests/slides/run_tests.py` 只调用 `tools/slides/run_slides_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区夹具通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/Office/Java 进程；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录，不触碰原始夹具/正式应用。

## 运行

```sh
cd <仓库根>
python3 tests/slides/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out
# 预期：exit 0；SUMMARY MOD-G pass=57 fail=0 contractVersion=1.0.0
```

`--workdir` 与 `--out-dir` 必须不存在或为空目录。输出：
- `02-slide-tests.json`：全部断言结果与摘要；
- `03-g01-page-management.json`、`04-g02-object-editing.json`、`05-g03-charts-dynamic-frozen.json`、`06-pptx-adapter-roundtrip.json`、`07-structure-store-reopen.json`：场景明细（供证据归档与复核比对）。

## 覆盖（57 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B09 | 边界/静态 | PACT 1.0.0；冻结 contracts 56 文件 0 差异；MOD-G prestate 1142 个受保护旧文件 0 变化；参考夹具散列 0 变化；`editors/slides` 与 `adapters/slide_formats` 纯标准库/无文件系统/无 GUI/无跨 editor-core-adapter 导入、无禁用 token；无 GUI/Office/helper 进程；git index 空；错误响应 Schema 合法 |
| G01_01–09 | 页面管理 | 插入 3 页稳定 ID/缩略图/备注；复制页新 ID + `idMap` + 备注跟随且源页不动；改副本备注不影响源页；拖动换序保持 ID/备注跟随；非法索引拒绝；删除页后撤销恢复原顺序/原形状 ID/原备注 ID 与文本；重做/撤销与移动撤销/重做；最后一页不可删；母版/版式/占位符/备注结构跟踪 |
| G02_01–13 | 对象编辑 | 多选/加选/减选/切换与包围框；跨页选择拒绝；等间距水平分布（间隙 2,250,000 EMU）且首尾与 z-order 不变；顶/左对齐几何与包围框；对齐撤销/重做粒度；组合包围框/`groupId`/子形状/组合 z 位置/选中态；组合内文本编辑保持几何/层级/段落 ID；扩展段落复用已有 ID 并对新段分配新 ID；逐命令撤销/重做粒度（文本扩展/文本/组合/对齐/分布）；取消组合/撤销恢复顶层 ID 与位置；z-order `front/back` 与撤销；非法操作错误 |
| G03_01–09 | 科研图表 | 同一图分别粘贴动态/冻结：同初始散列但 `chartMode/frozen` 不同、初始来源 r1；确定性 PNG/摘要；源 r2 发布只把动态图标 stale/pending；刷新只更新动态图（版本/散列/摘要变）且图框不变，冻结图逐字段不变（含 r1 图像/摘要/位置）；`locate_chart` 动态追溯 r2、冻结追溯 r1（`frozenAtVersion=r1`、`versionAvailable=true`）；快照重开动态/冻结仍可区分、可追溯；重开后发布 r3/刷新版本单调 r1→r2→r3 且冻结仍 r1；源缺失/坏绑定/非图表错误诊断 |
| P01–P09 | PPTX 适配器 | 必需 ZIP 部件/XML 结构/确定性字节；`open_bytes` 重开后页/形状/文本段落/组合/占位符/备注/母版版式/稳定 ID 保持；重开后动态/冻结仍可区分且从媒体 PNG 散列与元数据可追溯来源版本（冻结 r1）；PPTX 重开后发布 r4 刷新仅更新动态图、冻结图仍 r1；未知 opaque 部件保留并回写；格式/坏包/坏快照拒绝；宏/媒体/嵌入对象/外链/动画切换/原生表格/原生图表显式拒绝且 Schema 合法；参考夹具 `fixtures/复制预览.pptx` 因外链被显式拒绝且散列不变；能力声明未验外部重开 |
| S01–S04 | 结构/快照 | 母版/版式/占位符/备注 ID 唯一与结构；备注撤销/重做；快照恢复 `version_counter`（r7→r7、r15→r15、legacy 无 version 作 r1）且重开后版本单调；快照重开保持组合/图表/备注 |
| ST01–ST04 | STORE hooks | 从沙盒 store 打开；草稿只写沙盒（原件散列不变）；重启 store 恢复草稿、提交幂等重放、原件写入关闭；未挂载/幂等冲突错误 Schema 合法 |

## 未验

真实 PowerPoint/WPS/LibreOffice/ONLYOFFICE 重开与渲染、GUI/输入法/放映/演讲者视图、母版编辑/主题/版式切换（G04）、表格/图片裁切（G06）、动画/切换（G07）、媒体/交换（G08）、跨平台、并发与大文件性能门槛；PPTX 适配器只保证本套测试的轻量 OOXML 子集往返与显式有限降级。
