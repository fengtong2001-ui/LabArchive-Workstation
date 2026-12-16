# DEMO-03-build-01 施工记录（WORKLOG）

- 日期：2026-12-17
- 任务：DEMO-03「专业分析与组版联动」（M4，role 集成，depends MOD-E/MOD-H/MOD-I/MOD-K；scope「S3、S4、专业模块回归」；accept「完成 S3、S4，S1 与 S2 无回归」；resume「从事件子集进入统计表，再置入图版」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 DEMO-03-build-01）
- 接手：核对 MOD-K 复核 DONE、current=DEMO-03、34 tasks、DONE 27/34；记录 `00-pre-state.json`（1364 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、参考夹具 7 文件散列、新目录起始不存在、DEMO-03 TODO/current=DEMO-03）；DEMO-03 置 ACTIVE（owner 我），current 保持 DEMO-03；`check.py --sync` 与 check 0。

## 1. 设计与实现

1. 读取 DEMO-03 任务卡、PLAN 第 04 节 S3/S4 场景、06–12 节、22/23/19/25/24/20 节模块基准、26–30 节；核对 PACT-01 `contracts/` 1.0.0、ARCH-01；查看既有公开接口/风格：`demo/s1`、`demo/s2`（`workflow.py`、`citations.py`、`README.md`）、`adapters/flow_formats`、`editors/events`、`workers/statistics`、`editors/statistics`、`editors/vector`、`adapters/vector_render`、`editors/references`、`editors/document`、`core/project`、`shell`。
2. 写 ADR-12：决定新增 `demo/s3/` 集成层（`S3Workflow` + `LinkedLayoutBoard` + `run_s4_citations` + `capabilities` + `artifacts`）；S3 合成 8 事件×4 通道表/父子矩形门/统计变量字典与字段单位注册表/输出/链接图框；stale 守卫与显式 refresh；版式隔离、第二文档独立、快照重开；S4 复用 `demo/s2.citations.S4CitationWorkflow` 跑 endnote/zotero 两配置；S4 同图组版更新保留版面；能力/外部未验/回退。
3. 新增 `demo/s3/`：
   - `artifacts.py`：`S3_EVENTS` 8 事件 `(0,0,1,1),(1,1,2,1),(2,1,3,1),(3,2,4,2),(4,0,5,2),(5,2,99,1),(6,1,6,2),(7,3,7,2)`；`build_s3_fcs` FCS3.0 FLOAT32 小端列表模式（channels x/y/score/group + labels/ranges/合成 keyword）；`build_s3_manifest` 内部 `flowjo.workspace.v1` 清单（sample-0001/locator/sha256）；`write_s3_fixture(root)` 只写 workdir `synthetic/s3-events.fcs`、`synthetic/s3-workspace.json`。
   - `layout.py` `LinkedLayoutBoard`：`VectorSession`（默认 `artboard-0001` 800×600 + 标题形状 + `layer-0002`；frame-0001/link-0001 面板 A，frame-0002/link-0002 面板 B；`artboard-0002` 图例）+ `adapters.vector_render`（`render_artboard/render_document`）；`update_frame_a/update_frame_b`；`layout_info/binding_a/binding_b/snapshot/from_snapshot`；`make_second_document(offset_x, offset_y)` 生成同 sourceId/sourceVersion/content/panel/style 但页坐标偏移的独立深拷贝文档。
   - `workflow.py` `S3Workflow(root, recalc_port)`：要求全新空 workdir；写夹具→读取只读字节/清单→`resolve_workspace_samples`→`EventSession.import_workspace`；父门 `gate-0001` x∈[1,10],y∈[-10,10]、子门 `gate-0002` x∈[3,10],y∈[-10,10] parent=gate-0001；`refresh_statistics`；`StatisticsSession` 注入 `StatisticsEngine`，按 `FIELD_SPECS` 建 4 变量 `var-0001..0004`（x/y/score/group；score 用户缺失 99；group 值标签 1=对照/2=处理；字段注册表 `field-0001..0004` 保留单位 a.u./a.u./a.u./code 与来源 sample/channel）；初始统计 filter `filter-0001`（父/子矩形 x_min 条件 `and`）→ `run_descriptive(score)`/`run_frequency(group)`/`run_frequency(score)` 得 out-0001/0002/0003；`build_summary()` 汇总 subset（parent/child event IDs/count/百分比/statsFilterId/statsFilterCondition/inputRowIds/eventRowMapping/mappingMatches）、输出节点数值与参数、字段 digest；`standardized_fields()/field_registry_digest()/locate_field()`；`current_summary()` stale 时返回 PACT ErrorResponse `invalid_command/statistics_stale` 否则 ok summary；`stale_view()` 显式 stale/current=false/valuesAreCurrent=false/旧输出状态 stale/帧绑定 current=false；`update_upstream_parent(...)` 调 `EventSession.update_gate` 成功后捕获 `gate_members(child)` 的 `statistics_stale` 错误、标 stale、旧输出状态 stale、记录 staleContext；`refresh()` 调 `EventSession.refresh_statistics`→重应用 filter→新输出（旧 `superseded`，新 `current`）→构造摘要→更新图框 A/B（_frame_a_data=有效N/缺失N/均值 bars；_frame_b_data=分组频数 bars；sourceVersion/bindingVersion 递增）→probe 通知仅两次 frame 更新；`layout_status()`/`render_layout()`/`sync_layout_from_statistics()` 在 stale 时拒绝（`invalid_command/statistics_stale`）当前态返回版式/渲染；`make_layout_document` 创建第二文档；`to_snapshot/snapshot_json/from_snapshot` 新增 `demo03.s3.workflow.v1` 快照；`EXTRAS` 数据供证据。
   - `citations.py` `run_s4_citations(profile, root)`：导入 `demo.s2.citations.S4CitationWorkflow`，跑 `run_core()` 并将结果压成确定性摘要（profile/styles、imports RIS/BibTeX/duplicates、citationsBeforeMerge、mergeUndoRedo.mergeResult/merged/undo/redo/locateC3/attachments、styleSwitch 标记/显示/书目、snapshotReopen 标记/定位/重开切换、附件散列）。
   - `capabilities.py`：`demo03-m4-integration` 配置、8 项能力（supported=5、limited_degradation=1、unsupported=1、unverified_external=1）、`capability_diff`、`module_capability_summaries`、`unverified_external_reports`（集成 + events/statistics/vector，全部 verified=false、不启动/下载/安装/读写外部桌面/用户数据）。
   - `__init__.py`、`README.md`。
