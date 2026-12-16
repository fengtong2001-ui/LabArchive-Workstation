# GAP-01 P1/P2 独立扩展子卡（06-p1p2-extension-cards）

> P1/P2 独立扩展子卡仅写入证据，不修改 tasks.json 的 34 项任务/依赖/状态/看板；是否立卡由主人/肥鱼决定。

总数：128（macOS arm64 63、Windows x64 65；P1 76、P2 52）。每张子卡对应一条未达标 P1/P2 能力在某平台的独立任务，稳定 ID 格式 `GAP-EXT-<profileSlug>-<catalogId>-<platform>`。

## 平台：macos-arm64（63 张）

### Excel（5 张）

#### GAP-EXT-excel-A04-macos-arm64
- 对应 catalog：`A04`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：筛选排序｜隐藏部分行后按多列排序｜整行记录的身份与公式跟随，筛选可清除
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`editors/grid/README.md`
- 差距原因：筛选与多列排序未实现：editors/grid README 明确不支持筛选/排序；本卡未运行 A04 用例。
- 依赖/前置：MOD-A
- 建议验收标准：通过条件：整行记录的身份与公式跟随，筛选可清除；覆盖操作：隐藏部分行后按多列排序；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：筛选排序行为与真实 Excel/WPS 对拍未验。

#### GAP-EXT-excel-A05-macos-arm64
- 对应 catalog：`A05`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：样式与打印｜调整边框、数值格式、冻结窗格及分页｜重开后样式、视图与打印区域一致
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`editors/grid/README.md`
- 差距原因：样式、冻结窗格、分页与打印未实现：grid 模型无单元格样式/视图/打印模型；xlsx 适配器对样式/合并/冻结等显式 unsupported_capability。
- 依赖/前置：MOD-A
- 建议验收标准：通过条件：重开后样式、视图与打印区域一致；覆盖操作：调整边框、数值格式、冻结窗格及分页；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：重开后样式/视图/打印一致性与真实 Excel/WPS 未验。

#### GAP-EXT-excel-A06-macos-arm64
- 对应 catalog：`A06`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：透视与图表｜按组汇总，追加样本并刷新关联图｜总数、分组标签和系列引用一致
- 当前证据：`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`editors/grid/README.md`
- 差距原因：透视表与图表未实现：grid README 明确不支持图表/透视；无分组汇总、样本追加刷新与系列引用模型。
- 依赖/前置：MOD-A
- 建议验收标准：通过条件：总数、分组标签和系列引用一致；覆盖操作：按组汇总，追加样本并刷新关联图；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Excel/WPS 透视与图表刷新未验。

#### GAP-EXT-excel-A07-macos-arm64
- 对应 catalog：`A07`（Excel，P2，模块 A，交付任务 MOD-A，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：数据工具｜分列、去重、校验和条件格式｜预览受影响行，取消不改，保存再读语义一致
- 当前证据：`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`editors/grid/README.md`
- 差距原因：数据工具（分列、去重、校验、条件格式）未实现，未运行 A07 用例。
- 依赖/前置：MOD-A
- 建议验收标准：通过条件：预览受影响行，取消不改，保存再读语义一致；覆盖操作：分列、去重、校验和条件格式；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Excel/WPS 数据工具行为未验。

#### GAP-EXT-excel-A08-macos-arm64
- 对应 catalog：`A08`（Excel，P2，模块 A，交付任务 MOD-A，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：高级工作簿｜动态数组、外部连接和含宏样本分级测试｜溢出与断链可见，未识别部件保留，宏默认不执行
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`editors/grid/README.md`
- 差距原因：高级工作簿（动态数组、外部连接、宏）未实现：xlsx 适配器对宏 vbaProject/外部连接/数组公式/未知样式部件显式拒绝；无宏执行。
- 依赖/前置：MOD-A
- 建议验收标准：通过条件：溢出与断链可见，未识别部件保留，宏默认不执行；覆盖操作：动态数组、外部连接和含宏样本分级测试；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Excel 动态数组/外部连接/宏工作簿往返未验。

### WPS（5 张）

#### GAP-EXT-wps-B04-macos-arm64
- 对应 catalog：`B04`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：演示编辑｜移动幻灯片，切换版式，编辑占位符｜缩略图、顺序和内容在重开后匹配
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`、`editors/slides/README.md`
- 差距原因：MOD-G 提供页面插入/复制/拖动/备注与对象编辑（G01–G02），但 WPS B04 无独立组合断言，且版式切换/母版主题编辑（slides.master_theme）显式 unsupported，占位符版式切换未实现。
- 依赖/前置：MOD-B、MOD-G
- 建议验收标准：通过条件：缩略图、顺序和内容在重开后匹配；覆盖操作：移动幻灯片，切换版式，编辑占位符；实现版式切换与占位符编辑并新增 B04 组合断言；真实 WPS 演示副本重开复核。
- 未验项：WPS 演示真实重开、版式切换与缩略图/备注核对未验。

#### GAP-EXT-wps-B05-macos-arm64
- 对应 catalog：`B05`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：共享数据｜从表格粘贴链接至文字和演示｜一次改数同时影响两个动态对象
- 当前证据：`core/links/README.md`、`demo/s1/README.md`、`demo/s2/README.md`、`demo/s3/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`
- 差距原因：已有 LINK-01 引用/冻结协议、S1 表格→文档动态字段/图及 S3/S4 同源组版/引文用例；但 WPS 专属“表格粘贴链接至文字与演示，一次改数同时影响两个动态对象”未形成/运行 B05 用例，无法按 B05 通过。
- 依赖/前置：LINK-01、MOD-A、MOD-B、MOD-F、MOD-G
- 建议验收标准：通过条件：一次改数同时影响两个动态对象；覆盖操作：从表格粘贴链接至文字和演示；新增 B05 组合夹具：表格选区粘贴链接到文字和演示两对象，改源一次仅两动态对象同批刷新并有撤销/冻结隔离；真实 WPS 重开复核。
- 未验项：WPS 文字+演示两动态对象同批刷新与真实重开未验。

#### GAP-EXT-wps-B06-macos-arm64
- 对应 catalog：`B06`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：Office 往返｜对 DOCX、XLSX、PPTX 各做单点修改｜WPS 重开无修复提示，未编辑部分保持
- 当前证据：`adapters/doc_formats/README.md`、`adapters/grid_formats/README.md`、`adapters/slide_formats/README.md`、`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/07-external-wps-reopen-unverified.json`
- 差距原因：DOCX/XLSX/PPTX 仅有内部 OOXML 子集适配器往返（且受各自部件/元素拒绝矩阵限制），真实 WPS 重开无修复提示/未编辑部件保持未验证：wps_config 外部报告 verified=false，三组件 *.external.reopen 显式 unsupported_capability/external_wps_unverified。
- 依赖/前置：MOD-A、MOD-B、MOD-F、MOD-G
- 建议验收标准：通过条件：WPS 重开无修复提示，未编辑部分保持；覆盖操作：对 DOCX、XLSX、PPTX 各做单点修改；在批准的隔离桌面会话以真实 WPS 打开三格式合成副本，记录修复提示/未编辑部件/差异与回退。
- 未验项：真实 WPS 文字/表格/演示重开 DOCX/XLSX/PPTX 且无修复提示未验。

#### GAP-EXT-wps-B07-macos-arm64
- 对应 catalog：`B07`（WPS，P2，模块 B，交付任务 MOD-B，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：私有格式｜分别盘点 WPS、ET、DPS 导入编辑与写回｜按方向独立核验，转换损失及只读明确展示
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`
- 差距原因：WPS 私有格式（.wps/.et/.dps）导入编辑/写回未实现：wps_config 显式 wps_private_format_unsupported。
- 依赖/前置：MOD-B
- 建议验收标准：通过条件：按方向独立核验，转换损失及只读明确展示；覆盖操作：分别盘点 WPS、ET、DPS 导入编辑与写回；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：WPS/ET/DPS 各方向真实往返未验。

#### GAP-EXT-wps-B08-macos-arm64
- 对应 catalog：`B08`（WPS，P2，模块 B，交付任务 MOD-B，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：模板与输出｜套模板后打印、导出 PDF 和批量另存｜标题、图表、页序及中文字体均可复核
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`
- 差距原因：模板、打印、PDF 导出、批量另存与中文字体核对未实现，明确的 GUI-only/外部依赖范围未启动。
- 依赖/前置：MOD-B
- 建议验收标准：通过条件：标题、图表、页序及中文字体均可复核；覆盖操作：套模板后打印、导出 PDF 和批量另存；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 WPS 打印/PDF/模板与字体输出未验。

### Prism（5 张）

#### GAP-EXT-prism-C04-macos-arm64
- 对应 catalog：`C04`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：分组数据｜建立 Grouped、XY、重复值子列｜组与子列映射明确，配对错位时拒绝计算
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`editors/prism/README.md`
- 差距原因：Grouped、XY、重复值子列未实现；无分组/子列映射/配对错位拒绝模型。
- 依赖/前置：MOD-C
- 建议验收标准：通过条件：组与子列映射明确，配对错位时拒绝计算；覆盖操作：建立 Grouped、XY、重复值子列；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Prism 分组表与子列对拍未验。

#### GAP-EXT-prism-C05-macos-arm64
- 对应 catalog：`C05`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：方差分析｜对固定样本进行单、双因素与多重比较｜核对自由度、比较族、校正方法和调整后 P 值
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`editors/prism/README.md`、`workers/stats/README.md`
- 差距原因：方差分析、单/双因素与多重比较未实现；workers/stats 仅独立双样本 t 检验。
- 依赖/前置：MOD-C、workers/stats
- 建议验收标准：通过条件：核对自由度、比较族、校正方法和调整后 P 值；覆盖操作：对固定样本进行单、双因素与多重比较；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Prism 方差分析与多重比较基准未验。

#### GAP-EXT-prism-C06-macos-arm64
- 对应 catalog：`C06`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：布局导出｜组合多图、误差线、显著性标记，输出 SVG｜坐标与误差定义一致，放大后矢量清晰
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`editors/prism/README.md`
- 差距原因：多图组合、误差线、显著性标记与 SVG 导出未实现；无 SVG/矢量导出管线。
- 依赖/前置：MOD-C
- 建议验收标准：通过条件：坐标与误差定义一致，放大后矢量清晰；覆盖操作：组合多图、误差线、显著性标记，输出 SVG；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Prism 版式导出与矢量放大清晰度未验。

#### GAP-EXT-prism-C07-macos-arm64
- 对应 catalog：`C07`（Prism，P2，模块 C，交付任务 MOD-C，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：曲线拟合｜设置初值、约束和权重进行非线性回归｜比对参数和区间，未收敛不能显示为成功
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`editors/prism/README.md`
- 差距原因：非线性曲线拟合（初值、约束、权重、收敛诊断）未实现。
- 依赖/前置：MOD-C
- 建议验收标准：通过条件：比对参数和区间，未收敛不能显示为成功；覆盖操作：设置初值、约束和权重进行非线性回归；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Prism 非线性拟合与基准未验。

#### GAP-EXT-prism-C08-macos-arm64
- 对应 catalog：`C08`（Prism，P2，模块 C，交付任务 MOD-C，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：生存分析｜录入时间、删失标志与分组｜风险集、截尾标记及约定检验与基准一致
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`editors/prism/README.md`
- 差距原因：生存分析（时间、删失、分组、风险集与检验）未实现。
- 依赖/前置：MOD-C
- 建议验收标准：通过条件：风险集、截尾标记及约定检验与基准一致；覆盖操作：录入时间、删失标志与分组；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Prism 生存分析与基准未验。

### ImageJ（5 张）

#### GAP-EXT-imagej-D04-ImageJ-macos-arm64
- 对应 catalog：`D04-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：通道与堆栈｜切换 Z、时间和通道后复制选区｜结果保存真实维度，跨帧切换无串图
- 当前证据：`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：ImageJ 通道与堆栈切换未实现：imagej-classic 仅默认 frame=0/channel=0，非 0 显式 unsupported_capability；无跨帧像素加载与选区复制防串图。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：结果保存真实维度，跨帧切换无串图；覆盖操作：切换 Z、时间和通道后复制选区；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 ImageJ 堆栈/通道切换与结果维度未验。

#### GAP-EXT-imagej-D05-ImageJ-macos-arm64
- 对应 catalog：`D05-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：阈值与掩膜｜设上下限，预览后提交到派生图层｜边界像素和掩膜数量可复核，可撤销
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：helper P03 验证 ImageJ 阈值 100–255 像素统计与 ParticleAnalyzer 颗粒分析，但编辑器会话无阈值上下限预览、派生图层提交/撤销工作流，D05 不计通过。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：边界像素和掩膜数量可复核，可撤销；覆盖操作：设上下限，预览后提交到派生图层；实现阈值上下限预览、派生图层提交/撤销与边界像素计数断言。
- 未验项：真实 ImageJ 阈值交互、掩膜提交与结果复核未验。

