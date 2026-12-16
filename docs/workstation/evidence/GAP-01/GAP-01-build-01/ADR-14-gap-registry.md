# ADR-14 M5 全模块剩余差距登记（GAP-01）

- 决策编号：ADR-14
- 日期：2026-12-17
- 关联任务：GAP-01「登记全模块剩余差距」（工单 GAP-01-build-01；M5，role 质量，depends DEMO-03；scope「参考目录和逐项结果矩阵」；accept「按产品及平台拆分 P1/P2 扩展任务并报告全部差距，未验不算通过」；resume「从未达标的高频功能生成独立子卡」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；本报告不是对整体还原百分比的宣称，只是当前已验收/未验差距登记。
- 依据：`docs/workstation/PLAN.md` 第 03 节（分母/权重/平台规则）、第 04/06–12 节、26/28/29/30 节；`docs/workstation/catalog.tsv`（104 条种子清单，只读未改）；`docs/workstation/tasks.json` 34 项任务卡（只读，GAP-01 交接字段除外）；各模块既有证据（MOD-A–MOD-K、DEMO-01/02/03、MIG-01、ADR-01/02、REF-01、PACT-01 等）；`docs/workstation/evidence/GAP-01/GAP-01-build-01/`。

## 1. 背景与约束

1. GAP-01 需把全模块已有交付与 `catalog.tsv` 104 条种子条目逐项对照，按产品参考配置与平台分开登记已满足、部分/有限降级、未实现与未验差距；列出所有 P0 未达标/未验阻断项；为每条未达标 P1/P2 能力按配置+平台生成独立扩展子卡；并区分 macOS arm64 与 Windows（Windows 当前无实机/宿主证据，全部按未验计 0）。
2. 边界：纯 Python 3.9 标准库、只读既有证据生成报告，不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/`、`tools/migrate`、`catalog.tsv`、`tasks.json` 的 34 项任务/依赖/状态/看板结构、旧证据、正式应用/夹具；不新建存储层、不下载/安装依赖、不联网、不启动 GUI/Office/外部桌面软件、不读取真实用户数据/库、不提交/推送。子卡仅写证据，是否列入正式任务表由主人/肥鱼决定。

## 2. 决定

### 2.1 模块与产物

- `tools/gap/envelope.py`：PACT-01 1.0.0 `ok/error_response/canonical_json/sha256_hex`（错误信封 Schema 合法）。
- `tools/gap/assessments.py`：104 条 catalog ID 的逐项评估表（状态/证据路径/差距/限制/未验项/依赖/建议验收补充），文件加载时断言恰好 104 条；每条证据路径在报告构建时验证必须为仓库内真实存在的普通文件。
- `tools/gap/report.py`：
  - `_read_catalog`：严格校验 TSV 表头、104 行、非空字段、ID 唯一、优先级 P0/P1/P2、13 个参考配置各 8 行（3 P0+3 P1+2 P2）且单一模块、总权重 338；计算 catalog SHA-256；错误显式抛 `GapValidationError` 并转 PACT ErrorResponse。
  - `build_gap_report(root,catalog_path,assessments)`：校验评估覆盖精确等于 catalog ID 集合（无缺/无多）、状态词汇合法、证据路径存在（拒绝绝对路径/`..`/仓库外）、tasks/PLAN 存在；构建 `matrix/summary/gaps/cards/externalPlatform`。
  - `write_outputs(report,out_dir)`：确定性写 9 个 03–07 JSON/Markdown 文件；`generate_files` 先构建校验成功后才写输出，失败不创建输出目录。
- `tools/gap/generate_gap_report.py`：CLI（`--out-dir` 必须全新/空）。
- `tools/gap/run_gap_tests.py`：16 断言（B01–B05、G01–G11）；`tests/gap/run_tests.py` 仅标准库薄入口（无第一方导入）+ README。

### 2.2 状态词汇与计分口径（严格“未验不算通过”）

| 状态 | 定义 | 是否计分 |
|---|---|---|
| `passed_within_documented_scope` | 既有已复核的无头/内部范围断言满足该 catalog 行的操作与通过条件，且对应能力为 supported（非 limited_degradation/unsupported/unverified）；不表示真实桌面软件/GUI 实机通过。 | 是（按权重计满） |
| `partial` | 部分步骤/能力已实现并有内部断言，但缺关键步骤、仅 `limited_degradation` 或含未验子条件。 | 否，计 0 |
| `not_implemented` | 操作未实现或模块/适配器显式 `unsupported`，无实质实现。 | 否，计 0 |
| `unverified` | 实现/部分实现可能已有，但必需的实机/外部桌面软件/平台验证尚未运行。 | 否，计 0 |
| `blocked` | 环境/宿主等前置阻塞无法验证（保留词汇；本次 Windows 条目按用户口径统一记 `unverified`）。 | 否，计 0 |

- 权重：P0=5、P1=3、P2=1（PLAN 第 03 节）。每平台 13 配置×26 权重 = 338（P0 39 条=195、P1 39 条=117、P2 26 条=26）。
- **平台**：`macos-arm64` 与 `windows-x64` 独立统计。macOS 仅现有宿主上的无头/内部断言；`windows-x64` 当前没有实机/宿主证据（WIN-01 TODO，不下载/安装 VM），**104 条全部 `unverified` 计 0**；纯标准库跨平台断言不能替代 Windows 实机。
- **有限降级/部分不算通过**：例如 B02（快速求和 limited_degradation + 单元格格式 unsupported）、B03（段落缩进/分页/字体替换 limited_degradation）、C02（Welch CI 无独立基准未验）、D-Fiji D01–D03（仅内部 fiji 配置档，真实 Fiji 未安装/未验）、J02（CitationPort 文档引文锚点为 limited_degradation，MOD-F 无原生引文域/锚点）、E06（仅线性最小二乘子集 limited_degradation）、K06（仅 SVG 子集，PDF/位图/完整科学 SVG unsupported）均标 `partial` 计 0。
- 明确声明：**本报告不是对整体还原百分比的宣称，只是当前已验收/未验差距登记**；目标门槛（加权≥95%、条目≥90%、每平台 P0 100% 全绿）当前均未达到。

### 2.3 当前实测结论（macOS arm64 / Windows x64）

- macOS arm64：104 条中 `passed_within_documented_scope` 33（31 P0 + 2 P1：J04 EndNote/Zotero）、`partial` 20、`not_implemented` 50、`unverified` 1（B06 WPS 真实重开）、`blocked` 0；得分 161/338 = 47.6331%（未加权通过 33/104 = 31.7308%）；按优先级 P0 155/195（31/39，未全绿）、P1 6/117（2/39）、P2 0/26。
  - 通过 33 项：A01–A03、B01、C01/C03、D01–D03-ImageJ、E01–E03、F01–F03、G01–G03、H01–H03、I01–I03、J01/J03/J04（EndNote 与 Zotero 各 3）、K01–K03。
  - 部分 20 项：B02/B03/B04/B05、C02、D01–D04-Fiji、D05-Fiji、D05-ImageJ、E06、F04/F05/F06、J02/J06（EndNote+Zotero）、K06。
  - 未实现 50 项：A04–A08、B07–B08、C04–C08、D04-ImageJ、D06–D08 ImageJ/Fiji、E04/E05/E07/E08、F07/F08、G04–G08、H04–H08、I04–I08、J05/J07/J08（EndNote+Zotero）、K04/K05/K07/K08。
  - 未验 1 项：B06（真实 WPS 重开三格式未验，`.external.reopen` 显式 unsupported_capability）。
  - 按配置得分：Excel 15、WPS 5、Prism 10、ImageJ 15、Fiji 0、Origin 15、Word 15、PowerPoint 15、FlowJo 15、SPSS 15、EndNote 13、Zotero 13、Illustrator 15（各配置总权重 26）。
- Windows x64：104 条全部 `unverified`、得分 0/338（0%），P0 0/39；WIN-01（Windows 宿主与实机）TODO，不下载/安装 Windows VM。
- P0 阻断（未达 `passed_within_documented_scope`）共 47 条：macOS 8 条（B02、B03、C02、D01-Fiji、D02-Fiji、D03-Fiji、J02-EndNote、J02-Zotero）+ Windows 39 条（全部 P0）。
- 全量差距（非通过平台条目）：175 条（macOS 71 + Windows 104）；P1 未达标 76（macOS 37 / Windows 39），P2 未达标 52（26 / 26）；P1/P2 独立扩展子卡 128 张（macOS 63 + Windows 65；P1 76、P2 52）。

### 2.4 逐项矩阵、汇总、P0 阻断与扩展子卡

- `03-gap-matrix.json`（schema `gap.matrix.v1`）：104 行（catalog 顺序），每行含 `catalogId/module/profile/priority/deliveryTask/capability/operation/passCondition/weight/platforms`；`platforms` 两项 `macos-arm64`/`windows-x64`，各含 `status/countedAsPassed/weight/score/evidence/gap/limitations/unverifiedItems/dependencies`；每平台 208 条平台记录，所有 evidence 路径在构建时验证存在。
- `04-summary-by-profile-platform.json/.md`（schema `gap.summary.v1`）：平台总览、13 配置×平台（`byProfilePlatform` 26 条）、各平台按模块（11 模块，D/J 各 16 条）、按优先级（P0/P1/P2）的通过数/partial/未实现/未验数、总权重、得分/占比；含免责声明与阈值。
- `05-gaps-and-p0-blockers.json/.md`（schema `gap.gaps.v1`）：全量 175 条差距（平台/状态/权重/原因/证据），P0 阻断清单按平台（macOS 8 明确 ID + Windows 39 全部 P0），P1/P2 未达标计数。
- `06-p1p2-extension-cards.json/.md`（schema `gap.p1p2-extension-cards.v1`）：128 张独立子卡，稳定 ID `GAP-EXT-<profileSlug>-<catalogId>-<platform>`；每卡含目标产品/平台/优先级/对应 catalog ID 与通过条件、当前状态/证据/差距原因/限制、依赖（Windows 含 WIN-01）、建议验收标准（含逐项补强与平台复跑要求）、未验项；与 03 中所有未达标 P1/P2 条目双向一一对应、无遗漏/无多出/通过项无卡。只写证据，不改 34 项任务表。
- `07-external-unverified-and-platforms.json/.md`（schema `gap.external-platform.v1`）：14 项外部桌面软件/环境未验登记（覆盖全部 13 配置及 MIG-01 真实旧版 LabArchive，全部 `verified=false/unverified`、证据存在、需批准隔离环境）；Windows 平台差距（allRowsUnverified/score 0/WIN-01 TODO/338 权重/阻塞项）；5 项全局未验（Windows 平台、GUI/IME/录屏、真实桌面重开、原生格式保真、性能并发恢复 PLAN 26–30）。

### 2.5 质量自检与错误处理

- catalog 校验：表头精确匹配、104 行、ID 唯一、优先级计数 39/39/26、13 配置各 8 条且 3-3-2、模块 A–K、总权重 338；错误返回 PACT `ErrorResponse`（`catalog_missing`、`catalog_header_mismatch`、`catalog_row_count_mismatch`、`catalog_duplicate_id`、`catalog_invalid_priority`、`catalog_unknown_profile`、`catalog_row_invalid`、`catalog_weight_mismatch` 等）。
- 评估校验：ID 集合与 catalog 完全一致（`assessment_coverage_mismatch`）、状态词汇合法（`assessment_invalid_status`）、证据路径非空且必须为仓库内存在的普通文件（`evidence_path_missing`/`invalid_evidence_path`）、差距原因非空；任一条不满足显式报错、不写部分输出。
- 独立测试核对：104 行/208 平台记录逐字段匹配 catalog、所有引用路径存在、权重/得分/状态分布独立重算、配置/模块/优先级汇总独立重算、P0 阻断精确 ID 集、128 张子卡双向一一对应、Windows 全未验 0、14 项外部未验覆盖全部配置、9 文件输出 A/B 确定性且无绝对路径、工具运行前后 tasks.json/catalog.tsv/prestate 散列不变。

## 3. 影响对象、兼容、限制与回退

- 新增：`tools/gap/`（`envelope.py`、`assessments.py`、`report.py`、`generate_gap_report.py`、`run_gap_tests.py`、`__init__.py`、`README.md`）；`tests/gap/run_tests.py` 薄入口 + README；证据 18 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-gap-tests.json`、`02-gap-tests.txt`、`03-gap-matrix.json`、`04-summary-by-profile-platform.json/.md`、`05-gaps-and-p0-blockers.json/.md`、`06-p1p2-extension-cards.json/.md`、`07-external-unverified-and-platforms.json/.md`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-14-gap-registry.md`、`README.md`、`WORKLOG.md`。
- 修改交接资料：`docs/workstation/tasks.json` 仅更新 GAP-01 自身状态/owner/evidence/resume/reviewer（其余 33 项任务定义/依赖/状态不变，总 34 项、current=GAP-01）；`HANDOFF.md` 顶部 GAP-01 条目；`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/`、`tools/migrate`、`tests/migrate`、`catalog.tsv`、旧证据、正式应用/夹具；prestate 1412 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 限制：评估表为对既有已复核证据与 catalog 通过条件的静态映射（无法自动证明语义；运行时只验证证据文件存在与结构/计数/权重/卡对应）；不运行任何模块测试替代真实软件验收；不覆盖 PLAN 26–30 性能/并发/恢复门槛；子卡只写证据，不会创建/修改正式任务，需要主人/肥鱼决定是否立卡；`passed_within_documented_scope` 仅限内部无头范围，真实桌面应用、GUI、输入法、录屏、原生格式与 Windows 实机均 `unverified` 计 0。
- 回退：删除新增 `tools/gap/`、`tests/gap/`、`docs/workstation/evidence/GAP-01/`；恢复 `tasks.json` GAP-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从未达标的高频功能生成独立子卡」），删除 `HANDOFF.md` 顶部 GAP-01 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收。
