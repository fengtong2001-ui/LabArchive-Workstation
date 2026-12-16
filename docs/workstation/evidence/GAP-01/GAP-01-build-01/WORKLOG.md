# GAP-01-build-01 施工记录（WORKLOG）

工单：GAP-01「登记全模块剩余差距」（M5，role 质量，depends DEMO-03；scope「参考目录和逐项结果矩阵」；accept「按产品及平台拆分 P1/P2 扩展任务并报告全部差距，未验不算通过」；resume「从未达标的高频功能生成独立子卡」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 施工范围与步骤

1. 读取 `docs/workstation/PLAN.md` 第 03 节（分母/权重 P0=5、P1=3、P2=1；未验/阻塞计入分母且计 0；按产品与平台分别计算；目标加权≥95%、条目≥90%、每平台 P0 100% 全绿；不得声称整体还原百分比）、第 04/06–12 节、26/28/29/30 节；`docs/workstation/catalog.tsv`（104 条种子清单、13 参考配置×8、D 拆 ImageJ/Fiji 与 J 拆 EndNote/Zotero、39 P0/39 P1/26 P2；明确只读不得修改）；`tasks.json` 34 项任务及各模块 accept/scope/state；MOD-A–K、DEMO-01/02/03、MIG-01、ADR-01/02、REF-01、PACT-01 等既有证据 README/能力差异/09-final-check；`mac`/`win` 旧应用状态与 Windows 实机缺失（WIN-01 TODO）。
2. 捕获 `00-pre-state.json`：受保护旧文件 1412（排除 `tasks.json`/`HANDOFF.md`/`STATUS.md` 三个交接文档、新增 `tools/gap`/`tests/gap`/`evidence/GAP-01`；包含 `catalog.tsv`、全部既有模块/证据/tools/migrate/tests/migrate）、参考夹具 7、冻结 contracts 56 差异 0、catalog SHA-256 `0ece6bac…`/104 行、`check.py`/`--baseline` 基线、GAP-01 TODO/current=GAP-01/DONE 29/34、git 状态。随后把 GAP-01 置 ACTIVE（owner 我，current 保持 GAP-01，其余任务不变）。
3. 新增 `tools/gap/envelope.py`：PACT 1.0.0 信封/canonical JSON/SHA-256。
4. 新增 `tools/gap/assessments.py`：对全部 104 catalog ID 给出 macOS arm64 逐项评估（状态、真实存在的证据路径、中文差距说明、限制、未验项、依赖、建议验收补充）；Windows 平台统一在 `report.py` 生成 `unverified`（WIN-01 TODO，0 分）。
   - 严格口径：`passed_within_documented_scope` 仅用于既有已复核内部/无头断言满足 catalog 操作与通过条件且能力 supported 的行（A01–A03、B01、C01/C03、D01–D03-ImageJ、E01–E03、F01–F03、G01–G03、H01–H03、I01–I03、J01/J03/J04 两配置、K01–K03，共 33 条）；`partial` 用于部分实现/有限降级/有未验子条件（B02/B03 有限降级、B04/B05 部分、C02 Welch CI 无独立基准、D01–D03-Fiji 仅内部配置档、D04-Fiji 仅 frame/channel 元数据、D05 ImageJ/Fiji 仅 helper 阈值能力、E06 线性拟合有限降级、F04–F06 部分、J02 CitationPort 文档引文锚点有限降级、J06 无保存筛选、K06 仅 SVG 子集，共 20 条）；`unverified` 用于 B06 真实 WPS 重开三格式；其余 50 条为模块明确 unsupported/未实现，记 `not_implemented`。
5. 新增 `tools/gap/report.py`：严格校验 catalog（表头、104 行、字段非空、ID 唯一、优先级 3-3-2/配置 8 行单一模块、总权重 338）与评估覆盖/状态/证据路径存在（拒绝绝对路径/`..`/仓库外）；构建 104 行×2 平台矩阵（`gap.matrix.v1`）、按配置×平台/模块/优先级汇总（`gap.summary.v1`，含免责声明与阈值）、全量差距与 P0 阻断（`gap.gaps.v1`）、128 张 P1/P2 扩展子卡（`gap.p1p2-extension-cards.v1`）、外部软件与平台未验登记（`gap.external-platform.v1`，14 项外部软件/环境 + 5 项全局未验）；确定性写 9 个 JSON/Markdown 文件。错误统一返回 PACT ErrorResponse（Schema 合法）；`generate_files` 先构建成功才写输出目录。
6. 新增 `tools/gap/generate_gap_report.py`（CLI，`--out-dir` 须全新/空）、`tools/gap/__init__.py`、`tools/gap/README.md`；新增 `tests/gap/run_tests.py` 仅标准库薄入口（无第一方导入）+ `tests/gap/README.md`；`tools/gap/run_gap_tests.py` 16 断言（B01–B05、G01–G11）。
7. 运行测试并修正自测问题（见 §2）；A/B 确认 02 去 `ranAt` 一致、03–07 九文件字节一致、无绝对路径；最终全量校验与证据 01–09 写入（18 文件），更新交接资料并置 REVIEW（不置 DONE）。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **`run_gap_tests.py` 语法错误**：G05 初稿残留一段无意义死循环表达式，括号不匹配导致 `SyntaxError`。删除该死代码（其原意仅演示按配置重算，已由后续逐配置断言覆盖）；修正后测试正常执行，未放宽断言。
2. **B03 静态 token 扫描误报 `PIL`**：`assessments.py` 的 H06 差距说明引用 FCS 关键字 `$SPILLOVER`，包含子串 `PIL`，被初版朴素 `tok in txt` 误报。修正静态扫描：对其余第三方 token 保留子串检测，对 `PIL` 使用独立词边界正则 `(?<![A-Za-z])PIL(?![A-Za-z])`；未减少任何依赖/网络/GUI 检查。
3. **G08 外部配置覆盖计数**：外部软件登记有意包含 14 项（13 个 catalog 配置 + MIG-01 真实旧版 LabArchive），初版测试错误要求覆盖集合恰等于 13 个配置导致 `profilesCovered=14` 失败。修正断言为 13 个配置必须是覆盖子集且包含 `LabArchive legacy`、总数 14，符合实际覆盖与额外登记。
4. **工具 README 初稿计数笔误**：初稿“30 条未达标/有限降级/未验状态”表述不准确（实际 macOS 通过 33/partial 20/not_implemented 50/unverified 1）。按实测全量状态分类与 P0/P1/P2 计数重写工具 README 的口径段落。
5. **文档小笔误**：ADR-14 的“PLAN”误写为“PLAC”、README 表格多余英文词 `goals：`，已修正；未改变任何结论。
6. **严格非通过口径的复核**：逐项检查已知有限降级/部分证据（B02/B03、C02、D-Fiji、E06、J02、K06）均标 `partial` 而非通过，Windows 全部 `unverified` 计 0；`passed_within_documented_scope` 仅保留 33 条内部已复核 supported 行，未把有限降级/未验写成通过。