#### GAP-EXT-imagej-D06-ImageJ-macos-arm64
- 对应 catalog：`D06-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：批处理｜对两个目录下同名图运行同一处理链｜输出均带来源，取消不留半完成正式结果
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`
- 差距原因：批处理（同名目录处理链、取消与来源追踪）未实现；无批处理队列/取消/输出目录模型。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：输出均带来源，取消不留半完成正式结果；覆盖操作：对两个目录下同名图运行同一处理链；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 ImageJ/Fiji 批处理与取消行为未验。

#### GAP-EXT-imagej-D07-ImageJ-macos-arm64
- 对应 catalog：`D07-ImageJ`（ImageJ，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：宏与插件｜以受控样例评估指定插件和脚本参数｜缺少插件提示版本，不执行未知脚本
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`
- 差距原因：宏与插件评估未实现：适配器明确不执行宏/未知脚本，无插件版本评估/缺失插件提示模型；仅具备安全拒绝。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：缺少插件提示版本，不执行未知脚本；覆盖操作：以受控样例评估指定插件和脚本参数；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 ImageJ 宏/插件兼容与缺失报告未验。

#### GAP-EXT-imagej-D08-ImageJ-macos-arm64
- 对应 catalog：`D08-ImageJ`（ImageJ，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：复合组图｜合并通道、标尺、标注后导出图版｜保留处理历史，标尺随输出分辨率正确缩放
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`
- 差距原因：复合组图（合并通道、标尺、标注、历史与分辨率缩放导出）未实现。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：保留处理历史，标尺随输出分辨率正确缩放；覆盖操作：合并通道、标尺、标注后导出图版；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 ImageJ 复合图版与标尺导出未验。

### Fiji（5 张）

#### GAP-EXT-fiji-D04-Fiji-macos-arm64
- 对应 catalog：`D04-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：通道与堆栈｜切换 Z、时间和通道后复制选区｜结果保存真实维度，跨帧切换无串图
- 当前证据：`docs/workstation/evidence/MOD-D/MOD-D-build-01/05-d03-calibration-profiles.json`、`editors/image/README.md`、`tests/image/README.md`
- 差距原因：fiji 内部配置档支持记录非负 frame/channel 索引并随 ROI 结果行/locate_result 保存（set_stack_position(2,1) 断言通过）；但明确不实现真实堆栈像素加载、跨帧切图或复制选区防串图，且真实 Fiji 未验，故 D04 不计通过。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：结果保存真实维度，跨帧切换无串图；覆盖操作：切换 Z、时间和通道后复制选区；实现真实多帧/通道像素加载与跨帧选区复制测试，并以真实 Fiji 复核。
- 未验项：真实 Fiji 堆栈加载/通道切换/跨帧复制未验。

#### GAP-EXT-fiji-D05-Fiji-macos-arm64
- 对应 catalog：`D05-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：阈值与掩膜｜设上下限，预览后提交到派生图层｜边界像素和掩膜数量可复核，可撤销
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：helper P03 有阈值与颗粒分析能力，但无阈值掩膜提交派生图层/撤销工作流；真实 Fiji 未安装/未验，D05 不计通过。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：边界像素和掩膜数量可复核，可撤销；覆盖操作：设上下限，预览后提交到派生图层；同 ImageJ 实现掩膜工作流，并在真实 Fiji 中验证掩膜边界与撤销。
- 未验项：真实 Fiji 阈值/掩膜与撤销未验。

#### GAP-EXT-fiji-D06-Fiji-macos-arm64
- 对应 catalog：`D06-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：批处理｜对两个目录下同名图运行同一处理链｜输出均带来源，取消不留半完成正式结果
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`
- 差距原因：Fiji 批处理/宏队列/取消与来源追踪未实现。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：输出均带来源，取消不留半完成正式结果；覆盖操作：对两个目录下同名图运行同一处理链；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Fiji 批处理、宏与取消行为未验。

#### GAP-EXT-fiji-D07-Fiji-macos-arm64
- 对应 catalog：`D07-Fiji`（Fiji，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：宏与插件｜以受控样例评估指定插件和脚本参数｜缺少插件提示版本，不执行未知脚本
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`
- 差距原因：Fiji 插件/宏评估与受控参数执行未实现；不执行未知脚本，真实 Fiji 未安装。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：缺少插件提示版本，不执行未知脚本；覆盖操作：以受控样例评估指定插件和脚本参数；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Fiji 插件/宏与版本依赖未验。

#### GAP-EXT-fiji-D08-Fiji-macos-arm64
- 对应 catalog：`D08-Fiji`（Fiji，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：复合组图｜合并通道、标尺、标注后导出图版｜保留处理历史，标尺随输出分辨率正确缩放
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md`
- 差距原因：Fiji 复合组图/合并通道/标尺标注导出未实现。
- 依赖/前置：MOD-D
- 建议验收标准：通过条件：保留处理历史，标尺随输出分辨率正确缩放；覆盖操作：合并通道、标尺、标注后导出图版；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Fiji 复合图版与标尺导出未验。

### Origin（5 张）

#### GAP-EXT-origin-E04-macos-arm64
- 对应 catalog：`E04`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：多图组合｜叠加两个图层并共享 X 轴｜只同步指定坐标轴，系列颜色及图例保留
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：多图叠加/共享 X 轴联动未实现（profiles 显式 unsupported）；仅单绘图区多图层基础隔离。
- 依赖/前置：MOD-E
- 建议验收标准：通过条件：只同步指定坐标轴，系列颜色及图例保留；覆盖操作：叠加两个图层并共享 X 轴；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Origin 多图叠加与共享轴联动未验。

#### GAP-EXT-origin-E05-macos-arm64
- 对应 catalog：`E05`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：矩阵图｜带空值的矩阵生成热图和等高线｜方向、刻度和缺失区域与参照一致
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：矩阵图、热图和等高线未实现（显式 unsupported）。
- 依赖/前置：MOD-E
- 建议验收标准：通过条件：方向、刻度和缺失区域与参照一致；覆盖操作：带空值的矩阵生成热图和等高线；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Origin 矩阵图与空值/色标行为未验。

#### GAP-EXT-origin-E06-macos-arm64
- 对应 catalog：`E06`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：拟合操作｜选择权重、限制区间、输出残差表｜记录拟合范围、参数和排除原因
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/05-e03-linear-fit.json`、`editors/plots/README.md`、`editors/plots/profiles.py`、`workers/plots/README.md`
- 差距原因：支持线性最小二乘子集：正权重、闭区间 xRange、逐点排除原因、完整残差表与拟合记录；但 profiles 明确 E06 为 limited_degradation（仅线性拟合，不含非线性/多项式/鲁棒/置信带），故 E06 不计通过。
- 依赖/前置：MOD-E、workers/plots
- 建议验收标准：通过条件：记录拟合范围、参数和排除原因；覆盖操作：选择权重、限制区间、输出残差表；实现非线性/多项式/鲁棒与置信带拟合或收敛基准并对照独立参考；真实 Origin 样本复核。
- 未验项：真实 Origin 完整拟合操作/权重/约束/置信带对照未验。

#### GAP-EXT-origin-E07-macos-arm64
- 对应 catalog：`E07`（Origin，P2，模块 E，交付任务 MOD-E，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：模板与批图｜保存图模板并应用到其他工作表｜重绑列角色，原图保持原数据
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：图模板保存与批量应用未实现（显式 unsupported）。
- 依赖/前置：MOD-E
- 建议验收标准：通过条件：重绑列角色，原图保持原数据；覆盖操作：保存图模板并应用到其他工作表；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Origin 模板套用与批量图未验。

#### GAP-EXT-origin-E08-macos-arm64
- 对应 catalog：`E08`（Origin，P2，模块 E，交付任务 MOD-E，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：三维与交换｜构建曲面并评估原生工程往返｜视角和矩阵可还原，格式差异单独登记
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：三维曲面与原生 Origin 工程交换未实现，真实 Origin/GUI 未验。
- 依赖/前置：MOD-E
- 建议验收标准：通过条件：视角和矩阵可还原，格式差异单独登记；覆盖操作：构建曲面并评估原生工程往返；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Origin 三维与 .opj/.opju 往返未验。

### Word（5 张）

#### GAP-EXT-word-F04-macos-arm64
- 对应 catalog：`F04`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：页面设置｜分节、页眉页脚、页码及横向页面｜原软件重开页序与节设置匹配
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`、`editors/document/README.md`
- 差距原因：仅有单一 header1 页眉部件、显式分页块与行数分页估算；无分节、页脚、页码、横向页面，DOCX 适配器不完整支持节/页眉页脚/外部重开，故 F04 不计通过。
- 依赖/前置：MOD-F
- 建议验收标准：通过条件：原软件重开页序与节设置匹配；覆盖操作：分节、页眉页脚、页码及横向页面；扩展 DocumentSession 与 DOCX 部件支持分节/页眉页脚/页码/横向节并断言重开；真实 Word 复核。
- 未验项：真实 Word 分节/页眉页脚/页码/横向页面重开未验。

