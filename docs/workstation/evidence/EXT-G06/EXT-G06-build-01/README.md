# EXT-G06-build-01 证据入口（PowerPoint 图片裁切与表格结构编辑 / G06 扩展）

工单：EXT-G06「PowerPoint 图片裁切与表格结构编辑（G06 扩展）」（phase EXT，role 演示，depends MOD-G/EXT-G04/EXT-G05/GAP-01；scope“editors/slides、图片/表格模型（从 GAP-01 子卡 GAP-EXT-powerpoint-G06-macos-arm64 立卡）”；accept“G06 通过：裁切图片并修改表格行列；通过条件：裁切可恢复，表格结构保持”；resume“在 editors/slides 增量实现图片形状与可恢复裁切、表格行列/单元格结构编辑及快照/撤销兼容（保持 tests/slides 57/0、ext_g04 26/0、ext_g05 22/0 与既有回归）”）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-G06-build-01）。

路线：在既有 `editors/slides/` 增量实现内部无头 G06：新增 `editors/slides/media.py`（纯标准库 `base64`/`copy`/`hashlib`/`json`/`re`/`struct`/`zlib`：PNG 结构/IHDR/CRC 校验、源像素裁切规范化、表格单元格/权重/数据规范化与 effective 尺寸、structureDigest、`validate_g06_snapshot` 严格校验、`G06_PROFILE`/11 项能力 6/2/1/2/外部未验报告 verified=false 8 features false）；最小修改 `editors/slides/session.py`（image/table 插入/查询、裁切/恢复、单元格/行列结构编辑、undo/redo、错误原子、G04/G05 共存、`from_snapshot` G06 严格校验、`export_snapshot` 对 G06 形状显式拒绝）与 `editors/slides/README.md`。既有 `design.py`/`show.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、旧测试断言与 27 个既有守卫 runner 均未改；仅 `tools/ext_g05/run_ext_g05_tests.py` 做 1 处最小透明同步（G05 B03 将 guard_files 过滤为 G05 prestate 保护路径，保留原 27 计数/ID/逻辑并加 `EXT-G06 guard sync` 标记；原散列 457313ee… 记录于 `authorizedRegressionGuardOriginalHashes`，新散列 92dba43a…），19 个 G04 守卫 `ext_g04_scope` 仍精确覆盖 2 个实际变更 slides 文件。新增 `tests/ext_g06`/`tools/ext_g06` 与 16 项证据。纯 Python 3.9 标准库；无网络/下载/安装/第三方库/GUI/PowerPoint/WPS/LibreOffice/Office/外部图像解码器/外部桌面软件/打印机/真实用户图片、演示文稿或配置访问；测试 PNG 由 zlib/struct 自造，仅写全新临时 `--workdir`/`--out-dir`。设计与规则见 [ADR-27-slides-image-crop-table.md](ADR-27-slides-image-crop-table.md)；施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g06/run_tests.py --workdir "$TMP/w-g06" --out-dir "$TMP/o-g06"     # 25/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"        # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g04/run_tests.py --workdir "$TMP/w-g04" --out-dir "$TMP/o-g04"     # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g05/run_tests.py --workdir "$TMP/w-g05" --out-dir "$TMP/o-g05"     # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"    # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"        # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f04/run_tests.py --workdir "$TMP/w-f04" --out-dir "$TMP/o-f04"     # 26/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f05/run_tests.py --workdir "$TMP/w-f05" --out-dir "$TMP/o-f05"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_f06/run_tests.py --workdir "$TMP/w-f06" --out-dir "$TMP/o-f06"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"      # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea4" --out-dir "$TMP/o-ea4"     # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a05/run_tests.py --workdir "$TMP/w-ea5" --out-dir "$TMP/o-ea5"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-ea6" --out-dir "$TMP/o-ea6"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-pri" --out-dir "$TMP/o-pri"       # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-ec4" --out-dir "$TMP/o-ec4"     # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py --workdir "$TMP/w-ec5" --out-dir "$TMP/o-ec5"     # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-ec6" --out-dir "$TMP/o-ec6"     # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-con"                           # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-lnk"                               # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-sh" --out-dir "$TMP/o-sh"         # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"         # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"       # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"         # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"  # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-pl" --out-dir "$TMP/o-pl"         # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"        # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-sta" --out-dir "$TMP/o-sta"  # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"      # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"        # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"        # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"     # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"         # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fio" --out-dir "$TMP/o-fio"      # 31/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"               # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                     # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/` 保持存在（既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。G06 未下载/安装依赖、未联网、未启动任何 GUI/PowerPoint/WPS/LibreOffice/Office/打印机/图像编辑器/外部桌面软件、未读写真实用户文档/配置；合成 PNG 与临时输出只在全新临时目录。

