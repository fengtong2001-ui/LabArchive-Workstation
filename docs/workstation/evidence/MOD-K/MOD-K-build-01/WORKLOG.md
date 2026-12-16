# MOD-K-build-01 施工记录（WORKLOG）

- 日期：2026-12-17
- 任务：MOD-K「Illustrator 科研组版」（M4，role 矢量，depends DEMO-02；scope「editors/vector、渲染适配器」；accept「K01–K03 通过，更新图不改变版面」；resume「先做两个有独立链接的图框」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-K-build-01）
- 接手：核对 MOD-I 复核 DONE、current=MOD-K、34 tasks、DONE 26/34；记录 `00-pre-state.json`（1338 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、参考夹具 7 文件散列、新目录起始不存在、MOD-K TODO/current=MOD-K）；MOD-K 置 ACTIVE（owner 我），current 保持 MOD-K；`check.py --sync` 与 check 0。

## 1. 设计与实现

1. 读取 MOD-K 任务卡、PLAN 第 04 节相关场景、06–12、25 节 K（Adobe Illustrator/科研矢量组版）、26–30 节（隔离验证：移动画板或改图层顺序不触发统计重算，同一图在其他文档位置不变）；核对 PACT-01 `contracts/` 1.0.0、ARCH-01（editors 仅 contracts+自身；adapters 仅 contracts+自身）、既有模块公开接口/风格（`editors/grid`、`editors/prism`、`editors/slides` 稳定对象 ID/快照、`editors/plots/events/statistics` M4 风格、`adapters/*` 只读适配器、`core/links` 稳定引用、`demo/s2` 编排）。
2. 写 ADR-11：决定 `editors/vector/` 无头矢量组版会话 + `adapters/vector_render/` 只读确定性 SVG 渲染适配器（快照字典输入）；K01–K03 语义、图层/导出顺序、锁定/隐藏规则、图框绑定/刷新/冻结、错误保留旧值、重算隔离、SVG 子集与显式 unsupported 矩阵、未验/回退。
3. 新增 `editors/vector/`（仅标准库 `copy/hashlib/json/math` + 同目录，不导入其他层，不读写文件系统/GUI）：
   - `envelope.py`：PACT-01 1.0.0 信封。
   - `profiles.py`：`illustrator-style` 内部参考配置（ID 方案/坐标/图层导出顺序/`closed_intersect`/锁定语义/重算隔离）、10 项能力差异（supported=3 K01/K02/K03、limited_degradation=1 SVG 子集、unsupported=5 K04–K08、unverified_external=1 真实 Illustrator/原生 `.ai`）、`capability_diff` 深拷贝隔离与 `unsupportedCodes`、`unverified_external_report` `verified=false`。
   - `session.py` `VectorSession`（schema `vector.document.v1`）：默认 `artboard-0001`（800×600 @0,0）+ `layer-0001`；稳定 `artboard-0001…/layer-0001…/shape-0001…/frame-0001…/link-0001…`、版本 `rN`；`_model_state/_commit` 失败恢复原状态、不烧 ID、不产生部分修改；选择（`marquee_select` 闭区间相交、模式 replace/add/remove、精确 `hitObjectIds`、隐藏对象/图层排除、锁定可见对象可选中；`select_object/clear_selection/get_selection`；选择不增版本/不入撤销）；变换（`move_selection` 仅未锁定对象、锁定列 `skippedLockedIds`；`resize_selection` 按未锁定包围盒缩放、`lock_aspect` 宽高推导/冲突 `aspect_ratio_mismatch`、`anchor=topLeft|center`、返回前后包围盒/比例/逐对象几何；`set_object_geometry` 精确 x/y/width/height、锁定错误 `invalid_command/object_locked|layer_locked`、非法数字/非正尺寸/空变更错误无状态改动；均入 undo/redo）；画板/图层（`add_artboard/move_artboard/reorder_artboard/add_layer/reorder_layer/set_layer_locked/set_layer_visible`）；对象（`add_shape` rect/ellipse 与样式校验、非支持 shapeType `unsupported_capability/unsupported_shape_type`；`move_object` 跨画板/图层保留局部坐标；`reorder_object` z-order；`delete_object/delete_selection`；`set_object_locked/lock_selection/unlock_selection`）；对齐/分布（`align_selection` left/right/top/bottom/centerX/centerY 至少 2 个未锁定对象；`distribute_selection` horizontal/vertical 至少 3 个未锁定对象、中心等距、首尾固定）；数据图框（`add_data_frame` bars/points 校验、`link-000N`、`binding` linkId/sourceId/sourceVersion/bindingVersion/contentDigest/frozen、样式/几何/面板字母；`update_frame_data/refresh_frame` 仅更新该图框 content/binding 并递增 bindingVersion/contentDigest，错误源不匹配/版本非法/缺失数据/不支持内容/坏数据/非图框/未知图框/冻结/锁定均 PACT ErrorResponse 保留旧值；`set_frame_frozen/get_frame_binding/frame_provenance`）；`recalc_port` 仅在 `update_frame_data` 成功后 `notify({kind:"frame_data_updated",...})` 并递增 `frameDataUpdateCount`，所有画板/图层/选择/变换/对齐分布/锁定操作 0 通知；`undo/redo` 覆盖全部模型变更；`to_snapshot/snapshot_json/from_snapshot` 保存恢复画板/图层/对象/选择/计数/版本/`frameDataUpdateCount`/撤销重做栈；`summary/list_artboards/get_artboard/list_layers/get_layer/list_objects/get_object/get_selection` 只读 API。
   - `__init__.py`、`README.md`。