#### GAP-EXT-word-F05-macos-arm64
- 对应 catalog：`F05`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：审阅｜添加批注，开启修订，接受再撤销｜作者、范围、回复与修订不串段
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/03-f01-text-style-pagination.json`、`editors/document/README.md`
- 差距原因：仅支持单条段落级批注 add_comment；无修订模式/接受拒绝/回复/作者范围管理，DOCX 修订元素显式 unsupported_capability，故 F05 不计通过。
- 依赖/前置：MOD-F
- 建议验收标准：通过条件：作者、范围、回复与修订不串段；覆盖操作：添加批注，开启修订，接受再撤销；实现批注回复/范围与修订追踪/接受拒绝及 DOCX 部件往返；真实 Word 审阅复核。
- 未验项：真实 Word 修订/批注/审阅窗格重开未验。

#### GAP-EXT-word-F06-macos-arm64
- 对应 catalog：`F06`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：引用与目录｜插引文、图注、目录及交叉引用｜移动段落后编号和参考文献可同步更新
- 当前证据：`demo/s2/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/05-f03-graph-images.json`、`editors/document/README.md`、`editors/references/README.md`
- 差距原因：图注/书签与 MOD-J CitationPort 引文展示段落可用；但无 Word 自动目录(TOC)、交叉引用自动更新与原生引文域，故 F06 不计通过。
- 依赖/前置：MOD-F、MOD-J
- 建议验收标准：通过条件：移动段落后编号和参考文献可同步更新；覆盖操作：插引文、图注、目录及交叉引用；实现稳定段落的目录/交叉引用/引文锚点与重排更新，并验证 DOCX 往返；真实 Word 复核。
- 未验项：真实 Word 引文域/目录/交叉引用重排更新未验。

#### GAP-EXT-word-F07-macos-arm64
- 对应 catalog：`F07`（Word，P2，模块 F，交付任务 MOD-F，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：复杂排版｜嵌套表格、浮动对象、脚注和公式｜位置差异可量化，缺字体明确提醒
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`、`editors/document/README.md`
- 差距原因：复杂排版（嵌套表格、浮动对象、脚注、公式）未实现；适配器对嵌套表格/脚注等显式拒绝。
- 依赖/前置：MOD-F
- 建议验收标准：通过条件：位置差异可量化，缺字体明确提醒；覆盖操作：嵌套表格、浮动对象、脚注和公式；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Word 复杂排版与渲染差异量化未验。

#### GAP-EXT-word-F08-macos-arm64
- 对应 catalog：`F08`（Word，P2，模块 F，交付任务 MOD-F，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：长文处理｜打开长论文，刷新字段并导出 PDF｜无丢页、空白图或旧值冒充新结果
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`
- 差距原因：长文处理、全字段刷新与 PDF 导出未实现；无 PDF 导出器/长文分页与性能/内存基准。
- 依赖/前置：MOD-F
- 建议验收标准：通过条件：无丢页、空白图或旧值冒充新结果；覆盖操作：打开长论文，刷新字段并导出 PDF；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实长论文打开/刷新/导出 PDF 与无丢页未验。

### PowerPoint（5 张）

#### GAP-EXT-powerpoint-G04-macos-arm64
- 对应 catalog：`G04`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：母版与版式｜更换主题、版式和占位符｜局部覆盖样式和页面比例保留
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`editors/slides/README.md`
- 差距原因：母版/版式/主题切换与占位符编辑未实现；PPTX 适配器仅包含最小母版/版式部件用于结构往返。
- 依赖/前置：MOD-G
- 建议验收标准：通过条件：局部覆盖样式和页面比例保留；覆盖操作：更换主题、版式和占位符；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 PowerPoint 主题/版式/占位符交互未验。

#### GAP-EXT-powerpoint-G05-macos-arm64
- 对应 catalog：`G05`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：放映与备注｜从当前页放映，切至演讲者视图｜观众视图不含备注，退出回到原页
- 当前证据：`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`editors/slides/README.md`
- 差距原因：放映、演讲者视图与备注视图未实现。
- 依赖/前置：MOD-G
- 建议验收标准：通过条件：观众视图不含备注，退出回到原页；覆盖操作：从当前页放映，切至演讲者视图；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 PowerPoint 放映/演讲者视图未验。

#### GAP-EXT-powerpoint-G06-macos-arm64
- 对应 catalog：`G06`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：表格与图片｜裁切图片并修改表格行列｜裁切可恢复，表格结构保持
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`editors/slides/README.md`
- 差距原因：图片裁切与原生表格行列编辑未实现；适配器只能嵌入完整 PNG，不能编辑表格/裁切。
- 依赖/前置：MOD-G
- 建议验收标准：通过条件：裁切可恢复，表格结构保持；覆盖操作：裁切图片并修改表格行列；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 PowerPoint 图片裁切与表格编辑未验。

#### GAP-EXT-powerpoint-G07-macos-arm64
- 对应 catalog：`G07`（PowerPoint，P2，模块 G，交付任务 MOD-G，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：动画与切换｜设进入顺序、触发方式和切页时长｜原软件中顺序、时机与基准一致
- 当前证据：`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`editors/slides/README.md`
- 差距原因：动画进入顺序、触发方式与切页时长未实现。
- 依赖/前置：MOD-G
- 建议验收标准：通过条件：原软件中顺序、时机与基准一致；覆盖操作：设进入顺序、触发方式和切页时长；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 PowerPoint 动画/切换时间轴未验。

#### GAP-EXT-powerpoint-G08-macos-arm64
- 对应 catalog：`G08`（PowerPoint，P2，模块 G，交付任务 MOD-G，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：媒体与交换｜嵌入短媒体，离线迁移后导出｜缺失媒体可见，未改部件不丢失
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`editors/slides/README.md`
- 差距原因：媒体嵌入与离线迁移交换未实现；宏/音视频/嵌入部件在适配器显式拒绝或未验证。
- 依赖/前置：MOD-G
- 建议验收标准：通过条件：缺失媒体可见，未改部件不丢失；覆盖操作：嵌入短媒体，离线迁移后导出；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 PowerPoint 媒体与离线交换未验。

### FlowJo（5 张）

#### GAP-EXT-flowjo-H04-macos-arm64
- 对应 catalog：`H04`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：坐标变换｜切换线性、对数和指定的变换配置｜显示与原值可反查，零及负值处理有记录
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：线性/对数/双指数坐标变换未实现（profiles 显式 unsupported）；仅原始数值散点/门与显示原值。
- 依赖/前置：MOD-H
- 建议验收标准：通过条件：显示与原值可反查，零及负值处理有记录；覆盖操作：切换线性、对数和指定的变换配置；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 FlowJo 坐标变换与显示/原值反查未验。

#### GAP-EXT-flowjo-H05-macos-arm64
- 对应 catalog：`H05`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：分组与批量｜把模板应用于多个合成样本｜字段不匹配时暂停，不静默套用错误映射
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：模板分组与多样本批处理未实现；无字段不匹配暂停/错误映射防护。
- 依赖/前置：MOD-H
- 建议验收标准：通过条件：字段不匹配时暂停，不静默套用错误映射；覆盖操作：把模板应用于多个合成样本；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 FlowJo 模板批处理未验。

#### GAP-EXT-flowjo-H06-macos-arm64
- 对应 catalog：`H06`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：补偿数据｜读取已知矩阵及标注过的合成基准｜通道顺序、变换结果及版本可独立比对
- 当前证据：`adapters/flow_formats/README.md`、`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`editors/events/README.md`
- 差距原因：补偿矩阵读取/应用未实现：flow_formats 解析器显式拒绝 $SPILLOVER/$COMP 补偿关键字（unsupported_capability），无补偿基准对照。
- 依赖/前置：MOD-H
- 建议验收标准：通过条件：通道顺序、变换结果及版本可独立比对；覆盖操作：读取已知矩阵及标注过的合成基准；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 FlowJo 补偿计算与合成基准未验。

