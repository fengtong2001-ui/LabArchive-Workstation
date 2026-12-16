# ADR-12 M4 专业分析与组版联动集成层（DEMO-03 / S3 + S4）

- 决策编号：ADR-12
- 日期：2026-12-17
- 关联任务：DEMO-03「专业分析与组版联动」（工单 DEMO-03-build-01；M4，role 集成，depends MOD-E/MOD-H/MOD-I/MOD-K；scope「S3、S4、专业模块回归」；accept「完成 S3、S4，S1 与 S2 无回归」；resume「从事件子集进入统计表，再置入图版」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；非真实 FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ 桌面软件验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节 S3/S4、06–12 节、26–30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01；既有模块公开接口：`adapters/flow_formats`、`editors/events`、`workers/statistics`、`editors/statistics`、`editors/vector`、`adapters/vector_render`、`editors/references`、`editors/document`、`demo/s2/citations.py`、`demo/s1`、`shell`；证据根 `docs/workstation/evidence/DEMO-03/DEMO-03-build-01/`。

## 1. 背景与约束

1. DEMO-03 需在 M4 将 MOD-H 合成事件表/门控、MOD-I 统计（变量字典/标签/缺失/输出）、MOD-K 矢量组版（两独立链接图框/渲染）、MOD-J 文献与 MOD-F 文档串成内部可用集成链路：**S3** 以合成事件表检验筛选、分组和统计输出；改变上游筛选时子集结果和汇总表显式标记待更新，标准化字段与单位不丢失；**S4** 文献库插入引文、切换样式、去重并从正文追踪条目/附件，组版插入同一幅图、更新数据只替换图内内容并保留排版坐标；S3/S4 联动的版式操作不得触发统计重算、同图在其他文档中的位置独立；S1 与 S2 无回归。
2. 边界：新增 `demo/s3/` 仅做公开端口编排/集成层，不复制业务逻辑、不新建存储层、不改任何既有 `contracts/`、`core/`、`shell/`、`hosts/`、`editors/`、`adapters/`、`workers/`、`demo/s1/`、`demo/s2/`、既有测试、旧证据、正式应用源码、夹具；纯 Python 3.9 标准库、无 numpy/pandas/scipy/第三方依赖、无下载/安装/网络、不启动任何 GUI/Office/FlowJo/SPSS/Illustrator/EndNote/Zotero/ImageJ 窗口；合成夹具只写入 `--workdir`；未提交/推送；不使用 CodeBuddy。
3. 既有模块真实缺口（已报告未改）：仓库无既有 M4 联调层；FCS 只读子集与内部 `flowjo.workspace.v1` 非原生 `.wsp`；统计只基础频数/描述（无 I04–I08）；矢量仅 rect/ellipse 与 bars/points 数据图框（无 K04–K08/原生 `.ai`）；`editors/slides` 等既有编辑器不可跨编辑器导入，故新增 `demo/s3/s3` 侧组合层按公开端口连接。外部桌面软件/原生文件未验，显式登记。

## 2. 决定

### 2.1 `demo/s3/` 集成层结构（仅编排公开接口）

- 文件：`artifacts.py`（合成 S3 事件夹具）、`layout.py`（`LinkedLayoutBoard`）、`workflow.py`（`S3Workflow`）、`citations.py`（`run_s4_citations` 复用 `demo/s2/citations.py` 公开 `S4CitationWorkflow`）、`capabilities.py`（集成能力/外部未验）、`__init__.py`、`README.md`。不复制事件/统计/矢量/文献业务逻辑；`demo/s3` 可导入标准库与既有工作台层，`tests/demo03/run_tests.py` 为仅标准库薄入口（不导入第一方模块）。
- **S3 合成夹具 `artifacts.py`**：`S3_EVENTS` 8 事件×4 通道 FLOAT32：
  `(x,y,score,group)` = `(0,0,1,1)`、`(1,1,2,1)`、`(2,1,3,1)`、`(3,2,4,2)`、`(4,0,5,2)`、`(5,2,99,1)`、`(6,1,6,2)`、`(7,3,7,2)`；FCS3.0 列表模式小端字节 + 内部 `flowjo.workspace.v1` 清单写入 `workdir/synthetic/s3-events.fcs` 与 `s3-workspace.json`（`sample-0001`，locator `samples/s3-events.fcs`，SHA-256 校验；只读，散列前后不变）。不生成/读取 `.wsp` 或用户样本。