4. 新增 `adapters/vector_render/`（仅标准库 `copy/hashlib/json/math` + 同目录，无文件系统/GUI/外部字体/位图栅格化）：
   - `envelope.py`、`svg.py`：`render_svg(snapshot, artboard_id=None, format="svg", options=None)` 只读渲染：按 `layerOrder`→`objectOrder` 输出确定性 SVG（XML 头、viewBox、画板背景、图层组 `data-layer-id/index/locked`、对象组 `data-object-id/kind/z-index/locked`、rect/ellipse 几何样式、数据图框外框 `rect[data-role=frame-outer]`、面板字母 `text[data-role=panel-label]` XML 转义 + 通用 sans-serif、bars/points 内容组与绑定属性）；锁定可见对象包含并标 `data-locked="true"`，隐藏对象/隐藏图层跳过并单列；数字确定格式（6 位小数去尾零、-0→0）；返回 `svg/svgBytes/svgSha256/exportedObjects/skippedHidden*ObjectIds/lockedObjectIds/panelLabels`；`render_document` 按 artboardOrder 返回各画板；非 svg 格式/外部字体/嵌入字体/栅格化/DPI/蒙版/裁切/透明度/CMYK/色彩配置/滤镜等选项/未知对象 kind/形状/内容 kind/坏 schema/缺字段/未知画板全部显式 PACT ErrorResponse；`capabilities()` 格式 supported/degraded/rejectedWith、`featureMatrix`（K04–K08 unsupported_capability、真实桌面/`.ai` unverified_external）、`noExternalResources/noBitmapRasterization/noExternalFonts/originalWriteEnabled=false`。
   - `__init__.py`、`README.md`。