#### GAP-EXT-flowjo-H07-macos-arm64
- 对应 catalog：`H07`（FlowJo，P2，模块 H，交付任务 MOD-H，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：工作区交换｜保存层级后移动目录，再重连并重开｜路径变化不导致同名误连，差异有报告
- 当前证据：`adapters/flow_formats/README.md`、`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`editors/events/README.md`
- 差距原因：原生工作区移动目录/重连/重开未实现；仅有内部合成清单导入，不解析/写出 .wsp。
- 依赖/前置：MOD-H
- 建议验收标准：通过条件：路径变化不导致同名误连，差异有报告；覆盖操作：保存层级后移动目录，再重连并重开；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 FlowJo 工作区移动重连与同名不误连未验。

#### GAP-EXT-flowjo-H08-macos-arm64
- 对应 catalog：`H08`（FlowJo，P2，模块 H，交付任务 MOD-H，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：布局与扩展｜组合图窗并重放固定扩展结果｜参数与数据集版本保留，缺扩展时显示快照
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：多图窗布局与固定扩展结果重放未实现。
- 依赖/前置：MOD-H
- 建议验收标准：通过条件：参数与数据集版本保留，缺扩展时显示快照；覆盖操作：组合图窗并重放固定扩展结果；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 FlowJo 布局与插件扩展结果未验。

### SPSS（5 张）

#### GAP-EXT-spss-I04-macos-arm64
- 对应 catalog：`I04`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：交叉表｜对固定分类数据生成列联表与检验｜行列合计、分母及期望数符合基准
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`editors/statistics/README.md`、`editors/statistics/profiles.py`
- 差距原因：交叉表与列联检验未实现（profiles 显式 unsupported I04）。
- 依赖/前置：MOD-I
- 建议验收标准：通过条件：行列合计、分母及期望数符合基准；覆盖操作：对固定分类数据生成列联表与检验；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 SPSS 交叉表与检验未验。

#### GAP-EXT-spss-I05-macos-arm64
- 对应 catalog：`I05`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：模型分析｜执行线性及逻辑回归｜系数、标准误、区间和警告逐项比对
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`editors/statistics/README.md`、`workers/statistics/README.md`
- 差距原因：线性与逻辑回归未实现（I05 unsupported）。
- 依赖/前置：MOD-I
- 建议验收标准：通过条件：系数、标准误、区间和警告逐项比对；覆盖操作：执行线性及逻辑回归；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 SPSS 回归模型与基准未验。

#### GAP-EXT-spss-I06-macos-arm64
- 对应 catalog：`I06`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：语法重放｜由对话框生成语句，在新会话重放｜输入版本一致时输出相符，不支持语法显式报错
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`editors/statistics/README.md`
- 差距原因：SPSS 语法生成与重放未实现（I06 unsupported）。
- 依赖/前置：MOD-I
- 建议验收标准：通过条件：输入版本一致时输出相符，不支持语法显式报错；覆盖操作：由对话框生成语句，在新会话重放；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 SPSS 语法重放未验。

#### GAP-EXT-spss-I07-macos-arm64
- 对应 catalog：`I07`（SPSS，P2，模块 I，交付任务 MOD-I，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：复杂设计｜组合权重、分组、重复测量样本｜范围和分母记录完整，失败有诊断
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`editors/statistics/README.md`、`editors/statistics/profiles.py`
- 差距原因：权重、分组与重复测量等复杂设计未实现（I07 unsupported）。
- 依赖/前置：MOD-I
- 建议验收标准：通过条件：范围和分母记录完整，失败有诊断；覆盖操作：组合权重、分组、重复测量样本；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 SPSS 复杂设计与分母/诊断未验。

#### GAP-EXT-spss-I08-macos-arm64
- 对应 catalog：`I08`（SPSS，P2，模块 I，交付任务 MOD-I，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：格式交换｜含中文标签、日期和缺失值的文件往返｜字典与底层值保持，特殊编码列入差异
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`editors/statistics/README.md`
- 差距原因：SAV/ZSAV/输出格式交换未实现（I08 unsupported）；无原生文件/输出查看器读写。
- 依赖/前置：MOD-I
- 建议验收标准：通过条件：字典与底层值保持，特殊编码列入差异；覆盖操作：含中文标签、日期和缺失值的文件往返；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 SPSS 文件与编码/中文标签/缺失值往返未验。

### EndNote（4 张）

#### GAP-EXT-endnote-J05-EndNote-macos-arm64
- 对应 catalog：`J05-EndNote`（EndNote，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：附件批注｜给附件页面加批注并插入笔记｜回跳至正确文档和页码，附件失联有提醒
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：PDF 附件批注与笔记未实现（references.pdf_annotations unsupported）；不能回跳 PDF 页面或插入笔记。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：回跳至正确文档和页码，附件失联有提醒；覆盖操作：给附件页面加批注并插入笔记；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero PDF 附件批注与回跳未验。

#### GAP-EXT-endnote-J06-EndNote-macos-arm64
- 对应 catalog：`J06-EndNote`（EndNote，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：分类检索｜建立分组、标签和可保存筛选｜同一条目多处显示，删除分类不删条目
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`editors/references/README.md`、`editors/references/session.py`
- 差距原因：collections/tags 与删除分类不删条目、search_entries 即席查询可用（J02_01/03 部分覆盖）；但“可保存筛选”（持久化 saved search/多维筛选定义）未实现，故 J06 不计通过。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：同一条目多处显示，删除分类不删条目；覆盖操作：建立分组、标签和可保存筛选；实现可保存搜索定义、重开保留、删除分类不删条目断言；真实桌面库复核。
- 未验项：真实 EndNote/Zotero 分组/保存搜索界面与库未验。

#### GAP-EXT-endnote-J07-EndNote-macos-arm64
- 对应 catalog：`J07-EndNote`（EndNote，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：原生库迁移｜在库副本测试条目与文档域的导入导出｜不可迁移字段与数量明确，源库不变
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：原生库迁移/Word 引文域导入导出未实现（references.native_library_migration unsupported）；.enl/.enlp/.sqlite 或 zotero.sqlite 未解析/写出。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：不可迁移字段与数量明确，源库不变；覆盖操作：在库副本测试条目与文档域的导入导出；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero 原生库与 Word 域往返未验。

#### GAP-EXT-endnote-J08-EndNote-macos-arm64
- 对应 catalog：`J08-EndNote`（EndNote，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：跨设备差异｜在两个离线副本更改同一元数据｜冲突可比较并恢复，未经配置不联网
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：跨设备离线副本冲突比较/恢复与同步未实现；无多副本元数据差异比较、冲突合并，云同步/登录未实现/未验。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：冲突可比较并恢复，未经配置不联网；覆盖操作：在两个离线副本更改同一元数据；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero 跨设备同步冲突与离线恢复未验。

### Zotero（4 张）

#### GAP-EXT-zotero-J05-Zotero-macos-arm64
- 对应 catalog：`J05-Zotero`（Zotero，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：附件批注｜给附件页面加批注并插入笔记｜回跳至正确文档和页码，附件失联有提醒
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：PDF 附件批注与笔记未实现（references.pdf_annotations unsupported）；不能回跳 PDF 页面或插入笔记。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：回跳至正确文档和页码，附件失联有提醒；覆盖操作：给附件页面加批注并插入笔记；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero PDF 附件批注与回跳未验。

#### GAP-EXT-zotero-J06-Zotero-macos-arm64
- 对应 catalog：`J06-Zotero`（Zotero，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：分类检索｜建立分组、标签和可保存筛选｜同一条目多处显示，删除分类不删条目
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`editors/references/README.md`、`editors/references/session.py`
- 差距原因：collections/tags 与删除分类不删条目、search_entries 即席查询可用（J02_01/03 部分覆盖）；但“可保存筛选”（持久化 saved search/多维筛选定义）未实现，故 J06 不计通过。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：同一条目多处显示，删除分类不删条目；覆盖操作：建立分组、标签和可保存筛选；实现可保存搜索定义、重开保留、删除分类不删条目断言；真实桌面库复核。
- 未验项：真实 EndNote/Zotero 分组/保存搜索界面与库未验。

#### GAP-EXT-zotero-J07-Zotero-macos-arm64
- 对应 catalog：`J07-Zotero`（Zotero，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：原生库迁移｜在库副本测试条目与文档域的导入导出｜不可迁移字段与数量明确，源库不变
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：原生库迁移/Word 引文域导入导出未实现（references.native_library_migration unsupported）；.enl/.enlp/.sqlite 或 zotero.sqlite 未解析/写出。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：不可迁移字段与数量明确，源库不变；覆盖操作：在库副本测试条目与文档域的导入导出；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero 原生库与 Word 域往返未验。

#### GAP-EXT-zotero-J08-Zotero-macos-arm64
- 对应 catalog：`J08-Zotero`（Zotero，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：跨设备差异｜在两个离线副本更改同一元数据｜冲突可比较并恢复，未经配置不联网
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：跨设备离线副本冲突比较/恢复与同步未实现；无多副本元数据差异比较、冲突合并，云同步/登录未实现/未验。
- 依赖/前置：MOD-J
- 建议验收标准：通过条件：冲突可比较并恢复，未经配置不联网；覆盖操作：在两个离线副本更改同一元数据；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 EndNote/Zotero 跨设备同步冲突与离线恢复未验。

### Illustrator（5 张）

#### GAP-EXT-illustrator-K04-macos-arm64
- 对应 catalog：`K04`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：路径编辑｜移动锚点和控制柄，执行布尔运算｜闭合、填充规则、曲线和撤销正确
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`editors/vector/README.md`、`editors/vector/profiles.py`
- 差距原因：路径编辑（移动锚点/控制柄、贝塞尔、闭合、填充规则、布尔运算）未实现（K04 unsupported）。
- 依赖/前置：MOD-K
- 建议验收标准：通过条件：闭合、填充规则、曲线和撤销正确；覆盖操作：移动锚点和控制柄，执行布尔运算；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Illustrator 路径/锚点/布尔运算未验。

#### GAP-EXT-illustrator-K05-macos-arm64
- 对应 catalog：`K05`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：排字与字体｜输入中英混排、上下标和特殊字符｜缺字提示，换机后字体替代可核对
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`editors/vector/README.md`
- 差距原因：排字与字体（中英混排、上下标、缺字提示、字体替换）未实现（K05 unsupported）；无文字/字体模型。
- 依赖/前置：MOD-K
- 建议验收标准：通过条件：缺字提示，换机后字体替代可核对；覆盖操作：输入中英混排、上下标和特殊字符；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Illustrator 文字/字体替换/缺字未验。

#### GAP-EXT-illustrator-K06-macos-arm64
- 对应 catalog：`K06`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`partial`
- 能力/操作/通过条件：科学输出｜按指定宽度导出 SVG、PDF 和位图｜矢量未意外栅格化，图片分辨率符合设定
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/05-k03-data-layout-frames.json`、`editors/vector/README.md`、`tests/vector/README.md`
- 差距原因：确定性 SVG 子集导出已由 R01/R01b/R02 断言（rect/ellipse/bars/points、顺序/面板字母/转义、同快照同字节）；但 PDF/PNG/位图/完整科学 SVG 与指定宽度多格式导出均显式 unsupported_capability（K06 声明 unsupported），故 K06 不计通过。
- 依赖/前置：MOD-K、adapters/vector_render
- 建议验收标准：通过条件：矢量未意外栅格化，图片分辨率符合设定；覆盖操作：按指定宽度导出 SVG、PDF 和位图；实现按指定宽度导出 SVG/PDF/位图并输出分辨率/矢量保留断言；真实 Illustrator 重开复核。
- 未验项：真实 Illustrator/PDF/位图导出与放大矢量清晰度未验。

#### GAP-EXT-illustrator-K07-macos-arm64
- 对应 catalog：`K07`（Illustrator，P2，模块 K，交付任务 MOD-K，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：色彩与蒙版｜检查颜色配置、透明度和裁切蒙版｜导出后裁切边界和颜色样本在约定差异内
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`editors/vector/README.md`
- 差距原因：色彩管理、透明度、蒙版与裁切未实现（K07 unsupported）；仅简单 fill/stroke/strokeWidth 颜色。
- 依赖/前置：MOD-K
- 建议验收标准：通过条件：导出后裁切边界和颜色样本在约定差异内；覆盖操作：检查颜色配置、透明度和裁切蒙版；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Illustrator 色彩/蒙版/裁切导出差异未验。

#### GAP-EXT-illustrator-K08-macos-arm64
- 对应 catalog：`K08`（Illustrator，P2，模块 K，交付任务 MOD-K，权重 1）
- 当前状态：`not_implemented`
- 能力/操作/通过条件：专有格式｜用受支持版本 AI 样本往返｜逐层核验可编辑性，仅预览不计通过
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`editors/vector/README.md`
- 差距原因：原生 Adobe Illustrator .ai/.ait/.pdf 工程往返/可编辑图层未实现；真实 Illustrator 桌面未验。
- 依赖/前置：MOD-K
- 建议验收标准：通过条件：逐层核验可编辑性，仅预览不计通过；覆盖操作：用受支持版本 AI 样本往返；实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。
- 未验项：真实 Illustrator 原生 .ai 样本逐层往返未验。

