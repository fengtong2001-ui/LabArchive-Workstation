# MOD-G-build-01 证据入口（PowerPoint 演示：无头内部子集）

工单：MOD-G「PowerPoint 演示」第一版内部可用演示编辑器（M3，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：**REVIEW，待独立复核；非 DONE。**
路线：自研无头 `editors/slides` 会话（稳定页/形状/组合/占位符/备注/段落 ID、选区/对齐/分布/组合/文本/撤销粒度、动态/冻结科研图表、快照/重开与 STORE hooks） + 纯标准库轻量 PPTX OOXML 子集适配器 `adapters/slide_formats`（按 ADR-02 路线 B 的明确有限降级；未知非活动部件保留，活动不支持特性显式拒绝）；未下载/安装任何依赖，未启动 GUI/Office/WPS/LibreOffice/ImageJ 窗口或进程，未提交/推送。详见 `ADR-04-slide-model-and-pptx-adapter.md`。

## 复验命令（仓库根，全新空临时目录）

```sh
python3 tests/slides/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out  # 预期 57 PASS / 0 FAIL，exit 0
python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out        # 既有 6/6、215 断言
python3 tools/arch/check_deps.py                                                # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖需要准备；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录（辅助临时目录亦在 workdir 下）。

## 交付位置

- `editors/slides/`：`session.py`（`SlidesSession`：页/形状/组合/占位符/段落/备注/母版版式结构、选区与多选、对齐/分布、组合/取消组合、z-order、文本段落编辑、动态/冻结图表发布/刷新/`locate_chart`、快照/重开版本单调、STORE-01 hooks）、`imaging.py`（plain `prism.graph.v1` 摘要与确定性 PNG 渲染）、`envelope.py`、`__init__.py`、`README.md`。
- `adapters/slide_formats/`：`pptx_subset.py`（最小 PPTX 写出/读回、标准部件与关系、形状 `descr` 元数据、未知部件保留、显式拒绝活动特性）、`__init__.py`（`capabilities`/`open_bytes`/`serialize_snapshot`）、`envelope.py`、`README.md`。
- `tests/slides/run_tests.py`（薄入口）+ `tests/slides/README.md`；`tools/slides/run_slides_tests.py`（57 断言套件）。
- 本证据目录 `docs/workstation/evidence/MOD-G/MOD-G-build-01/`（14 个文件）。
- `tasks.json`（MOD-G REVIEW/owner/evidence/resume、current=MOD-G，34 tasks）、`HANDOFF.md` 顶部 MOD-G 交付条目、`STATUS.md`（`check.py --sync` 重建）。

## 验收映射（G01–G03 通过、动态与冻结图重开后仍可区分）

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **G01 页面管理** | 空演示插入 3 页（稳定 `s1/s2/s3`、占位符 `ph1..ph6`、形状 `sh1..sh6`、备注 `n1..n3`；缩略图标题/备注/顺序正确）；复制 `s2` 得新页 `s4`（全新 `sh7/sh8`、`ph7/ph8`、`para7/para8`、`n4`，`idMap` 完整，源页不变）；改副本备注不影响源页；拖动 `s4` 到索引 0 后顺序 `[s4,s1,s2,s3]`，备注跟随 `[副本备注,甲页备注,乙页备注,丙页备注]`，页/形状 ID 不变；非法索引 `validation_failed/index_out_of_range`；删除 `s2` 后顺序 `[s4,s1,s3]`，撤销精确恢复 `[s4,s1,s2,s3]`、原形状 `sh3/sh4`、原备注 `n2` 与文本；重做删除/撤销/移动撤销到 `[s1,s2,s4,s3]`/移动重做回 `[s4,s1,s2,s3]` 均保持 ID 与备注；最后一页删除拒绝 `last_slide`；`structure()` 保持 `master1`/`layout1`/2 占位符与各页 `layoutId/masterId/notesId`。 | `03-g01-page-management.json`、`G01_01`–`G01_09` |
| **G02 对象编辑** | 加 3 个文本框 A/B/C 与独立形状（稳定 `shapeId`、段落 `paraN`、zIndex 1..N）；多选 replace/add/toggle/remove 与包围框 `{x:1000000,y:1000000,width:10500000,height:3000000}`，跨页加选拒绝 `selection_cross_slide`；水平分布保持首尾（A x=1,000,000；C x=9,500,000），中项 B 到 x=5,250,000，两间隙均 2,250,000 EMU，z-order 不变；顶/左对齐后 y、x 均 1,000,000，尺寸与 z-order 不变；撤销左对齐/顶对齐/重做顶对齐/重做左对齐/再撤销左对齐逐步恢复，最终 x 分布且 y 顶对齐。组合 A+B（C 在其上）得 `groupId=grp1`、组形状 `sh10`，包围框 `{x:1000000,y:1000000,width:6250000,height:1000000}`，子形状 `[sh4,sh5]` 均带 `groupId`，顺序 `[sh1,sh2,sh3,sh10,sh6]`、组 `zIndex=4`、选中组；组内子形状不能被顶层选择（`shape_is_grouped`）；改子形状单段文本后段落 ID 不变、样式/对齐保留、几何/组合/z-order/组包围框不变；扩展为 4 段后前 3 段 ID 复用、新段获得新 `para12`；撤销/重做逐命令各一步（扩展→文本→扩展→文本），组始终保留；取消组合/撤销恢复顶层顺序与几何；独立撤销链验证文本→组合→左对齐→顶对齐→分布逐步还原；`front/back` 层级调整与撤销保持形状 ID；非法对齐/不足三项分布显式错误且 ErrorResponse Schema 合法。 | `04-g02-object-editing.json`、`G02_01`–`G02_13` |
| **G03 科研图表** | 同一 Prism 图（r1，P=0.02131164113，B/C 均值 2/5）粘贴为动态 `sh3`（框 `{300000,1600000,4000000,2500000}`）与冻结 `sh4`（框 `{4600000,1600000,4000000,2500000}`）：初始同 PNG 散列 `917f80d9…`，但 `chartMode=dynamic/false` 与 `frozen/true`，绑定版本均 r1。改源 B4=6（r2，P=0.28786413473，均值 3/5）并 `publish_source`：仅动态标 stale/pending r2，冻结保持 r1/原散列/原框；`refresh_dynamic` 仅更新动态至 r2（PNG 散列变 `ecbc7849…`，摘要 P=0.28786413473，均值 3/5），动态框不变；冻结图整形状逐字段不变（版本 r1/散列 `917f80d9…`/框不变/摘要 P=0.02131164113/均值 2/5），其它形状逐字段不变，顺序 `[sh1,sh2,sh3,sh4]` 不变；`locate_chart(dynamic)` 返回 r2/current r2/stale false/框/`sourceTrace.version=r2,versionAvailable=true`；`locate_chart(frozen)` 返回 r1/current r2/frozen true/stale false/原散列/原框/`frozenAtVersion=r1`/`sourceTrace.versionAvailable=true`。快照重开（r5）后动态 r2、冻结 r1 仍可区分、散列/框一致、`locate_chart` 仍可追溯到 r2/r1；重开后发布 r3（C4=8）并刷新版本单调 r5→r6→r7，动态更新到 r3、框不变，冻结仍 r1/原散列/原框，`locate_chart(frozen)` 显示 current r3、绑定 r1、`versionAvailable=true`；缺源动态刷新给 `errors[source_missing]`、stale/pending `?`；坏绑定/非图表/缺形状显式错误 Schema 合法。 | `05-g03-charts-dynamic-frozen.json`、`G03_01`–`G03_09` |
| **基本结构与备注/快照/STORE** | `structure()`/`structure(slide_id)` 保持 1 个母版 `master1`（2 个占位符定义含样式）、1 个版式 `layout1`（`masterId=master1`，2 个占位符定义）、每页 2 个占位符实例（`phN` 全局唯一）、每页备注 `notesId` 独立；备注编辑撤销/重做保留 `notesId` 且缩略图正确页；快照重开恢复 `version_counter`（r7→r7、r15→r15、无 version legacy→r1），后续版本单调 r7→r8、r15→r16、r1→r2；快照保持组合/图表/备注/结构；STORE hooks：从沙盒 `ProjectStore` 打开恢复页/备注/形状/版本；草稿仅写沙盒（原件散列不变）；新 store 恢复草稿并提交得 `r2`，幂等键重放 `idempotentReplay=true`，原件写入门返回 `read_only/original_write_disabled`；未挂载返回 `no_store`，同键改内容返回 `idempotency_conflict`，错误 Schema 合法。 | `07-structure-store-reopen.json`、`S01`–`S04`、`ST01`–`ST04` |
| **PPTX 适配器（轻量 OOXML 有限降级）** | `serialize_snapshot` 输出确定性 ZIP（同一快照两次输出字节相同，sha256 `31254b79…`，12,896 字节（首次构建快照）；含 23 个部件：[Content_Types]、_rels、docProps/core/app、presentation(+rels)、presProps、viewProps、theme1、master1(+rels)、layout1(+rels)、slide1/2(+rels)、notesSlide1/2(+rels)、media/image1/2.png 等）。XML 结构：presentation 顺序 `sldId` 对应两页；`cSld/@name` 保存 `s1/s2/master1/layout1/notesId`；`<p:sp>/<p:pic>/<p:grpSp>`、`<p:ph>`、`<a:p>/<a:pPr>/<a:r>`、媒体关系与 `labarchive:{...}` 形状元数据存在。`open_bytes` 重开：页顺序/标题/备注文本/`notesId`/`layoutId/masterId`/形状顺序/`shapeId`/组合 `groupId`/子形状与坐标/占位符 ID/段落文本样式对齐/母版版式占位符定义/版本均保持；重开后 2 张图从媒体 PNG 计算散列与形状 `pngSha256` 一致（`917f80d9…` 冻结 r1 与 `ecbc7849…` 动态 r2），`locate_chart` 动态 r2、冻结 r1（`frozen=true`，`frozenAtVersion=r1`，`versionAvailable=true`，P=0.02131164113），仍可区分与追溯。PPTX 重开后发布 r4 并刷新（r11→r13），动态更新到 r4、框不变、散列变；冻结仍 r1、原散列/原框不变。未知部件 `ppt/custom/opaque.bin` 与 `customXml/item1.xml` 读入 `preservedParts` 并原样写回。`pdf/ppt` 返回 `unsupported_format`，非 ZIP 与坏快照返回 `invalid_request`；宏/音视频/嵌入对象/外链/动画切换/原生表格/原生图表分别显式 `unsupported_capability` 对应feature且 Schema 合法；只读夹具 `fixtures/复制预览.pptx`（含外链图片关系）明确返回 `unsupported_capability/external_links`，夹具散列 `404febf3…d957` 不变；能力声明 `minimal-ooxml-subset` 且外部 Office 重开 `unverified`。 | `06-pptx-adapter-roundtrip.json`、`P01`–`P09` |
| **ADR-04 与边界/回归** | `ADR-04-slide-model-and-pptx-adapter.md` 记录数据模型/稳定 ID/组合/撤销粒度、对齐分布整数规则、图表动态/冻结语义、PPTX 部件与元数据/显式拒绝/未验/回退。边界：`editors/slides` 与 `adapters/slide_formats` 纯标准库、无文件系统/无 GUI/无子进程/无跨层或跨编辑器导入；冻结 contracts 56 文件 0 差异；MOD-G prestate 1142 个受保护旧文件 0 变化；参考夹具散列 0 变化；无 GUI/Office/Java helper 进程；git index 空；`tests/slides` 57/0 exit 0（A/B 去 `ranAt` 一致）；`tests/m1` 6/6、215 断言；`tools/arch/check_deps.py` 0 违规（176 文件/92 py/1 JS-TS、420 imports、109 解析边；layers adapters=23, contracts=51, core=11, editors=31, hosts=10, shell=7, tests=37, workers=6）；`check.py` 三模式 0（OK 34 tasks, 104 cases, current MOD-G；BASELINE MATCH 122）；未提交/推送。 | `ADR-04-slide-model-and-pptx-adapter.md`、`08-boundary-static.json`、`09-final-check.txt`、`B01`–`B09` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/任务状态（MOD-D DONE、MOD-G TODO、current MOD-G、34 tasks）、冻结 contracts 56 核对、1142 个受保护既有文件散列、参考夹具/REF 散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增代码与 README 的 SHA-256/大小、无下载/无新依赖/无 GUI/Office 启动说明 |
| `02-slide-tests.txt` / `.json` | `tests/slides/run_tests.py` 全新 workdir/out-dir 完整输出与结果（**57 PASS / 0 FAIL**） |
| `03-g01-page-management.json` | G01 页插入/复制/拖动换序/删除/撤销重做、稳定 ID、缩略图与备注跟随、结构明细 |
| `04-g02-object-editing.json` | G02 多选/对齐/分布/组合/文本段落/撤销粒度/z-order 明细 |
| `05-g03-charts-dynamic-frozen.json` | G03 动态/冻结图初始、发布 r2、刷新、`locate_chart` 追溯、快照重开、重开后 r3 刷新明细 |
| `06-pptx-adapter-roundtrip.json` | PPTX 部件/字节确定性、重开结构/ID/图表媒体散列/来源可追溯、opaque 保留、显式拒绝、夹具外链拒绝、能力声明 |
| `07-structure-store-reopen.json` | 母版/版式/占位符/备注结构、快照版本计数单调、STORE hooks 沙盒/幂等/原件关闭 |
| `08-boundary-static.json` | B01–B09 边界静态断言结果、适配器能力声明摘要 |
| `ADR-04-slide-model-and-pptx-adapter.md` | ADR-04「演示文稿模型与轻量 PPTX 适配器」（选型/模型/降级/未验/回退） |
| `09-final-check.txt` | 最终收尾校验：tests/slides A/B、M1、ARCH、check.py 三模式、git、冻结契约/受保护/参考散列、进程/残留/脱敏扫描、证据散列、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（设计、实现、自测失败与修正、最终结果、未验/交接回退） |

## 关键结果与边界

- `tests/slides` 57/0 exit 0；G01–G03 通过，动态/冻结图重开（内部快照与 PPTX 重开）后仍可区分、图框与位置不变、来源版本可追溯；G01 缩略图顺序与备注跟随正确页；G02 包围框/层级/段落/撤销粒度核验通过。
- PPTX 适配器为纯标准库轻量 OOXML 子集：写出确定性 ZIP、标准形状/组合/占位符/备注/母版版式/媒体与元数据；未知非活动部件保留；宏/外链/嵌入对象/媒体/动画切换/原生图表/原生表格/SmartArt 显式拒绝；参考夹具因含外链图片被明确拒绝且未改动。
- **未验**：真实 Microsoft PowerPoint/WPS/LibreOffice Impress/ONLYOFFICE 重开、渲染、字体排版、母版编辑/主题/版式切换（G04）、放映/演讲者视图/备注视图（G05）、图片裁切/原生表格（G06）、动画/切换（G07）、媒体嵌入/离线交换（G08）、批注/修订/外部链接/宏、Windows/Linux、并发/大文件/PLAN 第 27 节正式性能门槛；无 GUI/输入法/剪贴板/录屏。
- PPTX 重开后不携带来源历史字典（来源版本追踪基于形状绑定/摘要/图像快照，`versionAvailable=true`；再次发布/刷新仍只更新动态图）；`slides.presentation.v1` 为内部初始 schema，不改冻结 PACT contracts。

## 交接与回退

- `tasks.json`：MOD-G 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-G-build-01，evidence 14 项，reviewer 空），`current` 保持 MOD-G；不置 DONE；MOD-D/FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE。HANDOFF 顶部已加 MOD-G 交付条目，STATUS 已 `--sync`。
- 复核建议：全新临时目录运行 `python3 tests/slides/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 57/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03`–`09`、ADR-04、README/WORKLOG，确认无 GUI/Office/helper 进程与 `fixtures/复制预览.pptx`、受保护文件未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：将 `tasks.json` MOD-G 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「验证页、形状和占位的稳定 ID」），删除 HANDOFF 顶部 MOD-G 条目并运行 `check.py --sync`；删除新增 `editors/slides/`、`adapters/slide_formats/`、`tests/slides/`、`tools/slides/`、`docs/workstation/evidence/MOD-G/`；既有契约/模块/旧证据/正式应用/夹具未改，回退不影响 M1 与既有验收。