- **S3 `S3Workflow`**：
  - 导入：`resolve_workspace_samples(manifest_text, {locator: bytes})` → `EventSession.import_workspace`；样本 `sample-0001` 共 8 事件，稳定 ID `event-000001..000008`。
  - 门控：父矩形门 `gate-0001`（x∈[1,10], y∈[-10,10] → event-000002..8，7/8）、子矩形门 `gate-0002`（x∈[3,10], y∈[-10,10]，parent=gate-0001 → event-000004..8，5/8，占父 5/7、占全集 5/8）；`refresh_statistics()` 后统计有效。
  - 变量字典与标准化字段/单位注册表：`FIELD_SPECS` `field-0001..0004` → `StatisticsSession` `var-0001..0004`（名 x/y/score/group；score `numeric/scale/decimals=1/label=信号强度/unit=a.u./userMissing discrete [99]`；group `numeric/nominal/decimals=0/label=处理组/unit=code/valueLabels 1=对照,2=处理`；x/y unit=a.u.）。`standardized_fields()`/`locate_field(field_id)` 返回字段/变量/来源通道/单位/值标签/缺失规则及 `sha256:` 注册表摘要；所有事件原始行均保留在统计会话 8 行（`row-0001..0008`），子集通过 `StatisticsSession.apply_filter` 条件（父/子矩形 x_min 下界 `op=and`）表示，输出参数 `inputRowIds` 与子集 `event-…` 按稳定后缀映射（`event-000004→row-0004` 等）逐行核对；S3 映射按其合成长方形 x_min 门实现（其它门形状/通道不支持，登记限制）。
  - 输出与初始数值：out-0001（score 描述）有效 4、缺失 1（用户 1）、均值 5.5、和 22、中位 5.5、最小 4、最大 7、样本方差 5/3、标准差 √(5/3)；out-0002（group 频数）对照 1、处理 4；out-0003（score 频数）4/5/6/7 各 1 + 用户缺失 99 计 1；`workers.statistics` 1.0.0 + 确定性 runId/inputDigest；`locate_output` 反查变量/参数/行 ID。输出对象记录 `parameters.missingRules`/`filterId`/`inputRowIds`。
  - **stale 语义**：`update_upstream_parent(x_min,x_max,y_min,y_max)` 调 `EventSession.update_gate(gate-0001,...)`；成功后 EventSession `statisticsStale=true`、`gate_members(child)` 返回 PACT `ErrorResponse invalid_command/statistics_stale`；集成 `stale=true/current=false`，`current_summary()`、`render_layout()`、`sync_layout_from_statistics()` 均显式返回 `invalid_command/statistics_stale`（不返回旧数值冒充当前），`stale_view()`/`layout_status()` 标 `stale=true/current=false/valuesAreCurrent=false`、旧输出历史状态 `stale`、帧绑定 `current=false`；标准化字段摘要/变量元数据/统计原始行摘要不变、`recalc_port` 通知仍为 0；旧图框对象未被静默改写但集成拒绝将其作为当前版式读取/渲染。无效门界/越界门更新返回 PACT `validation_failed/invalid_gate_bounds|gate_out_of_bounds` 且快照/`stale`/probe 不变。
  - **显式 refresh**：`refresh()` 调 `EventSession.refresh_statistics()` → 重新应用统计筛选条件（新 `filter-0002`，子集 event-000006..8，3/3，占父 1.0、占全集 3/8，inputRows row-0006..8）→ 新输出 out-0004（有效 2/缺失 1/均值 6.5/和 13/中位 6.5/方差 0.5/标准差 √0.5/最小 6/最大 7/缺失规则仍 [99]）、out-0005（对照 1/处理 2）、out-0006（有效 6、7 各 1 + 用户缺失 99 计 1）；旧输出状态 `superseded`、新状态 `current`；字段/变量元数据与原始行不变；同步两个链接图框：A 内容 `bars ["validN","missingN","mean"]=[2,1,6.5]`、B 内容 `bars ["对照","处理"]=[1,2]`，sourceVersion/bindingVersion 1→2，外框几何/样式/面板字母/图层顺序/画板不变，`recalc_port.notify` 仅两次 frame 更新（A/B），`frameDataUpdateCount=2`；非 stale 时 `refresh()` 为 no-op（0 通知）。刷新/写入失败时保留 stale 守卫状态（返回错误，不静默置 current）。
  - **版式隔离/第二文档/快照**：`LinkedLayoutBoard` 用 `VectorSession` + `adapters.vector_render` 建 `artboard-0001` 两层（标题形状 + 面板 A frame-0001/link-0001 与面板 B frame-0002/link-0002）及 `artboard-0002` 图例；`move_artboard`/`reorder_layer` 等布局操作不改统计/事件快照、current summary、帧几何/内容/绑定与帧更新计数（probe 0），仅导出图层顺序按 K02 预期变化；`make_layout_document(offset_y=300)` 创建同 source/version 但帧页面 y=370 的独立 `LinkedLayoutBoard`（深拷贝，不共享版式状态），主管版操作/重开后不影响第二文档快照。`to_snapshot()/from_snapshot()`（schema `demo03.s3.workflow.v1`）保存事件/统计/版式/字段/输出历史/stale；重开 exact snapshot 相等、摘要/版式/SVG SHA 一致，并可继续父门更新+`refresh()` 生成 out-0004..6 且原工作流不变。