## 平台：windows-x64（65 张）

### Excel（5 张）

#### GAP-EXT-excel-A04-windows-x64
- 对应 catalog：`A04`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：筛选排序｜隐藏部分行后按多列排序｜整行记录的身份与公式跟随，筛选可清除
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`docs/workstation/tasks.json`、`editors/grid/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“隐藏部分行后按多列排序”与通过条件“整行记录的身份与公式跟随，筛选可清除”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、WIN-01
- 建议验收标准：通过条件：整行记录的身份与公式跟随，筛选可清除；覆盖操作：隐藏部分行后按多列排序；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；筛选排序行为与真实 Excel/WPS 对拍未验。

#### GAP-EXT-excel-A05-windows-x64
- 对应 catalog：`A05`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：样式与打印｜调整边框、数值格式、冻结窗格及分页｜重开后样式、视图与打印区域一致
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`docs/workstation/tasks.json`、`editors/grid/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“调整边框、数值格式、冻结窗格及分页”与通过条件“重开后样式、视图与打印区域一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、WIN-01
- 建议验收标准：通过条件：重开后样式、视图与打印区域一致；覆盖操作：调整边框、数值格式、冻结窗格及分页；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；重开后样式/视图/打印一致性与真实 Excel/WPS 未验。

#### GAP-EXT-excel-A06-windows-x64
- 对应 catalog：`A06`（Excel，P1，模块 A，交付任务 MOD-A，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：透视与图表｜按组汇总，追加样本并刷新关联图｜总数、分组标签和系列引用一致
- 当前证据：`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`docs/workstation/tasks.json`、`editors/grid/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“按组汇总，追加样本并刷新关联图”与通过条件“总数、分组标签和系列引用一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、WIN-01
- 建议验收标准：通过条件：总数、分组标签和系列引用一致；覆盖操作：按组汇总，追加样本并刷新关联图；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Excel/WPS 透视与图表刷新未验。

#### GAP-EXT-excel-A07-windows-x64
- 对应 catalog：`A07`（Excel，P2，模块 A，交付任务 MOD-A，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：数据工具｜分列、去重、校验和条件格式｜预览受影响行，取消不改，保存再读语义一致
- 当前证据：`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`docs/workstation/tasks.json`、`editors/grid/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“分列、去重、校验和条件格式”与通过条件“预览受影响行，取消不改，保存再读语义一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、WIN-01
- 建议验收标准：通过条件：预览受影响行，取消不改，保存再读语义一致；覆盖操作：分列、去重、校验和条件格式；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Excel/WPS 数据工具行为未验。

#### GAP-EXT-excel-A08-windows-x64
- 对应 catalog：`A08`（Excel，P2，模块 A，交付任务 MOD-A，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：高级工作簿｜动态数组、外部连接和含宏样本分级测试｜溢出与断链可见，未识别部件保留，宏默认不执行
- 当前证据：`adapters/grid_formats/README.md`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md`、`docs/workstation/tasks.json`、`editors/grid/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“动态数组、外部连接和含宏样本分级测试”与通过条件“溢出与断链可见，未识别部件保留，宏默认不执行”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、WIN-01
- 建议验收标准：通过条件：溢出与断链可见，未识别部件保留，宏默认不执行；覆盖操作：动态数组、外部连接和含宏样本分级测试；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Excel 动态数组/外部连接/宏工作簿往返未验。

### WPS（5 张）

#### GAP-EXT-wps-B04-windows-x64
- 对应 catalog：`B04`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：演示编辑｜移动幻灯片，切换版式，编辑占位符｜缩略图、顺序和内容在重开后匹配
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“移动幻灯片，切换版式，编辑占位符”与通过条件“缩略图、顺序和内容在重开后匹配”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-B、MOD-G、WIN-01
- 建议验收标准：通过条件：缩略图、顺序和内容在重开后匹配；覆盖操作：移动幻灯片，切换版式，编辑占位符；实现版式切换与占位符编辑并新增 B04 组合断言；真实 WPS 演示副本重开复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；WPS 演示真实重开、版式切换与缩略图/备注核对未验。

#### GAP-EXT-wps-B05-windows-x64
- 对应 catalog：`B05`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：共享数据｜从表格粘贴链接至文字和演示｜一次改数同时影响两个动态对象
- 当前证据：`core/links/README.md`、`demo/s1/README.md`、`demo/s2/README.md`、`demo/s3/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“从表格粘贴链接至文字和演示”与通过条件“一次改数同时影响两个动态对象”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：LINK-01、MOD-A、MOD-B、MOD-F、MOD-G、WIN-01
- 建议验收标准：通过条件：一次改数同时影响两个动态对象；覆盖操作：从表格粘贴链接至文字和演示；新增 B05 组合夹具：表格选区粘贴链接到文字和演示两对象，改源一次仅两动态对象同批刷新并有撤销/冻结隔离；真实 WPS 重开复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；WPS 文字+演示两动态对象同批刷新与真实重开未验。

#### GAP-EXT-wps-B06-windows-x64
- 对应 catalog：`B06`（WPS，P1，模块 B，交付任务 MOD-B，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：Office 往返｜对 DOCX、XLSX、PPTX 各做单点修改｜WPS 重开无修复提示，未编辑部分保持
- 当前证据：`adapters/doc_formats/README.md`、`adapters/grid_formats/README.md`、`adapters/slide_formats/README.md`、`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/07-external-wps-reopen-unverified.json`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“对 DOCX、XLSX、PPTX 各做单点修改”与通过条件“WPS 重开无修复提示，未编辑部分保持”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-A、MOD-B、MOD-F、MOD-G、WIN-01
- 建议验收标准：通过条件：WPS 重开无修复提示，未编辑部分保持；覆盖操作：对 DOCX、XLSX、PPTX 各做单点修改；在批准的隔离桌面会话以真实 WPS 打开三格式合成副本，记录修复提示/未编辑部件/差异与回退。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 WPS 文字/表格/演示重开 DOCX/XLSX/PPTX 且无修复提示未验。

#### GAP-EXT-wps-B07-windows-x64
- 对应 catalog：`B07`（WPS，P2，模块 B，交付任务 MOD-B，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：私有格式｜分别盘点 WPS、ET、DPS 导入编辑与写回｜按方向独立核验，转换损失及只读明确展示
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“分别盘点 WPS、ET、DPS 导入编辑与写回”与通过条件“按方向独立核验，转换损失及只读明确展示”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-B、WIN-01
- 建议验收标准：通过条件：按方向独立核验，转换损失及只读明确展示；覆盖操作：分别盘点 WPS、ET、DPS 导入编辑与写回；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；WPS/ET/DPS 各方向真实往返未验。

#### GAP-EXT-wps-B08-windows-x64
- 对应 catalog：`B08`（WPS，P2，模块 B，交付任务 MOD-B，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：模板与输出｜套模板后打印、导出 PDF 和批量另存｜标题、图表、页序及中文字体均可复核
- 当前证据：`adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/README.md`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“套模板后打印、导出 PDF 和批量另存”与通过条件“标题、图表、页序及中文字体均可复核”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-B、WIN-01
- 建议验收标准：通过条件：标题、图表、页序及中文字体均可复核；覆盖操作：套模板后打印、导出 PDF 和批量另存；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 WPS 打印/PDF/模板与字体输出未验。

### Prism（5 张）

#### GAP-EXT-prism-C04-windows-x64
- 对应 catalog：`C04`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：分组数据｜建立 Grouped、XY、重复值子列｜组与子列映射明确，配对错位时拒绝计算
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`docs/workstation/tasks.json`、`editors/prism/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“建立 Grouped、XY、重复值子列”与通过条件“组与子列映射明确，配对错位时拒绝计算”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-C、WIN-01
- 建议验收标准：通过条件：组与子列映射明确，配对错位时拒绝计算；覆盖操作：建立 Grouped、XY、重复值子列；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Prism 分组表与子列对拍未验。

#### GAP-EXT-prism-C05-windows-x64
- 对应 catalog：`C05`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：方差分析｜对固定样本进行单、双因素与多重比较｜核对自由度、比较族、校正方法和调整后 P 值
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`docs/workstation/tasks.json`、`editors/prism/README.md`、`workers/stats/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“对固定样本进行单、双因素与多重比较”与通过条件“核对自由度、比较族、校正方法和调整后 P 值”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-C、WIN-01、workers/stats
- 建议验收标准：通过条件：核对自由度、比较族、校正方法和调整后 P 值；覆盖操作：对固定样本进行单、双因素与多重比较；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Prism 方差分析与多重比较基准未验。

#### GAP-EXT-prism-C06-windows-x64
- 对应 catalog：`C06`（Prism，P1，模块 C，交付任务 MOD-C，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：布局导出｜组合多图、误差线、显著性标记，输出 SVG｜坐标与误差定义一致，放大后矢量清晰
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`docs/workstation/tasks.json`、`editors/prism/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“组合多图、误差线、显著性标记，输出 SVG”与通过条件“坐标与误差定义一致，放大后矢量清晰”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-C、WIN-01
- 建议验收标准：通过条件：坐标与误差定义一致，放大后矢量清晰；覆盖操作：组合多图、误差线、显著性标记，输出 SVG；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Prism 版式导出与矢量放大清晰度未验。

#### GAP-EXT-prism-C07-windows-x64
- 对应 catalog：`C07`（Prism，P2，模块 C，交付任务 MOD-C，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：曲线拟合｜设置初值、约束和权重进行非线性回归｜比对参数和区间，未收敛不能显示为成功
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`docs/workstation/tasks.json`、`editors/prism/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“设置初值、约束和权重进行非线性回归”与通过条件“比对参数和区间，未收敛不能显示为成功”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-C、WIN-01
- 建议验收标准：通过条件：比对参数和区间，未收敛不能显示为成功；覆盖操作：设置初值、约束和权重进行非线性回归；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Prism 非线性拟合与基准未验。

#### GAP-EXT-prism-C08-windows-x64
- 对应 catalog：`C08`（Prism，P2，模块 C，交付任务 MOD-C，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：生存分析｜录入时间、删失标志与分组｜风险集、截尾标记及约定检验与基准一致
- 当前证据：`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md`、`docs/workstation/tasks.json`、`editors/prism/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“录入时间、删失标志与分组”与通过条件“风险集、截尾标记及约定检验与基准一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-C、WIN-01
- 建议验收标准：通过条件：风险集、截尾标记及约定检验与基准一致；覆盖操作：录入时间、删失标志与分组；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Prism 生存分析与基准未验。