4. 新增 `tests/demo03/run_tests.py` 薄入口（仅 `__future__/os/subprocess/sys/pathlib`，无第一方导入）+ `tests/demo03/README.md`；`tools/demo03/run_demo03_tests.py` 16 断言（B01–B07、S3_01–04、S4_01–03、C01–C02）：B 边界静态/薄入口/错误 Schema/合成夹具解析；S3 初始事件/门控/统计/字段单位/输出映射；S3 父门更新 stale 守卫/refresh 数值/元数据保持/图框与 SVG 外框保持/probe；S3 布局操作 0 重算/第二文档/快照重开继续；S3 错误路径；S4 endnote/zotero 引文；S4 同图更新版面保持/第二文档/错误/渲染/重开；C 能力/外部未验。
5. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、既有测试、旧证据、正式应用源码、夹具；未下载/安装依赖；未启动任何 GUI/外部桌面程序；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **`S3Workflow.refresh()` 在 stale 标志清除前调用 `build_summary()`**：`build_summary` 检测 `self.stale` 抛 `ValueError: summary is stale; refresh required`。修正为 refresh 在生成新输出后先清 `stale/stale_context` 再构造摘要，失败时恢复旧 stale 上下文；成功后才更新版式帧。实现修正，验收未放宽。
2. **测试表达式在 refresh 后读取实时 stale/probe/旧帧状态造成误报**：S3_02 初版 `check(...)` 内写 `w2.stale is True`、`w2.events.summary()["statisticsStale"] is True`、`probe2.calls == []`、`w2.board.layout_info()["frameA"]["content"] == [4,1,5.5]`，但断言在 `refresh()` 之后才求值，stale/probe/旧帧已变为刷新后的新状态，导致功能正确却失败。改为 refresh 前捕获 `was_stale`、`stale_context_snapshot`、`stale_events_summary`、`stale_frame_a_values/stale_frame_b_values`、`stale_probe_calls` 并在断言中比较这些快照；对刷新后状态继续核对 `w2.stale is False`、`probe2` 两次新 frame 通知、新值 6.5/2/1 等，未放宽验收。
3. **S3_03/S4_03 快照重开 SVG SHA 期望时机**：图层重排（K02 预期行为）改变整份 SVG 图层组顺序，初版仍把重开后 SVG SHA 与重排前 `old_svg_sha`/`render1` 比较导致 false。修正为在布局重排后捕获 `svgShaAfterLayout`/`render_after_layout`，重开核对等于重排后 SHA，并另记录重排前/刷新后（S3）或更新后/重排后（S4）SHA 变化；版式/图框/第二文档不变断言保持。
4. **S4_03 `KeyError: 'content'`**：`binding_a()` 返回 `get_frame_binding`（含 binding/geometry/style/contentDigest，不含 content 字段）；初版误用 `reopen_bind_a["content"]`。改为从 `reopened.vector.get_object("frame-0001")["object"]["content"]` 读取重开后继续更新内容 `[3.0,1.0,6.5]`，并核对 sourceVersion/bindingVersion 3。
5. **S4_03 冻结/锁定错误快照比较时机**：初版将错误批次后的快照与“冻结中”快照比较（解冻提交后自然不同）。修正为分别核对：冻结态错误前后快照逐字段相等（`snap_after_frozen == snap_frozen`）、解冻后错误批前后相等（`snap_after_cases == snap_before_errors`）、锁定态错误前后相等（`snap_after_locked == snap_locked`）、解锁后对象锁标志/绑定/内容/第二文档恢复且 probe 仅 1 次；删除无效占位辅助。
6. **测试清理**：移除编写过程中的重复占位块/占位断言，保留单一完整断言；最终 16 条检查（B01–B07、S3_01–04、S4_01–04 中 S4 为 3 条、C01–C02）与 README 计数一致。
7. **能力计数口径**：README 初稿写混合计数，按 `CAPABILITIES` 实际 8 项（supported=5、limited_degradation=1、unsupported=1、unverified_external=1）修正，与测试输出及证据一致。

