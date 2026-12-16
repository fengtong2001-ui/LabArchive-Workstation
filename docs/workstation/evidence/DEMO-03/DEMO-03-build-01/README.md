# DEMO-03-build-01 证据入口（专业分析与组版联动 M4 / S3 + S4）

工单：DEMO-03「专业分析与组版联动」（M4，role 集成，depends MOD-E/MOD-H/MOD-I/MOD-K；scope「S3、S4、专业模块回归」；accept「完成 S3、S4，S1 与 S2 无回归」；resume「从事件子集进入统计表，再置入图版」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 DEMO-03-build-01）。

路线：新增无头集成层 `demo/s3/`（只通过公开端口编排 MOD-H 事件/门控 → MOD-I 统计变量字典/输出 → MOD-K 链接图框组版与 `adapters.vector_render` 渲染；stale/refresh/字段单位注册表/版式隔离/第二文档/快照；S4 引文复用 `demo/s2/citations.py` 公开 `S4CitationWorkflow` 覆盖 endnote+zotero；S4 同图组版更新保留版面）；不复制业务逻辑、不新建存储层、不修改任何既有模块/测试/夹具。新增 `tests/demo03/run_tests.py` 薄入口 + README、`tools/demo03/run_demo03_tests.py`（16 断言）、ADR-12 与证据 14 文件。设计/限制/未验见 [ADR-12-m4-integration-s3-s4.md](ADR-12-m4-integration-s3-s4.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/work-demo03" --out-dir "$TMP/out-demo03"
# 预期 exit 0；SUMMARY DEMO-03 pass=16 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"   # S1 35/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"   # S2 43/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"     # 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-events" --out-dir "$TMP/o-events"
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-stats" --out-dir "$TMP/o-stats"
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vector" --out-dir "$TMP/o-vector"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）须存在（仅 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。合成 FCS/工作区/附件夹具只在各自全新 `--workdir` 生成；无网络、无下载/安装、不启动任何 GUI/外部桌面程序，不读取/写入用户真实数据/库/工程/字体/配置。

## 交付位置

- `demo/s3/`：`artifacts.py`（合成 S3 FCS/工作区夹具）、`layout.py`（`LinkedLayoutBoard`）、`workflow.py`（`S3Workflow`）、`citations.py`（`run_s4_citations` 复用 `demo/s2` 公开组合）、`capabilities.py`（集成能力/外部未验）、`__init__.py`、`README.md`。
- `tests/demo03/run_tests.py`（仅标准库薄入口）+ `tests/demo03/README.md`；`tools/demo03/run_demo03_tests.py`（16 断言：B01–B07、S3_01–04、S4_01–03、C01–C02）。
- 证据目录本文件所在 `docs/workstation/evidence/DEMO-03/DEMO-03-build-01/`（14 文件，见下表）；交接 `tasks.json`（DEMO-03 REVIEW/owner/evidence 14 项/reviewer 空/current=DEMO-03）、`HANDOFF.md` 顶部 DEMO-03 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **S3 事件表→门控子集→统计表→组版** | 合成 FCS/工作区（8 事件×4 通道 x/y/score/group；sha256 `d85bdd71…`，614 bytes，只读）；`EventSession` 父门 `gate-0001` x≥1 → `event-000002..8`（7/8），子门 `gate-0002` x≥3 且父为父门 → `event-000004..8`（5/8，占父 5/7、占全集 5/8）；`StatisticsSession` 变量 `var-0001..0004`（x/y/score/group；score 信号强度 numeric scale decimals1 用户缺失 99；group 处理组 nominal decimals0 值标签 1=对照/2=处理）；字段/单位注册表 `field-0001..0004`（a.u./a.u./a.u./code，digest `sha256:c51686d0…`）；初始输出 out-0001 有效 4/缺失 1（用户 1）/均值 5.5/和 22/中位 5.5/最小 4/最大 7/样本方差 5/3/标准差 √(5/3)，out-0002 对照 1/处理 4，out-0003 有效 4/5/6/7 各 1 + 用户缺失 99 计 1；输出 `inputRowIds row-0004..0008` 与 `event-000004..000008` 逐一映射；`locate_output` 反查变量/参数/引擎 workers.statistics 1.0.0/runId/inputDigest；组版图框 A/B 初始内容 A=[4,1,5.5]、B=[1,4]，渲染 SVG 确定性。 | `03-s3-events-statistics.json`、S3_01、B07、ADR-12 §2.1 |
| **S3 上游筛选变更→待更新→refresh** | `update_upstream_parent(5,10,-10,10)` 后 EventSession `gate_members(child)` 返回 `invalid_command/statistics_stale`；集成 `stale=true/current=false`；`current_summary()`/`render_layout()`/`sync_layout_from_statistics()` 均显式返回 `invalid_command/statistics_stale`（Schema 合法），`stale_view()` 标 `valuesAreCurrent=false`、旧输出状态 `stale`、帧绑定 `current=false`；旧帧内容未被静默更新（仍 [4,1,5.5]/[1,4] 但集成拒绝作为当前渲染），probe 0，变量/字段/原始行摘要不变。`refresh()` 后新输出 out-0004/0005/0006，旧 out-0001..3 标 `superseded`；子集 `event-000006..8`（3/3，占父 1.0、占全集 3/8，filter-0002，inputRows row-0006..8）；out-0004 有效 2/缺失 1/均值 6.5/和 13/中位 6.5/方差 0.5/标准差 √0.5/最小 6/最大 7/缺失规则仍 [99]；out-0005 对照 1/处理 2；out-0006 有效 6、7 各 1 + 用户缺失 99 计 1；变量元数据/字段 digest/原始值摘要完全不变；图框 A 内容 [2,1,6.5]、B 内容 [1,2]，sourceVersion/bindingVersion 1→2，几何/样式/面板字母/图层/画板不变，外框/面板字母 SVG 行不变，probe 仅 2 次更新（frame-0001/0002），no-op refresh 0 通知。 | `04-s3-stale-refresh-isolation.json`、S3_02、ADR-12 §2.1 |
| **S3 版式零重算/第二文档/快照重开 + 错误路径** | 移动 `artboard-0002`、重排 `layer-0002` 后统计/事件快照与 current summary 逐字段不变、probe 0、帧更新计数 0、帧几何/内容不变（绘制顺序按 K02 变为 frame-0002 先）；第二文档（同 source/version，面板 A/B y=370）在主管版操作/重开刷新后快照不变、probe 0；S3Workflow 快照重开 exact 相等、摘要/版式/SVG SHA 一致，重开后可继续父门更新+refresh 生成 out-0004..6、帧 v2 且原工作流快照/输出/探针不变。错误路径：非法门界（x_min>x_max `invalid_gate_bounds`）、越界门（`gate_out_of_bounds`）Schema 合法且快照/stale/probe 不变；stale 守卫错误与 refresh 后缺失变量/非法属性/crosstab 不支持/PDF 渲染不支持/缺字段/缺失数据/source 不匹配/未知图框全部 Schema 合法、原因匹配、快照逐字段不变、current 摘要/版式与 probe 2 次不变。 | `04-s3-stale-refresh-isolation.json`、S3_03–04、B06、ADR-12 §2.1–2.2 |
| **S4 引文段（endnote + zotero）** | 两配置独立各跑：RIS 2 条 + BibTeX 2 条（含 1 条 smith2020duplicate 重复导入）、重复组 `ref-0001/ref-0003`、4 条带页码引文（p.20/pp.10-12/p.5/p.3）合并 ref-0003→ref-0001（填补 ISBN/PMID、迁移 att-0002、别名 `ref-0003→ref-0001`、旧引文 `cit-0001` locate 重定向 ref-0001/附件 att-0001+att-0002（att-0002 mergedFromEntryId ref-0003））、合并后编号 4→3、undo 精确恢复/redo；numeric↔author-year 切换（endnote 默认 numeric、zotero 默认 author-year）只改引文显示段落与书目，文献库快照/正文/批注/页眉/块数 8 不变、切回复原；三快照重开（库/文档/引文端口）一致、重开后仍可切换样式且原库/文档快照不变；合成附件散列 endnote `1178efa1…`、zotero `2db991b1…` 各自不变且不同。 | `05-s4-citations.json`、S4_01–02、ADR-12 §2.1 |
| **S4 组版同图更新保留版面** | `LinkedLayoutBoard` 两个独立链接图框 A（panel A，frame-0001/link-0001，x40,y70,320×240）/B（panel B，frame-0002/link-0002，x420,y70,320×240）+ 标题形状 + `artboard-0002` 图例；更新 A（figure-A source v2/binding v2，bars [2,1,6.5]）仅改 A 内容/绑定/摘要，A 几何/样式/面板字母/link/name 不变，B 对象逐字段不变且 B SVG 组整段不变，A/B 外框+面板字母 SVG 行不变，导出顺序 `shape-0001,frame-0001,frame-0002` / panelLabels A,B / 画板层级不变；渲染重复一致且更新前后 SHA 变化；第二文档（同源同版本，帧 y=370）快照/位置不变、probe 0；主文档布局操作（移动 artboard-0002、重排 layer-0002）不改帧几何/内容/帧更新计数、probe 仍 1 次；冻结 B 刷新 `frame_frozen`、锁定 A 刷新 `object_locked`、source 不匹配 `source_id_mismatch`、缺失数据 `source_data_missing`、未知图框 `frame_not_found` 全部 PACT ErrorResponse Schema 合法且错误批次前后快照不变、旧值保留、probe 0 增加；快照重开一致、渲染 SHA 相同，重开后继续更新 A 至 source v3/binding v3、几何/面板不变。 | `06-s4-layout-same-figure.json`、S4_03、ADR-12 §2.1 |
| **能力差异/外部未验/边界/回归** | 集成能力 8 项：`supported=5`（S3 管线、S3 stale/refresh、S3 隔离/快照、S4 引文链、S4 同图组版）、`limited_degradation=1`（合成 FCS/工作区+基础统计+SVG 子集）、`unsupported=1`（I04–I08/K04–K08/原生交换）、`unverified_external=1`（真实外部桌面软件）；events/statistics/vector 模块摘要各 3/1/5/1；外部报告全部 `verified=false` 不启动/下载/安装任何外部桌面/GUI、不读写用户数据/库/工程/字体/配置；`demo/s3` 仅标准库+既有层导入无 GUI/网络/第三方 token；薄入口仅标准库；冻结 contracts 56 文件 0 差异；prestate 1364 受保护旧文件 0 变化、参考夹具 7 文件 0 变化；ARCH 0 违规；check.py 三模式 0；无残留进程/GUI；无提交/推送。 | `02-demo03-tests.json/.txt`、`07-capabilities-external.json`、`08-boundary-static.json`、`09-final-check.txt`、B01–B07、C01–C02、ADR-12 §2.2 |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（DEMO-03 TODO、current=DEMO-03、DONE 27/34）、冻结 contracts 56 核对 0 差异、1364 个受保护既有文件散列、参考夹具 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `demo/s3`、`tests/demo03`、`tools/demo03` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/外部桌面程序启动说明 |
| `02-demo03-tests.json` / `02-demo03-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**16 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-s3-events-statistics.json` | S3 合成事件表/门控子集/变量字典/字段单位/输出值/反查/初始组版图框 |
| `04-s3-stale-refresh-isolation.json` | S3 上游父门变更→stale 守卫→refresh 新输出/新画面；布局操作 0 重算/第二文档/快照重开继续；错误路径 |
| `05-s4-citations.json` | S4 endnote + zotero 引文链（导入/重复合并撤销重做/样式切换/双向定位/快照重开/附件散列） |
| `06-s4-layout-same-figure.json` | S4 同图更新仅改目标图框内容/绑定、面板/外框/其他图框/版面/第二文档不变、错误保留旧值、渲染/快照重开 |
| `07-capabilities-external.json` | DEMO-03 能力矩阵、events/statistics/vector 模块能力摘要、外部未验报告聚合 |
| `08-boundary-static.json` | B01–B07 边界静态结果 + prestate/保护文件/参考夹具/契约/ARCH 计数/回归摘要 |
| `09-final-check.txt` | 最终校验：tests/demo03 A/B 16/0、demo01 S1 35/0、demo02 S2 43/0、M1 6/6 215、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/vector、ARCH 0 违规、check.py 三模式 0、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-12-m4-integration-s3-s4.md` | ADR-12「M4 专业分析与组版联动集成层（S3 + S4）」 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/demo03` **16/0 exit 0**（A/B 新临时目录去 `ranAt` 一致，03–07 场景 JSON 一致）；S3 初始/刷新数值、stale 守卫、版式隔离、第二文档、快照重开、错误路径通过；S4 endnote/zotero 引文链与同图组版更新保留版面通过；C 能力/外部未验通过。
- **未验**：真实 FlowJo/IBM SPSS Statistics/Adobe Illustrator/EndNote/Zotero/Office-WPS/ImageJ 桌面软件，原生 `.wsp/.sav/.zsav/.spv/.ai/.ait/.pdf/.enl/.rdf/.sqlite/.docx/.pptx/.xlsx` 交换，I04–I08/K04–K08，GUI/输入法/录屏，Windows/Linux，并发/性能门槛（PLAN 26–30）；未下载/安装/启动任何外部桌面程序，未读取/写入用户真实数据/库/工程/字体/配置；无 numpy/pandas/scipy/第三方依赖。
- 交接：`tasks.json` DEMO-03 = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 DEMO-03-build-01，evidence 14 项，reviewer 空），不置 DONE；current 保持 DEMO-03，既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-12、README/WORKLOG，确认无残留进程/外部依赖/GUI/桌面程序且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `demo/s3/`、`tests/demo03/`、`tools/demo03/`、`docs/workstation/evidence/DEMO-03/`；恢复 `tasks.json` DEMO-03 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从事件子集进入统计表，再置入图版」），删除 HANDOFF 顶部 DEMO-03 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