### ImageJ（5 张）

#### GAP-EXT-imagej-D04-ImageJ-windows-x64
- 对应 catalog：`D04-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：通道与堆栈｜切换 Z、时间和通道后复制选区｜结果保存真实维度，跨帧切换无串图
- 当前证据：`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“切换 Z、时间和通道后复制选区”与通过条件“结果保存真实维度，跨帧切换无串图”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：结果保存真实维度，跨帧切换无串图；覆盖操作：切换 Z、时间和通道后复制选区；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 ImageJ 堆栈/通道切换与结果维度未验。

#### GAP-EXT-imagej-D05-ImageJ-windows-x64
- 对应 catalog：`D05-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：阈值与掩膜｜设上下限，预览后提交到派生图层｜边界像素和掩膜数量可复核，可撤销
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“设上下限，预览后提交到派生图层”与通过条件“边界像素和掩膜数量可复核，可撤销”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：边界像素和掩膜数量可复核，可撤销；覆盖操作：设上下限，预览后提交到派生图层；实现阈值上下限预览、派生图层提交/撤销与边界像素计数断言。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 ImageJ 阈值交互、掩膜提交与结果复核未验。

#### GAP-EXT-imagej-D06-ImageJ-windows-x64
- 对应 catalog：`D06-ImageJ`（ImageJ，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：批处理｜对两个目录下同名图运行同一处理链｜输出均带来源，取消不留半完成正式结果
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“对两个目录下同名图运行同一处理链”与通过条件“输出均带来源，取消不留半完成正式结果”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：输出均带来源，取消不留半完成正式结果；覆盖操作：对两个目录下同名图运行同一处理链；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 ImageJ/Fiji 批处理与取消行为未验。

#### GAP-EXT-imagej-D07-ImageJ-windows-x64
- 对应 catalog：`D07-ImageJ`（ImageJ，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：宏与插件｜以受控样例评估指定插件和脚本参数｜缺少插件提示版本，不执行未知脚本
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“以受控样例评估指定插件和脚本参数”与通过条件“缺少插件提示版本，不执行未知脚本”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：缺少插件提示版本，不执行未知脚本；覆盖操作：以受控样例评估指定插件和脚本参数；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 ImageJ 宏/插件兼容与缺失报告未验。

#### GAP-EXT-imagej-D08-ImageJ-windows-x64
- 对应 catalog：`D08-ImageJ`（ImageJ，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：复合组图｜合并通道、标尺、标注后导出图版｜保留处理历史，标尺随输出分辨率正确缩放
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“合并通道、标尺、标注后导出图版”与通过条件“保留处理历史，标尺随输出分辨率正确缩放”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：保留处理历史，标尺随输出分辨率正确缩放；覆盖操作：合并通道、标尺、标注后导出图版；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 ImageJ 复合图版与标尺导出未验。

### Fiji（5 张）

#### GAP-EXT-fiji-D04-Fiji-windows-x64
- 对应 catalog：`D04-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：通道与堆栈｜切换 Z、时间和通道后复制选区｜结果保存真实维度，跨帧切换无串图
- 当前证据：`docs/workstation/evidence/MOD-D/MOD-D-build-01/05-d03-calibration-profiles.json`、`docs/workstation/tasks.json`、`editors/image/README.md`、`tests/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“切换 Z、时间和通道后复制选区”与通过条件“结果保存真实维度，跨帧切换无串图”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：结果保存真实维度，跨帧切换无串图；覆盖操作：切换 Z、时间和通道后复制选区；实现真实多帧/通道像素加载与跨帧选区复制测试，并以真实 Fiji 复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Fiji 堆栈加载/通道切换/跨帧复制未验。

#### GAP-EXT-fiji-D05-Fiji-windows-x64
- 对应 catalog：`D05-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：阈值与掩膜｜设上下限，预览后提交到派生图层｜边界像素和掩膜数量可复核，可撤销
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`tests/image/README.md`、`tools/image/run_image_tests.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“设上下限，预览后提交到派生图层”与通过条件“边界像素和掩膜数量可复核，可撤销”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：边界像素和掩膜数量可复核，可撤销；覆盖操作：设上下限，预览后提交到派生图层；同 ImageJ 实现掩膜工作流，并在真实 Fiji 中验证掩膜边界与撤销。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Fiji 阈值/掩膜与撤销未验。

#### GAP-EXT-fiji-D06-Fiji-windows-x64
- 对应 catalog：`D06-Fiji`（Fiji，P1，模块 D，交付任务 MOD-D，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：批处理｜对两个目录下同名图运行同一处理链｜输出均带来源，取消不留半完成正式结果
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“对两个目录下同名图运行同一处理链”与通过条件“输出均带来源，取消不留半完成正式结果”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：输出均带来源，取消不留半完成正式结果；覆盖操作：对两个目录下同名图运行同一处理链；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Fiji 批处理、宏与取消行为未验。

#### GAP-EXT-fiji-D07-Fiji-windows-x64
- 对应 catalog：`D07-Fiji`（Fiji，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：宏与插件｜以受控样例评估指定插件和脚本参数｜缺少插件提示版本，不执行未知脚本
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“以受控样例评估指定插件和脚本参数”与通过条件“缺少插件提示版本，不执行未知脚本”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：缺少插件提示版本，不执行未知脚本；覆盖操作：以受控样例评估指定插件和脚本参数；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Fiji 插件/宏与版本依赖未验。

#### GAP-EXT-fiji-D08-Fiji-windows-x64
- 对应 catalog：`D08-Fiji`（Fiji，P2，模块 D，交付任务 MOD-D，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：复合组图｜合并通道、标尺、标注后导出图版｜保留处理历史，标尺随输出分辨率正确缩放
- 当前证据：`adapters/imagej/README.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`docs/workstation/tasks.json`、`editors/image/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“合并通道、标尺、标注后导出图版”与通过条件“保留处理历史，标尺随输出分辨率正确缩放”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-D、WIN-01
- 建议验收标准：通过条件：保留处理历史，标尺随输出分辨率正确缩放；覆盖操作：合并通道、标尺、标注后导出图版；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Fiji 复合图版与标尺导出未验。

### Origin（5 张）

#### GAP-EXT-origin-E04-windows-x64
- 对应 catalog：`E04`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：多图组合｜叠加两个图层并共享 X 轴｜只同步指定坐标轴，系列颜色及图例保留
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`docs/workstation/tasks.json`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“叠加两个图层并共享 X 轴”与通过条件“只同步指定坐标轴，系列颜色及图例保留”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-E、WIN-01
- 建议验收标准：通过条件：只同步指定坐标轴，系列颜色及图例保留；覆盖操作：叠加两个图层并共享 X 轴；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Origin 多图叠加与共享轴联动未验。

#### GAP-EXT-origin-E05-windows-x64
- 对应 catalog：`E05`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：矩阵图｜带空值的矩阵生成热图和等高线｜方向、刻度和缺失区域与参照一致
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`docs/workstation/tasks.json`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“带空值的矩阵生成热图和等高线”与通过条件“方向、刻度和缺失区域与参照一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-E、WIN-01
- 建议验收标准：通过条件：方向、刻度和缺失区域与参照一致；覆盖操作：带空值的矩阵生成热图和等高线；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Origin 矩阵图与空值/色标行为未验。

#### GAP-EXT-origin-E06-windows-x64
- 对应 catalog：`E06`（Origin，P1，模块 E，交付任务 MOD-E，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：拟合操作｜选择权重、限制区间、输出残差表｜记录拟合范围、参数和排除原因
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/05-e03-linear-fit.json`、`docs/workstation/tasks.json`、`editors/plots/README.md`、`editors/plots/profiles.py`、`workers/plots/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“选择权重、限制区间、输出残差表”与通过条件“记录拟合范围、参数和排除原因”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-E、WIN-01、workers/plots
- 建议验收标准：通过条件：记录拟合范围、参数和排除原因；覆盖操作：选择权重、限制区间、输出残差表；实现非线性/多项式/鲁棒与置信带拟合或收敛基准并对照独立参考；真实 Origin 样本复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Origin 完整拟合操作/权重/约束/置信带对照未验。

#### GAP-EXT-origin-E07-windows-x64
- 对应 catalog：`E07`（Origin，P2，模块 E，交付任务 MOD-E，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：模板与批图｜保存图模板并应用到其他工作表｜重绑列角色，原图保持原数据
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`docs/workstation/tasks.json`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“保存图模板并应用到其他工作表”与通过条件“重绑列角色，原图保持原数据”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-E、WIN-01
- 建议验收标准：通过条件：重绑列角色，原图保持原数据；覆盖操作：保存图模板并应用到其他工作表；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Origin 模板套用与批量图未验。

#### GAP-EXT-origin-E08-windows-x64
- 对应 catalog：`E08`（Origin，P2，模块 E，交付任务 MOD-E，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：三维与交换｜构建曲面并评估原生工程往返｜视角和矩阵可还原，格式差异单独登记
- 当前证据：`docs/workstation/evidence/MOD-E/MOD-E-build-01/README.md`、`docs/workstation/tasks.json`、`editors/plots/README.md`、`editors/plots/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“构建曲面并评估原生工程往返”与通过条件“视角和矩阵可还原，格式差异单独登记”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-E、WIN-01
- 建议验收标准：通过条件：视角和矩阵可还原，格式差异单独登记；覆盖操作：构建曲面并评估原生工程往返；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Origin 三维与 .opj/.opju 往返未验。

### Word（5 张）

#### GAP-EXT-word-F04-windows-x64
- 对应 catalog：`F04`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：页面设置｜分节、页眉页脚、页码及横向页面｜原软件重开页序与节设置匹配
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`、`docs/workstation/tasks.json`、`editors/document/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“分节、页眉页脚、页码及横向页面”与通过条件“原软件重开页序与节设置匹配”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-F、WIN-01
- 建议验收标准：通过条件：原软件重开页序与节设置匹配；覆盖操作：分节、页眉页脚、页码及横向页面；扩展 DocumentSession 与 DOCX 部件支持分节/页眉页脚/页码/横向节并断言重开；真实 Word 复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Word 分节/页眉页脚/页码/横向页面重开未验。

#### GAP-EXT-word-F05-windows-x64
- 对应 catalog：`F05`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：审阅｜添加批注，开启修订，接受再撤销｜作者、范围、回复与修订不串段
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/03-f01-text-style-pagination.json`、`docs/workstation/tasks.json`、`editors/document/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“添加批注，开启修订，接受再撤销”与通过条件“作者、范围、回复与修订不串段”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-F、WIN-01
- 建议验收标准：通过条件：作者、范围、回复与修订不串段；覆盖操作：添加批注，开启修订，接受再撤销；实现批注回复/范围与修订追踪/接受拒绝及 DOCX 部件往返；真实 Word 审阅复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Word 修订/批注/审阅窗格重开未验。