修正后 `tests/gap`：**16 PASS / 0 FAIL**，exit 0；A/B 新 workdir/out-dir 去 `ranAt` 一致且 03–07 九文件字节一致。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/gap/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY GAP-01 pass=16 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt` 一致、03–07 九文件一致）。
- `tests/m1/run_m1.py`：6/6、215 断言 exit 0。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0 均 exit 0（既有代码/断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（计数见 08/09）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current GAP-01`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1412 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；catalog `0ece6bac…` 未变；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无残留旧版应用/Office/外部桌面/ImageJHelper 主进程（仅既有 macOS WPS Finder 扩展 appex 自 Dec 16 起由系统管理，非测试启动）。
- 关键实测值：catalog 104 行/13 配置/39 P0·39 P1·26 P2/总权重 338；矩阵 104 行×2 平台=208 记录；macOS arm64 通过 33（31 P0+2 P1：J04 EndNote/Zotero）得分 161/338=47.6331%、未加权 33/104=31.7308%；partial 20、not_implemented 50、unverified 1（B06）；P0 阻断 47（macOS 8：B02/B03/C02/D01-Fiji/D02-Fiji/D03-Fiji/J02-EndNote/J02-Zotero；Windows 39 全部 P0）；全量差距 175；P1 未达标 76（37/39）、P2 未达标 52（26/26）；P1/P2 子卡 128（macOS 63/Windows 65；P1 76/P2 52）；Windows 104 全部 unverified、0/338；外部未验 14 项 + 全局未验 5 项；配置得分 Excel15/WPS5/Prism10/ImageJ15/Fiji0/Origin15/Word15/PowerPoint15/FlowJo15/SPSS15/EndNote13/Zotero13/Illustrator15。
- 证据 18 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-gap-tests.json`、`02-gap-tests.txt`、`03-gap-matrix.json`、`04-summary-by-profile-platform.json`、`04-summary-by-profile-platform.md`、`05-gaps-and-p0-blockers.json`、`05-gaps-and-p0-blockers.md`、`06-p1p2-extension-cards.json`、`06-p1p2-extension-cards.md`、`07-external-unverified-and-platforms.json`、`07-external-unverified-and-platforms.md`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-14-gap-registry.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实 Excel/WPS/Prism/ImageJ/Fiji/Origin/Word/PowerPoint/FlowJo/SPSS/EndNote/Zotero/Illustrator 桌面软件、真实 GUI/窗口/菜单/系统输入法/剪贴板/录屏、真实原生格式往返、真实用户数据/库/工程/配置均未验；未下载/安装/启动任何外部桌面程序或 GUI，未读取/写入真实用户数据/库/配置。
- Windows x64 无实机/宿主证据（WIN-01 TODO，不下载/安装 VM），全部 104 条按未验 0；PLAN 第 27 节性能/并发/断电/大文件门槛未验；本报告不是整体还原百分比宣称。
- 评估表为对既有已复核证据与 catalog 通过条件的静态映射；工具运行时只验证结构/计数/权重/子卡对应/证据路径存在，不重跑模块实现或替代真实外部软件验收；P1/P2 子卡仅写入证据，不改 `tasks.json` 34 项任务表。

## 5. 交接与回退

- `tasks.json`：GAP-01 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 GAP-01-build-01，2026-12-17），evidence 18 项，reviewer/blocker 空，current 保持 GAP-01），不置 DONE；其余 33 项任务定义/依赖/状态未改（DONE 29、TODO 4）。`HANDOFF.md` 顶部追加 GAP-01 条目；`check.py --sync` 重建 `STATUS.md`。
- 独立复核建议：全新临时目录串行运行 `tests/gap/run_tests.py` A/B（预期 16/0 exit 0，02 去 `ranAt` 一致、03–07 九文件一致）、`tests/m1/run_m1.py`（6/6、215 断言）、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03/migrate、`tools/arch/check_deps.py`（0 违规）与 `check.py` 三模式；抽查 03–07、ADR-14、README/WORKLOG；核对 104 行矩阵/权重/得分/P0 阻断/128 子卡/外部登记/prestate 与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `tools/gap/`、`tests/gap/`、`docs/workstation/evidence/GAP-01/`；恢复 `tasks.json` GAP-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从未达标的高频功能生成独立子卡」），删除 `HANDOFF.md` 顶部 GAP-01 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收。