5. 新增 `tests/vector/run_tests.py` 薄入口（仅 `__future__/os/subprocess/sys/pathlib`，无第一方导入）+ `tests/vector/README.md`；`tools/vector/run_vector_tests.py` 22 断言（B01–B08、R01、R01b、R02、K01_01–03、K02_01–03、K03_01–03、C01–C02）：在全新 `--workdir/scenes/k03-layout.json` 写合成两个链接图框场景（bars A、points B、标题形状）并校验 SHA-256/字节/未加载第三方画布模块；K01 框选闭区间边界/严格偏移、移动/锁比/自由/精确几何/12 类非法错误、多步 undo/redo/快照重开；K02 多画板/图层 z-order/跨画板移动/导出顺序/5 步 undo/redo、锁定对象/锁定图层保护/直接错误/解锁、6 种对齐/水平垂直分布/不足错误/`RecalcProbe` 0 通知；K03 更新 A 仅 A 内容变化、A 外框/面板行不变、B 对象与 SVG 组整段不变、probe 仅 A、provenance/冻结/9 类错误保留旧值、共享来源两文档独立版式/快照重开/布局 0 通知/刷新 1 通知；R 渲染确定性与 unsupported 矩阵；C 能力/外部未验。
6. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、既有测试、旧证据、正式应用源码、夹具；未下载/安装依赖；未启动 GUI/Illustrator；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **K02 测试误传 `add_shape(stroke=1)`**：`add_shape` 只接受 `style={fill,stroke,strokeWidth}`，测试调用导致 `TypeError: add_shape() got an unexpected keyword argument 'stroke'`。改为 `style={"stroke":"not-a-color"}` 验证 `validation_failed/invalid_style`；实现签名与样式校验未放宽。
2. **R01 隐藏对象/隐藏图层对象 ID 与顺序期望错误**：实际会话形状编号为 `shape-0001`（矩形）、`shape-0002`（锁定椭圆）、`shape-0003`（隐藏矩形）、`shape-0004`（隐藏图层矩形）、`shape-0005`（第二画板矩形）；初版把隐藏对象/隐藏图层对象当成 `shape-0004/shape-0003`，且 `layerOrder` 漏列隐藏图层 `layer-0003`。按实际 ID 修正断言：`skippedHiddenObjectIds=["shape-0003","shape-0004"]`、`skippedHiddenLayerIds=["layer-0003"]`、`layerOrder=["layer-0001","layer-0002","layer-0003"]`；适配器隐藏图层跳过逻辑未改。
3. **K01_02 椭圆中心锚点比例期望错误与“错误后快照”检查时机**：游离椭圆原始比例 40/80=0.5，宽度 80 锁比缩放后为 80×160，比例仍是 0.5，初版误期望 2.0；改为 0.5。另初版将错误操作后的快照比较写在后续成功变换之后才读取当前状态，导致“快照不变”误报；改为在错误批次后立即捕获 `snap_after_bad` 再与错误前快照比较。实现未改。
4. **K01_03 撤销栈包含 `add_shape` 自身**：初版只按 3 步变换设计 undo/redo，忽略 `add_shape` 也入栈，导致第 4 次 undo 移除形状、redo 顺序错位；重写验证为 4 次 undo（几何→缩放→移动→删除 add_shape）后第 5 次空栈错误，再 redo 4 次恢复各阶段并第 5 次空 redo 错误；快照重开在“移动后”状态（undo 栈含 add+move），重开后 undo 恢复到 add 后 base 几何 (10,10,100,50)。实现未改，验收覆盖更强。
5. **K02_01 重排/跨画板移动/撤销顺序期望**：初版把 `order_after_ro[0:2]` 当成 `shape-0005` 开头，但 `layer-0002` 重排到最底层之上后整体绘制顺序首项是 `shape-0002`；`list_a2 == []` 错误，因 `artboard-0002/layer-0004` 仍有 `shape-0004`；undo/redo 初版漏掉 `move_object` 一步。按实际层级修正：`order_after_ro=["shape-0002","shape-0005","shape-0001"]`、跨画板移动后 `["shape-0002","shape-0003","shape-0005","shape-0001"]`、原画板余 `shape-0004`；5 次 undo/redo 完整覆盖 reorder_layer/reorder_object/move_object/move_artboard/reorder_artboard，并核对归位与重做后位置（artboard 2 @1000,25、`shape-0003` 归属）。实现未改。
6. **K02_02 “错误不改变快照”比较时机**：初版在后续解锁/移动成功后才比较错误前快照，误报；改为在直接锁定错误批次后立即捕获 `snap_after_direct_errors` 再比较。锁定保护/错误码未改。
7. **K03_01 用 `get_object`（带 `effectiveLocked/effectiveVisible`）对比快照原始对象**：标题形状 `get_object` 含附加只读展示字段而快照 `objects` 不含，导致“标题不变”误报；改为更新前捕获 `get_object` 副本 `title_before` 再比较。帧/图框数据与渲染断言未放宽。
8. **K03_02 `KeyError: 'frame'` 与 probe 次数**：`prov_a`（`frame_provenance`）无 `frame` 子键，初版误用 `prov_a["frame"]["content"]`；改为更新 B 前捕获 A 对象 `fa_before_b_update` 并在更新 B 后整对象比较。另成功刷新次数应为 2 次（更新 B + 解冻后更新），初版误写 3；修正为 2，失败/冻结/锁定刷新均不通知、不改变快照。
9. **K03_03 独立会话帧 ID 与布局后的整份 SVG 比较**：两个独立会话首帧均为 `frame-0001/link-0001`（初版误期望 doc2 为 `frame-0002`）；修正 `d2` 帧 ID 期望。初始 `layout_unchanged` 要求整份 SVG 在“新增/重排图层”后完全不变，但导出图层组顺序变化是 K02 预期行为；改为核对图框对象、图框 SVG 组、另一文档快照/SVG、probe 0、`frameDataUpdateCount=0` 不变（并单独验证导出层级顺序变化）。实现/测试断言仍覆盖“更新图不改版面”。
10. **README 断言计数**：按 B8+R3+K01 3+K02 3+K03 3+C2=22 修正 README 为 22 条。