#### GAP-EXT-word-F06-windows-x64
- 对应 catalog：`F06`（Word，P1，模块 F，交付任务 MOD-F，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：引用与目录｜插引文、图注、目录及交叉引用｜移动段落后编号和参考文献可同步更新
- 当前证据：`demo/s2/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/05-f03-graph-images.json`、`docs/workstation/tasks.json`、`editors/document/README.md`、`editors/references/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“插引文、图注、目录及交叉引用”与通过条件“移动段落后编号和参考文献可同步更新”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-F、MOD-J、WIN-01
- 建议验收标准：通过条件：移动段落后编号和参考文献可同步更新；覆盖操作：插引文、图注、目录及交叉引用；实现稳定段落的目录/交叉引用/引文锚点与重排更新，并验证 DOCX 往返；真实 Word 复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Word 引文域/目录/交叉引用重排更新未验。

#### GAP-EXT-word-F07-windows-x64
- 对应 catalog：`F07`（Word，P2，模块 F，交付任务 MOD-F，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：复杂排版｜嵌套表格、浮动对象、脚注和公式｜位置差异可量化，缺字体明确提醒
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`、`docs/workstation/tasks.json`、`editors/document/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“嵌套表格、浮动对象、脚注和公式”与通过条件“位置差异可量化，缺字体明确提醒”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-F、WIN-01
- 建议验收标准：通过条件：位置差异可量化，缺字体明确提醒；覆盖操作：嵌套表格、浮动对象、脚注和公式；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Word 复杂排版与渲染差异量化未验。

#### GAP-EXT-word-F08-windows-x64
- 对应 catalog：`F08`（Word，P2，模块 F，交付任务 MOD-F，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：长文处理｜打开长论文，刷新字段并导出 PDF｜无丢页、空白图或旧值冒充新结果
- 当前证据：`adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md`、`docs/workstation/tasks.json`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“打开长论文，刷新字段并导出 PDF”与通过条件“无丢页、空白图或旧值冒充新结果”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-F、WIN-01
- 建议验收标准：通过条件：无丢页、空白图或旧值冒充新结果；覆盖操作：打开长论文，刷新字段并导出 PDF；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实长论文打开/刷新/导出 PDF 与无丢页未验。

### PowerPoint（5 张）

#### GAP-EXT-powerpoint-G04-windows-x64
- 对应 catalog：`G04`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：母版与版式｜更换主题、版式和占位符｜局部覆盖样式和页面比例保留
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“更换主题、版式和占位符”与通过条件“局部覆盖样式和页面比例保留”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-G、WIN-01
- 建议验收标准：通过条件：局部覆盖样式和页面比例保留；覆盖操作：更换主题、版式和占位符；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 PowerPoint 主题/版式/占位符交互未验。

#### GAP-EXT-powerpoint-G05-windows-x64
- 对应 catalog：`G05`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：放映与备注｜从当前页放映，切至演讲者视图｜观众视图不含备注，退出回到原页
- 当前证据：`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“从当前页放映，切至演讲者视图”与通过条件“观众视图不含备注，退出回到原页”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-G、WIN-01
- 建议验收标准：通过条件：观众视图不含备注，退出回到原页；覆盖操作：从当前页放映，切至演讲者视图；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 PowerPoint 放映/演讲者视图未验。

#### GAP-EXT-powerpoint-G06-windows-x64
- 对应 catalog：`G06`（PowerPoint，P1，模块 G，交付任务 MOD-G，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：表格与图片｜裁切图片并修改表格行列｜裁切可恢复，表格结构保持
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“裁切图片并修改表格行列”与通过条件“裁切可恢复，表格结构保持”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-G、WIN-01
- 建议验收标准：通过条件：裁切可恢复，表格结构保持；覆盖操作：裁切图片并修改表格行列；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 PowerPoint 图片裁切与表格编辑未验。

#### GAP-EXT-powerpoint-G07-windows-x64
- 对应 catalog：`G07`（PowerPoint，P2，模块 G，交付任务 MOD-G，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：动画与切换｜设进入顺序、触发方式和切页时长｜原软件中顺序、时机与基准一致
- 当前证据：`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“设进入顺序、触发方式和切页时长”与通过条件“原软件中顺序、时机与基准一致”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-G、WIN-01
- 建议验收标准：通过条件：原软件中顺序、时机与基准一致；覆盖操作：设进入顺序、触发方式和切页时长；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 PowerPoint 动画/切换时间轴未验。

#### GAP-EXT-powerpoint-G08-windows-x64
- 对应 catalog：`G08`（PowerPoint，P2，模块 G，交付任务 MOD-G，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：媒体与交换｜嵌入短媒体，离线迁移后导出｜缺失媒体可见，未改部件不丢失
- 当前证据：`adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md`、`docs/workstation/tasks.json`、`editors/slides/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“嵌入短媒体，离线迁移后导出”与通过条件“缺失媒体可见，未改部件不丢失”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-G、WIN-01
- 建议验收标准：通过条件：缺失媒体可见，未改部件不丢失；覆盖操作：嵌入短媒体，离线迁移后导出；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 PowerPoint 媒体与离线交换未验。

### FlowJo（5 张）

#### GAP-EXT-flowjo-H04-windows-x64
- 对应 catalog：`H04`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：坐标变换｜切换线性、对数和指定的变换配置｜显示与原值可反查，零及负值处理有记录
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`docs/workstation/tasks.json`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“切换线性、对数和指定的变换配置”与通过条件“显示与原值可反查，零及负值处理有记录”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-H、WIN-01
- 建议验收标准：通过条件：显示与原值可反查，零及负值处理有记录；覆盖操作：切换线性、对数和指定的变换配置；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 FlowJo 坐标变换与显示/原值反查未验。

#### GAP-EXT-flowjo-H05-windows-x64
- 对应 catalog：`H05`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：分组与批量｜把模板应用于多个合成样本｜字段不匹配时暂停，不静默套用错误映射
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`docs/workstation/tasks.json`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“把模板应用于多个合成样本”与通过条件“字段不匹配时暂停，不静默套用错误映射”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-H、WIN-01
- 建议验收标准：通过条件：字段不匹配时暂停，不静默套用错误映射；覆盖操作：把模板应用于多个合成样本；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 FlowJo 模板批处理未验。

#### GAP-EXT-flowjo-H06-windows-x64
- 对应 catalog：`H06`（FlowJo，P1，模块 H，交付任务 MOD-H，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：补偿数据｜读取已知矩阵及标注过的合成基准｜通道顺序、变换结果及版本可独立比对
- 当前证据：`adapters/flow_formats/README.md`、`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`docs/workstation/tasks.json`、`editors/events/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“读取已知矩阵及标注过的合成基准”与通过条件“通道顺序、变换结果及版本可独立比对”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-H、WIN-01
- 建议验收标准：通过条件：通道顺序、变换结果及版本可独立比对；覆盖操作：读取已知矩阵及标注过的合成基准；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 FlowJo 补偿计算与合成基准未验。

#### GAP-EXT-flowjo-H07-windows-x64
- 对应 catalog：`H07`（FlowJo，P2，模块 H，交付任务 MOD-H，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：工作区交换｜保存层级后移动目录，再重连并重开｜路径变化不导致同名误连，差异有报告
- 当前证据：`adapters/flow_formats/README.md`、`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`docs/workstation/tasks.json`、`editors/events/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“保存层级后移动目录，再重连并重开”与通过条件“路径变化不导致同名误连，差异有报告”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-H、WIN-01
- 建议验收标准：通过条件：路径变化不导致同名误连，差异有报告；覆盖操作：保存层级后移动目录，再重连并重开；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 FlowJo 工作区移动重连与同名不误连未验。

#### GAP-EXT-flowjo-H08-windows-x64
- 对应 catalog：`H08`（FlowJo，P2，模块 H，交付任务 MOD-H，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：布局与扩展｜组合图窗并重放固定扩展结果｜参数与数据集版本保留，缺扩展时显示快照
- 当前证据：`docs/workstation/evidence/MOD-H/MOD-H-build-01/README.md`、`docs/workstation/tasks.json`、`editors/events/README.md`、`editors/events/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“组合图窗并重放固定扩展结果”与通过条件“参数与数据集版本保留，缺扩展时显示快照”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-H、WIN-01
- 建议验收标准：通过条件：参数与数据集版本保留，缺扩展时显示快照；覆盖操作：组合图窗并重放固定扩展结果；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 FlowJo 布局与插件扩展结果未验。

### SPSS（5 张）

#### GAP-EXT-spss-I04-windows-x64
- 对应 catalog：`I04`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：交叉表｜对固定分类数据生成列联表与检验｜行列合计、分母及期望数符合基准
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`docs/workstation/tasks.json`、`editors/statistics/README.md`、`editors/statistics/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“对固定分类数据生成列联表与检验”与通过条件“行列合计、分母及期望数符合基准”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-I、WIN-01
- 建议验收标准：通过条件：行列合计、分母及期望数符合基准；覆盖操作：对固定分类数据生成列联表与检验；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 SPSS 交叉表与检验未验。

#### GAP-EXT-spss-I05-windows-x64
- 对应 catalog：`I05`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：模型分析｜执行线性及逻辑回归｜系数、标准误、区间和警告逐项比对
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`docs/workstation/tasks.json`、`editors/statistics/README.md`、`workers/statistics/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“执行线性及逻辑回归”与通过条件“系数、标准误、区间和警告逐项比对”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-I、WIN-01
- 建议验收标准：通过条件：系数、标准误、区间和警告逐项比对；覆盖操作：执行线性及逻辑回归；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 SPSS 回归模型与基准未验。

#### GAP-EXT-spss-I06-windows-x64
- 对应 catalog：`I06`（SPSS，P1，模块 I，交付任务 MOD-I，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：语法重放｜由对话框生成语句，在新会话重放｜输入版本一致时输出相符，不支持语法显式报错
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`docs/workstation/tasks.json`、`editors/statistics/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“由对话框生成语句，在新会话重放”与通过条件“输入版本一致时输出相符，不支持语法显式报错”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-I、WIN-01
- 建议验收标准：通过条件：输入版本一致时输出相符，不支持语法显式报错；覆盖操作：由对话框生成语句，在新会话重放；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 SPSS 语法重放未验。