修正后 `tests/demo03`：**16 PASS / 0 FAIL**，exit 0；A/B 新临时目录去 `ranAt` 后 02 JSON 一致、03–07 场景 JSON 一致。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/demo03/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY DEMO-03 pass=16 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/demo01/run_tests.py` S1：35/0 exit 0；`tests/demo02/run_tests.py` S2：43/0 exit 0；`tests/m1/run_m1.py`：6/6、215 断言 exit 0。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0 均 exit 0（既有代码/断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（246 文件/144 py/1 JS-TS、620 imports、170 解析边；layers adapters=37, contracts=51, core=11, editors=63, hosts=10, shell=7, tests=53, workers=14）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current DEMO-03`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1364 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/Office/FlowJo/SPSS/Illustrator/EndNote/Zotero/Origin/ImageJHelper/Java 残留进程。
- 关键 Q 数值：S3 初始子集 5/8（父 7/8，占父 5/7）：score 有效 4/缺失 1/均值 5.5/和 22/中位 5.5/方差 5/3/标准差 √(5/3)，group 对照 1/处理 4，score 频数 4/5/6/7 各 1 + 用户缺失 99 计 1；父门改 x≥5 后子集 3/8（父 3/8，占父 1.0）：score 有效 2/缺失 1/均值 6.5/和 13/中位 6.5/方差 0.5/标准差 √0.5，group 对照 1/处理 2，score 频数 6/7 各 1 + 用户缺失 99 计 1；S4 endnote 默认 numeric→author-year、zotero 默认 author-year→numeric；合并 ref-0003→ref-0001；附件 att-0002 迁移/mergedFromEntryId ref-0003；同图组版更新 frame-0001 到 source v2/binding v2 后 frame-0002 对象与 SVG 组完整不变、外框/面板字母行不变、第二文档不变。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-demo03-tests.json`、`02-demo03-tests.txt`、`03-s3-events-statistics.json`、`04-s3-stale-refresh-isolation.json`、`05-s4-citations.json`、`06-s4-layout-same-figure.json`、`07-capabilities-external.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-12-m4-integration-s3-s4.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实 FlowJo/IBM SPSS Statistics/Adobe Illustrator/EndNote/Zotero/Office-WPS/ImageJ 桌面软件、原生 `.wsp/.sav/.zsav/.spv/.ai/.ait/.pdf/.enl/.rdf/.sqlite/.docx/.pptx/.xlsx` 交换、I04–I08/K04–K08、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）未验；未下载/安装/启动任何外部桌面程序，未读取/写入用户真实数据/库/工程/字体/配置。
- `S3Workflow` 仅把矩形 x_min 父/子门映射到统计 x>=阈值条件（其它门形状/通道未实现）；统计表保留全部 8 原始行，子集通过 `apply_filter` 视图筛选表达（不物理删行）；stale 时旧输出保留在统计会话历史但集成守卫拒绝对外作为当前摘要/版式；refresh 每次产生新输出 ID 并标旧输出 superseded；`demo/s3/citations.py` 复用 `demo/s2/citations.py` 公开类（未改 demo/s2）；SVG 渲染为 rect/ellipse/bars/points 子集，`frameDataUpdateCount` 累计不随撤销递减；无新建存储层。

## 5. 交接与回退

- `tasks.json`：DEMO-03 置 REVIEW（owner 我，工单 DEMO-03-build-01，evidence 14 项，reviewer 空，current 保持 DEMO-03），不置 DONE；既有 DONE 未改；`HANDOFF.md` 顶部已加 DEMO-03 条目；`STATUS.md` 经 `check.py --sync`。
- 复核：全新临时目录串行运行 `tests/demo03/run_tests.py`（预期 16/0 exit 0）、`tests/demo01/run_tests.py`（S1 35/0）、`tests/demo02/run_tests.py`（S2 43/0）、`tests/m1/run_m1.py`（6/6 215 断言）、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/vector、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-12、README/WORKLOG；确认无残留进程/外部依赖/GUI/桌面程序且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `demo/s3/`、`tests/demo03/`、`tools/demo03/`、`docs/workstation/evidence/DEMO-03/`；恢复 `tasks.json` DEMO-03 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从事件子集进入统计表，再置入图版」），删除 HANDOFF 顶部 DEMO-03 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