- **S4 引文 `citations.py`**：`run_s4_citations(profile, root)` 复用 `demo.s2.citations.S4CitationWorkflow`（公开组合 MOD-J `ReferenceSession`/`CitationPort` + MOD-F `DocumentSession`）；`endnote`（默认 numeric，可切 author-year）与 `zotero`（默认 author-year，可切 numeric）两配置独立 workdir 各跑核心路径：RIS+BibTeX 导入、duplicate 组 `ref-0001/ref-0003`、带页码引文 p.20/pp.10-12/p.5/p.3 合并且旧引文重定向、合并填补 ISBN/PMID 与迁移 att-0002、undo 精确复原/redo 重新应用、样式切换只改引文显示段落与书目（文献库快照、正文/批注/页眉、块数 8 不变、切回复原）、正文↔条目↔附件（metadata att-0001 + sandbox-ref att-0002 mergedFromEntryId ref-0003）↔书目双向定位、三快照重开与重开后再切换、合成附件文件散列不变且两配置独立。`demo/s3` 不修改 `demo/s2`、MOD-J、MOD-F。

### 2.2 能力差异与外部未验（`demo/s3/capabilities.py`）

- 集成能力 8 项：`supported=5`（S3 事件→门控子集→统计→字段/单位→组版管线、S3 stale/refresh、S3 版式隔离/第二文档/快照、S4 引文链两配置、S4 同图组版更新）；`limited_degradation=1`（合成 FCS/工作区子集 + workers.statistics 基础频数/描述 + SVG rect/ellipse/bars/points 子集）；`unsupported=1`（I04–I08、K04–K08、原生 WSP/SAV/ZSAV/SPV/AI/PDF 等交换）；`unverified_external=1`（真实 FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ 桌面软件）。`module_capability_summaries()` 汇总 events/statistics/vector 各 3/1/5/1；`unverified_external_reports()` 聚合集成与三模块外部未验报告，全部 `verified=false`、不启动/不下载/不安装/不读写用户数据/库/工程/字体/配置；所有错误路径保持 PACT ErrorResponse Schema 合法与快照不变。

## 3. 影响对象、兼容、限制与回退

- 新增：`demo/s3/`（`__init__.py`、`artifacts.py`、`capabilities.py`、`citations.py`、`layout.py`、`workflow.py`、`README.md`）；`tests/demo03/run_tests.py` 仅标准库薄入口 + `tests/demo03/README.md`；`tools/demo03/run_demo03_tests.py`（16 断言：B01–B07、S3_01–04、S4_01–03、C01–C02）；`docs/workstation/evidence/DEMO-03/DEMO-03-build-01/`（14 文件含 ADR-12、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（DEMO-03 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、既有测试、旧证据、正式应用源码、夹具；prestate 1364 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 已知限制：`S3Workflow` 仅把矩形 x_min 父/子门映射到统计 x>=阈值 filter（其它门形状/通道/多边形未实现；y 覆盖样本）；初始统计表包含全部 8 事件行，子集用视图筛选而非物理删行；stale 状态旧输出留在历史但由状态/错误守卫拒绝作为当前读取或渲染；`refresh()` 每次新输出 ID 递增、旧输出标 superseded；集成层不外推真实 FlowJo/SPSS/Illustrator 语义；`demo/s3` 引用 `demo/s2` 公开类，若 `demo/s2` 变动会影响 S4 包装（本卡未改）。
- 未验：真实 FlowJo/IBM SPSS Statistics/Adobe Illustrator/EndNote/Zotero/Office-WPS/ImageJ 桌面软件，原生 `.wsp/.sav/.zsav/.spv/.ai/.ait/.pdf/.enl/.rdf/.sqlite/.docx/.pptx/.xlsx` 交换，I04–I08/K04–K08，GUI/输入法/录屏，Windows/Linux，并发/性能门槛（PLAN 26–30）；未下载/安装/启动任何外部桌面程序，未读取/写入用户真实工作区/样本/文献库/工程/字体/配置；image/demo02 回归使用仓库隔离 `构建/imagej/` headless 资产并关闭 helper。
- 回退：删除新增 `demo/s3/`、`tests/demo03/`、`tools/demo03/`、`docs/workstation/evidence/DEMO-03/`；恢复 `tasks.json` DEMO-03 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从事件子集进入统计表，再置入图版」），删除 HANDOFF 顶部 DEMO-03 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