#### GAP-EXT-spss-I07-windows-x64
- 对应 catalog：`I07`（SPSS，P2，模块 I，交付任务 MOD-I，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：复杂设计｜组合权重、分组、重复测量样本｜范围和分母记录完整，失败有诊断
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`docs/workstation/tasks.json`、`editors/statistics/README.md`、`editors/statistics/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“组合权重、分组、重复测量样本”与通过条件“范围和分母记录完整，失败有诊断”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-I、WIN-01
- 建议验收标准：通过条件：范围和分母记录完整，失败有诊断；覆盖操作：组合权重、分组、重复测量样本；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 SPSS 复杂设计与分母/诊断未验。

#### GAP-EXT-spss-I08-windows-x64
- 对应 catalog：`I08`（SPSS，P2，模块 I，交付任务 MOD-I，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：格式交换｜含中文标签、日期和缺失值的文件往返｜字典与底层值保持，特殊编码列入差异
- 当前证据：`docs/workstation/evidence/MOD-I/MOD-I-build-01/README.md`、`docs/workstation/tasks.json`、`editors/statistics/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“含中文标签、日期和缺失值的文件往返”与通过条件“字典与底层值保持，特殊编码列入差异”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-I、WIN-01
- 建议验收标准：通过条件：字典与底层值保持，特殊编码列入差异；覆盖操作：含中文标签、日期和缺失值的文件往返；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 SPSS 文件与编码/中文标签/缺失值往返未验。

### EndNote（5 张）

#### GAP-EXT-endnote-J04-EndNote-windows-x64
- 对应 catalog：`J04-EndNote`（EndNote，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：样式切换｜切换数字序和作者年份制｜同年消歧、排序和页码按指定样式复核
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“切换数字序和作者年份制”与通过条件“同年消歧、排序和页码按指定样式复核”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：同年消歧、排序和页码按指定样式复核；覆盖操作：切换数字序和作者年份制；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 输出样式/Word 插件域与原生重开未验。

#### GAP-EXT-endnote-J05-EndNote-windows-x64
- 对应 catalog：`J05-EndNote`（EndNote，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：附件批注｜给附件页面加批注并插入笔记｜回跳至正确文档和页码，附件失联有提醒
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“给附件页面加批注并插入笔记”与通过条件“回跳至正确文档和页码，附件失联有提醒”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：回跳至正确文档和页码，附件失联有提醒；覆盖操作：给附件页面加批注并插入笔记；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero PDF 附件批注与回跳未验。

#### GAP-EXT-endnote-J06-EndNote-windows-x64
- 对应 catalog：`J06-EndNote`（EndNote，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：分类检索｜建立分组、标签和可保存筛选｜同一条目多处显示，删除分类不删条目
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/session.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“建立分组、标签和可保存筛选”与通过条件“同一条目多处显示，删除分类不删条目”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：同一条目多处显示，删除分类不删条目；覆盖操作：建立分组、标签和可保存筛选；实现可保存搜索定义、重开保留、删除分类不删条目断言；真实桌面库复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 分组/保存搜索界面与库未验。

#### GAP-EXT-endnote-J07-EndNote-windows-x64
- 对应 catalog：`J07-EndNote`（EndNote，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：原生库迁移｜在库副本测试条目与文档域的导入导出｜不可迁移字段与数量明确，源库不变
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“在库副本测试条目与文档域的导入导出”与通过条件“不可迁移字段与数量明确，源库不变”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：不可迁移字段与数量明确，源库不变；覆盖操作：在库副本测试条目与文档域的导入导出；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 原生库与 Word 域往返未验。

#### GAP-EXT-endnote-J08-EndNote-windows-x64
- 对应 catalog：`J08-EndNote`（EndNote，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：跨设备差异｜在两个离线副本更改同一元数据｜冲突可比较并恢复，未经配置不联网
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“在两个离线副本更改同一元数据”与通过条件“冲突可比较并恢复，未经配置不联网”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：冲突可比较并恢复，未经配置不联网；覆盖操作：在两个离线副本更改同一元数据；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 跨设备同步冲突与离线恢复未验。

### Zotero（5 张）

#### GAP-EXT-zotero-J04-Zotero-windows-x64
- 对应 catalog：`J04-Zotero`（Zotero，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：样式切换｜切换数字序和作者年份制｜同年消歧、排序和页码按指定样式复核
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“切换数字序和作者年份制”与通过条件“同年消歧、排序和页码按指定样式复核”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：同年消歧、排序和页码按指定样式复核；覆盖操作：切换数字序和作者年份制；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 输出样式/Word 插件域与原生重开未验。

#### GAP-EXT-zotero-J05-Zotero-windows-x64
- 对应 catalog：`J05-Zotero`（Zotero，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：附件批注｜给附件页面加批注并插入笔记｜回跳至正确文档和页码，附件失联有提醒
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“给附件页面加批注并插入笔记”与通过条件“回跳至正确文档和页码，附件失联有提醒”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：回跳至正确文档和页码，附件失联有提醒；覆盖操作：给附件页面加批注并插入笔记；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero PDF 附件批注与回跳未验。

#### GAP-EXT-zotero-J06-Zotero-windows-x64
- 对应 catalog：`J06-Zotero`（Zotero，P1，模块 J，交付任务 MOD-J，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：分类检索｜建立分组、标签和可保存筛选｜同一条目多处显示，删除分类不删条目
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/04-j02-citations-styles.json`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/session.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“建立分组、标签和可保存筛选”与通过条件“同一条目多处显示，删除分类不删条目”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：同一条目多处显示，删除分类不删条目；覆盖操作：建立分组、标签和可保存筛选；实现可保存搜索定义、重开保留、删除分类不删条目断言；真实桌面库复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 分组/保存搜索界面与库未验。

#### GAP-EXT-zotero-J07-Zotero-windows-x64
- 对应 catalog：`J07-Zotero`（Zotero，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：原生库迁移｜在库副本测试条目与文档域的导入导出｜不可迁移字段与数量明确，源库不变
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“在库副本测试条目与文档域的导入导出”与通过条件“不可迁移字段与数量明确，源库不变”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：不可迁移字段与数量明确，源库不变；覆盖操作：在库副本测试条目与文档域的导入导出；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 原生库与 Word 域往返未验。

#### GAP-EXT-zotero-J08-Zotero-windows-x64
- 对应 catalog：`J08-Zotero`（Zotero，P2，模块 J，交付任务 MOD-J，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：跨设备差异｜在两个离线副本更改同一元数据｜冲突可比较并恢复，未经配置不联网
- 当前证据：`docs/workstation/evidence/MOD-J/MOD-J-build-01/README.md`、`docs/workstation/tasks.json`、`editors/references/README.md`、`editors/references/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“在两个离线副本更改同一元数据”与通过条件“冲突可比较并恢复，未经配置不联网”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-J、WIN-01
- 建议验收标准：通过条件：冲突可比较并恢复，未经配置不联网；覆盖操作：在两个离线副本更改同一元数据；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 EndNote/Zotero 跨设备同步冲突与离线恢复未验。

### Illustrator（5 张）

#### GAP-EXT-illustrator-K04-windows-x64
- 对应 catalog：`K04`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：路径编辑｜移动锚点和控制柄，执行布尔运算｜闭合、填充规则、曲线和撤销正确
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`docs/workstation/tasks.json`、`editors/vector/README.md`、`editors/vector/profiles.py`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“移动锚点和控制柄，执行布尔运算”与通过条件“闭合、填充规则、曲线和撤销正确”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-K、WIN-01
- 建议验收标准：通过条件：闭合、填充规则、曲线和撤销正确；覆盖操作：移动锚点和控制柄，执行布尔运算；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Illustrator 路径/锚点/布尔运算未验。

#### GAP-EXT-illustrator-K05-windows-x64
- 对应 catalog：`K05`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：排字与字体｜输入中英混排、上下标和特殊字符｜缺字提示，换机后字体替代可核对
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`docs/workstation/tasks.json`、`editors/vector/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“输入中英混排、上下标和特殊字符”与通过条件“缺字提示，换机后字体替代可核对”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-K、WIN-01
- 建议验收标准：通过条件：缺字提示，换机后字体替代可核对；覆盖操作：输入中英混排、上下标和特殊字符；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Illustrator 文字/字体替换/缺字未验。

#### GAP-EXT-illustrator-K06-windows-x64
- 对应 catalog：`K06`（Illustrator，P1，模块 K，交付任务 MOD-K，权重 3）
- 当前状态：`unverified`
- 能力/操作/通过条件：科学输出｜按指定宽度导出 SVG、PDF 和位图｜矢量未意外栅格化，图片分辨率符合设定
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/05-k03-data-layout-frames.json`、`docs/workstation/tasks.json`、`editors/vector/README.md`、`tests/vector/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“按指定宽度导出 SVG、PDF 和位图”与通过条件“矢量未意外栅格化，图片分辨率符合设定”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-K、WIN-01、adapters/vector_render
- 建议验收标准：通过条件：矢量未意外栅格化，图片分辨率符合设定；覆盖操作：按指定宽度导出 SVG、PDF 和位图；实现按指定宽度导出 SVG/PDF/位图并输出分辨率/矢量保留断言；真实 Illustrator 重开复核。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Illustrator/PDF/位图导出与放大矢量清晰度未验。

#### GAP-EXT-illustrator-K07-windows-x64
- 对应 catalog：`K07`（Illustrator，P2，模块 K，交付任务 MOD-K，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：色彩与蒙版｜检查颜色配置、透明度和裁切蒙版｜导出后裁切边界和颜色样本在约定差异内
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`docs/workstation/tasks.json`、`editors/vector/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“检查颜色配置、透明度和裁切蒙版”与通过条件“导出后裁切边界和颜色样本在约定差异内”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-K、WIN-01
- 建议验收标准：通过条件：导出后裁切边界和颜色样本在约定差异内；覆盖操作：检查颜色配置、透明度和裁切蒙版；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Illustrator 色彩/蒙版/裁切导出差异未验。

#### GAP-EXT-illustrator-K08-windows-x64
- 对应 catalog：`K08`（Illustrator，P2，模块 K，交付任务 MOD-K，权重 1）
- 当前状态：`unverified`
- 能力/操作/通过条件：专有格式｜用受支持版本 AI 样本往返｜逐层核验可编辑性，仅预览不计通过
- 当前证据：`adapters/vector_render/README.md`、`docs/workstation/evidence/MOD-K/MOD-K-build-01/README.md`、`docs/workstation/tasks.json`、`editors/vector/README.md`
- 差距原因：Windows 实机/宿主未验（WIN-01 TODO）：操作“用受支持版本 AI 样本往返”与通过条件“逐层核验可编辑性，仅预览不计通过”未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，不构成 Windows 通过。
- 依赖/前置：MOD-K、WIN-01
- 建议验收标准：通过条件：逐层核验可编辑性，仅预览不计通过；覆盖操作：用受支持版本 AI 样本往返；在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。；在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。
- 未验项：Windows x64 实机/宿主验证（WIN-01）；Windows 下操作与通过条件的实际运行证据；真实 Illustrator 原生 .ai 样本逐层往返未验。