## 交付位置与验收映射

- 扩展实现：`editors/slides/media.py`（新增）；`editors/slides/{session.py,README.md}`（最小修改，2 个允许文件）；`design.py`/`show.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats` 未改；28 个既有守卫 runner 中 27 个未改，仅 `tools/ext_g05/run_ext_g05_tests.py` 做 1 处最小透明同步（B03 计数修复，断言 ID/计数/逻辑不变，原/新散列 457313ee…/92dba43a…，详见下）。
- 测试：`tests/ext_g06/run_tests.py`（仅标准库薄入口、无第一方导入）+ `tests/ext_g06/README.md`；`tools/ext_g06/run_ext_g06_tests.py`（25 断言：B01–B04、I01–I03、C01–C03、T01–T06、S01–S03、R01–R02、U01–U02、K01–K02）+ `tools/ext_g06/README.md`。
- 守卫透明同步：19 个 G04 守卫既有 `ext_g04_scope` 精确覆盖 2 个 slides 文件且未改；28 个既有守卫 runner 中仅 `tools/ext_g05/run_ext_g05_tests.py` 最小修复（过滤 G05 prestate 保护 guard 路径保持 27 计数/ID/逻辑，`EXT-G06 guard sync` 标记，原/新散列记录于 00/01/11），其余 27 个 0 差异。
- 复核更正：前次复核退回指出的证据文本矛盾已全部统一为真实情况——28 个既有守卫 runner 中 27 个未改，仅 `tools/ext_g05/run_ext_g05_tests.py` 做 1 处最小透明同步（原/新散列 `457313ee…`/`92dba43a…`，B03 ID/计数/逻辑不变，`EXT-G06 guard sync` 标记）；预状态在初始代码编辑后、测试/证据前重建（allowed 原散列取自 EXT-G05 最终证据），最终 protected 1674 未改 0 差异、1 授权守卫；`10-boundary-guard.json` 记录授权新散列；`01`/`11` 与全部证据散列已刷新，既有业务代码与既有断言/计数未改；仅 G06 自有 runner 在 B03/10 输出元数据补充授权新散列，并将 B03 ID/10 场景标签中的旧称统一为 `authorized_guard_sync`（25 断言计数/逻辑/行为不变，G06 仍 25/0）。全量既有套件/m1/arch/check 三模式已复跑通过。
- 交接：`tasks.json` EXT-G06 置 REVIEW（owner 我、evidence 16 项、reviewer/blocker 空、current 保持 EXT-G06；47 任务，DONE 42、REVIEW 1、TODO 4；其余 46 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 图片形状与 PNG 校验/插入/查询 | 原始 bytes 与严格 base64 两种插入，显式 `sh-img-a`/自动 `shN`、Unicode 名称/altText、几何 1500000×1000000、原图 base64 与 sha256、PNG 6×4、默认全图 crop `{0,0,6,4}`、`get_image_info`（cropRect/effectiveSourceRect/effectivePixel*/fullImage/effectiveAreaRatio=1.0/displayWidth/altText/slideId）与 `list_images` 计数 2、selection、旧 15 键快照无新增顶层键；17 类 payload/PNG 错误（坏类型/空/坏 base64/空白 base64/非 PNG/坏签名/截断/坏 CRC/缺 IEND/尾随/缺 IDAT/重复 IHDR/坏 IHDR/尺寸超限 10001 宽/像素超限 5000×5001/字节超 5,000,000）全部 `invalid_image_data`/`invalid_image_png`/`image_dimensions_too_large`/`image_data_too_large` PACT 原子；15 类几何/元数据/显式 shape_id/重复/未知/非图片错误原子 | `03-g06-image-png-insert.json`、I01–I03 |
| 2. 图片裁切与可恢复（核心验收） | 8×6 图裁切 `(1,2,7,5)` → cropRect/effectiveSourceRect、effective 6×3、areaRatio=0.375、cropped true/fullImage false、显示框/原图 base64/sha/pixel 均不变；相同裁切重复 `noChange=true`；连续裁切 `(2,1,6,4)` 覆盖；14 类非法边界/类型/缺 shape/非图片（占位符/表格）错误原子；reset 后形状逐字段等于裁切前（原图 bytes/sha 不变）、重复 reset `noChange`；多轮 crop/reset 与 undo/redo（reset→undo 回 cropB→undo 回 cropA→redo 回 cropB→redo 回 reset）全部精确恢复 | `04-g06-image-crop-restore.json`、C01–C03 |
| 3. 表格创建、单元格与行列结构保持（核心验收） | 2×3 表创建（Unicode/空文本、单元格样式 #ABCDEF→大写/加粗/字号18/中文 fontFamily、居中对齐、默认权重 [1,2,3]/[1,3] → effectiveColWidths `[100000,200000,300000]` 求和=600000、effectiveRowHeights `[50000,150000]` 求和=200000、structureDigest、默认 1×1 表默认单元格/权重、list_tables、快照重开一致）；单元格文本/样式/对齐合并、清空 `""`、同值 noChange、17 类空更新/坏行列/bool/文本超长/样式/对齐/非表错误原子；2×2 起步混合 insert row0/append row/delete row2/insert col1/append col/delete col0/delete col1 后逐格文本矩阵与权重/removed cells 完全符合预期、行高 [1,1,1]→列宽 [1,1]、digest 变化且 effective 总和精确；16 类行列 index/数据/最后行列保护错误原子；rows=50/cols=20 边界（1000 单元格、effective 总和=1000000）接受，满表再插行列与 51/21 等 22 类越界/非法数据/权重/名称/frame 拒绝 | `05-g06-table-structure-rows-cols.json`、`06-g06-table-cells-structure-preserved.json`、T01–T06 |
| 4. 重复独立/快照重开/严格校验/G04/G05 共存 | duplicate_slide 为主/子 shape 新 ID，副本与原件 crop/cell 互相独立、PNG 字节/sha 同源、notes 独立新 notesId；富文档（G04 theme2/多版式/本地覆盖/4:3、G05 两份备注、image 裁切、3×2 表格、textbox、frozen chart）快照重开逐项一致（含 design、image、table digest、chart），继续编辑后再次重开一致；观众视图含 image 元数据与 table cells 文本且全页备注键/字符串零泄露，presenter 视图含当前备注；放映中 6 类 G06 写操作被 `show_active` 原子拒绝，退出后快照不变；67 类畸形 image/table 快照变异全部 ValueError 拒绝且输入不变、旧无 G06 快照仍可读 | `07-g06-clone-snapshot-undo-errors.json`、S01–S03 |
| 5. 撤销/重做与共存 | 10 步 G06 写操作（插入图/crop A/crop B/reset/插入表/改单元格/插行/插列/删行/删列）逐步入 undo 栈，逐步 undo 回滚与 redo 重做内容/结构/digest 精确等于前后状态，最终快照重开一致；image/table 参与 selection/reorder front/back/move_shape 与 textbox 组合/取消组合，组合内 image 通过 `groupId` 严格校验，快照重开顺序/坐标/表格内容一致 | `07-g06-clone-snapshot-undo-errors.json`、R01–R02 |
| 6. Unicode/边界/错误语料 | 100 字符中文图片名/500 字符 altText、100 字符中文表名、1000 字符单元格文本、中文/emoji 单元格与 120 字符 fontFamily 样式全部接受且重开一致；101/501/1001 拒绝；两次独立同参构造 `to_snapshot` 完全一致；U02 汇总 123 条记录错误（3 code/25 reason）全部 PACT 1.0.0 ErrorResponse Schema 合法、invalid=[]、allCleanJson=true、状态/版本/undo-redo/内容/选择/show 原子 | `08-g06-unicode-boundary-static.json`、U01–U02、B04 |
| 7. 能力/外部未验与导出降级 | `g06_capability_report()` profile `powerpoint-image-crop-table-g06-headless`、task EXT-G06/catalogId G06/gapCardId `GAP-EXT-powerpoint-G06-macos-arm64`、11 项（supported 6/limited_degradation 2/unsupported 1/unverified_external 2）、unsupportedCodes 3 项、copy 隔离；外部报告 `verified=false`、8 features 全 false、未下载/安装/启动声明、nativeFormats 5 项；旧无 G06 deck `export_snapshot` + `serialize_snapshot` 两次字节/散列一致 warnings=[] + `open_bytes` 往返保留旧文本/备注；含 G06 形状 `export_snapshot` 显式 ValueError 拒绝且状态不变（不静默丢数据） | `09-g06-capabilities-external.json`、K01–K02 |
| 8. 边界/守卫/全量回归 | prestate 1674 受保护旧文件 0 差异；2 允许 slides 文件实际变更；`authorizedRegressionGuardOriginalHashes={"tools/ext_g05/run_ext_g05_tests.py": "457313ee…"}` 且实际变更+`EXT-G06 guard sync` 标记；19 G04 守卫原散列未改、其余 27 既有守卫 runner 0 差异；参考夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；其余 46 项任务未改；全部既有套件/m1/arch/check 结果见 `11-final-check.txt` | `00-pre-state.json`、`10-boundary-guard.json`、`11-final-check.txt` |