修正后 `tests/vector`：**22 PASS / 0 FAIL**，exit 0；A/B 新临时目录去 `ranAt` 后 02 JSON 一致、03–07 场景 JSON 一致。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/vector/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-K pass=22 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/m1/run_m1.py`：exit 0，6/6、215 断言。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/demo01` 35/0、`tests/demo02` 43/0 均 exit 0（既有代码/断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（244 文件/143 py/1 JS-TS、615 imports、170 解析边；layers adapters=37, contracts=51, core=11, editors=63, hosts=10, shell=7, tests=51, workers=14）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current MOD-K`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1338 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/Illustrator/SPSS/FlowJo/Origin/Office/WPS/Java/ImageJHelper 残留进程。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-vector-tests.json`、`02-vector-tests.txt`、`03-k01-selection-transform.json`、`04-k02-artboards-layers-locking.json`、`05-k03-data-layout-frames.json`、`06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-11-vector-layout-workspace.md`、`README.md`、`WORKLOG.md`。
- 渲染实测：R01 场景 SVG 3014 bytes，SHA-256 `5e10754a4cfe84ee756ade3cd9ac73cbaabdee7a335dd6a9c4c9e6854961bb98`，导出对象顺序 `shape-0001,frame-0001,frame-0002,shape-0002`，锁定对象 `shape-0002`，隐藏对象 `shape-0003,shape-0004`，隐藏图层 `layer-0003`，面板字母 `A/B<&`，bars=2、points=5；K03 A 更新 source v1→v2/binding v1→v2 后 B 组字符串与对象逐字段不变，A 外框/面板字母两行不变，A 组内容变化。

## 4. 未验与限制

- 真实 Adobe Illustrator 桌面软件、原生 `.ai/.ait/.pdf` 往返/可编辑原生图层、PDF/PNG/TIFF 导出、完整科学 SVG 特性、路径/锚点/贝塞尔/布尔（K04）、排字/字体替换/上下标（K05）、PDF/位图/完整 SVG（K06）、色彩管理/透明度/蒙版/裁切（K07）、`.ai` 原生往返（K08）、外部字体/字体替换、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）均未验；未下载/安装/启动 Illustrator 或任何 GUI，未读取/写入用户真实工程/字体/配置。
- 仅 rect/ellipse 轴对齐形状与 bars/points 数据图框；图框数据更新仅改 content/binding；`frameDataUpdateCount` 为累计诊断计数不随撤销递减；SVG 数字最多保留 6 位小数（仅渲染文本，会话浮点几何全精度）；`recalc_port` 仅成功的数据更新通知；布局/图层操作会改变整份 SVG 的图层组顺序（导出顺序预期行为），但不改变图框对象/内容/绑定/其他文档/统计重算通知。快照 JSON 由调用方保存，不新建存储层。

## 5. 交接与回退

- `tasks.json`：MOD-K 置 REVIEW（owner 我，工单 MOD-K-build-01，evidence 14 项，reviewer 空，current 保持 MOD-K），不置 DONE；既有 DONE 未改；`HANDOFF.md` 顶部已加 MOD-K 条目；`STATUS.md` 经 `check.py --sync`。
- 复核：全新临时目录串行运行 `tests/vector/run_tests.py`（预期 22/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/demo01/demo02、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-11、README/WORKLOG；确认无残留进程/外部依赖/GUI/Illustrator 且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/vector/`、`adapters/vector_render/`、`tests/vector/`、`tools/vector/`、`docs/workstation/evidence/MOD-K/`；恢复 `tasks.json` MOD-K 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先做两个有独立链接的图框」），删除 HANDOFF 顶部 MOD-K 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