## 证据文件（16 个）

`00-pre-state.json`（G06 前允许文件原散列取自 EXT-G05 最终证据，受保护树 1674 个既有文件+1 授权同步守卫 runner；含预捕获顺序/最终检查守卫同步说明）；`01-env-and-files.txt`；`02-ext-g06-tests.json` + `.txt`；`03-g06-image-png-insert.json`；`04-g06-image-crop-restore.json`；`05-g06-table-structure-rows-cols.json`；`06-g06-table-cells-structure-preserved.json`；`07-g06-clone-snapshot-undo-errors.json`；`08-g06-unicode-boundary-static.json`；`09-g06-capabilities-external.json`；`10-boundary-guard.json`；`11-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-27-slides-image-crop-table.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 图片裁剪 UI/渲染/像素重采样、原生表格编辑（合并单元格/公式/富文本/边框/自动行高列宽/原生 `a:tbl`）、原生 `srcRect` 部件写盘与重开对拍、GUI/目视/打印验收均未验；未下载/安装/启动任何桌面软件/GUI/图像编辑器/打印驱动，未读写真实演示文稿/图片/配置。能力报告 6/2/1/2、外部报告 `verified=false`。
- 限制：PNG 仅结构校验（签名/IHDR/CRC/尺寸，不验证压缩解码/像素内容）；裁切为源像素逻辑矩形，不改原图字节/显示框/不重采样；表格为简单二维 `{text,style,alignment}` 单元格 + 正整数相对权重（effective 尺寸比例计算），最多 50×20，最少 1×1；无合并/公式/富文本/边框填充/自动布局；`export_snapshot` 对含 image/table 的 deck 显式 `ValueError` 拒绝；旧 deck 导出/PPTX 重开保持。
- 交接/独立复核：`tasks.json` EXT-G06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G06-build-01，2026-12-17），evidence 16 项，reviewer/blocker 空，current=EXT-G06；47 任务，DONE 42、REVIEW 1、TODO 4）。复核请按上方命令全新临时目录串行复跑 `tests/ext_g06`（25/0、A/B 与证据一致）、`tests/slides` 57/0、`tests/ext_g04` 26/0、`tests/ext_g05` 22/0、`tests/document` 47/0、`tests/demo01` 35/0 及全部既有套件/m1/arch/check 三模式；抽查 02–11、ADR-27、README/WORKLOG，重点核对 PNG 结构校验/坏图原子、原图不可变裁切/幂等/恢复逐字段一致/undo-redo、表格字符/样式/权重/effective 尺寸/digest、行列插删内容迁移与结构保持/上限/最后行列拒绝、重复独立/67 类畸形快照拒绝/G04/G05 零备注泄露/show_active 只读、123 条 PACT 错误 Schema/原子、能力 6/2/1/2/external false、旧 deck 导出兼容与 G06 export 显式拒绝、守卫 1 最小透明同步（ext_g05）/prestate 1674+1 授权/夹具 7/contracts 56/catalog 0 变化/无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/slides/media.py`、`tests/ext_g06/`、`tools/ext_g06/`、`docs/workstation/evidence/EXT-G06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；恢复 `tasks.json` EXT-G06 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/46 项任务未改；按 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_g05/run_ext_g05_tests.py`（原散列 457313ee…）。
