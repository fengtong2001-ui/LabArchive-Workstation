# MOD-H-build-01 证据入口（FlowJo 风格事件数据工作区）

工单：MOD-H「FlowJo 数据工作区」（M4，role 事件数据，depends DEMO-02；scope「editors/events、格式适配器」；accept「H01–H03 及 Q03 通过，逐个比对成员身份」；resume「先用固定事件表验证父子选择」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 MOD-H-build-01）。

路线：新增纯 Python 3.9 标准库无头 `editors/events/`（`EventSession`：样本/事件稳定 ID、矩形/多边形闭边界门、父子门层级与 Q03 统计、刷新/撤销重做/快照；不导入其他层、不读写文件/GUI/网络）+ 独立 `adapters/flow_formats/`（只读 FCS 2.0/3.0 子集 + 内部合成 `flowjo.workspace.v1` 清单解析与只读字节绑定；不是真实 FlowJo WSP）+ `tests/events/run_tests.py` 薄入口与 README + `tools/events/run_events_tests.py`（22 断言）；ADR-09 与证据 14 文件。设计与有限降级/未验见 [ADR-09-flow-events-workspace.md](ADR-09-flow-events-workspace.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/work-events" --out-dir "$TMP/out-events"
# 预期 exit 0；SUMMARY MOD-H pass=22 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"
# 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖：`events` 与 `flow_formats` 纯标准库、无文件/GUI/网络；测试合成 FCS/工作区字节仅在全新 `--workdir` 内；`image`/`demo02` 回归复用仓库既有隔离 `构建/imagej/` headless 资产并关闭 helper，不下载/安装/启动 FlowJo 或任何 GUI。

## 交付位置

- `editors/events/`：`envelope.py`、`gates.py`（数值有限/矩形 min<max/多边形非法/退化/自交校验 + 闭边界包含判定）、`profiles.py`（`flowjo-style` 配置、10 项能力差异、外部未验）、`session.py`（`EventSession`：工作区导入与身份/缺失报告/稳定事件 ID、散点/通道值、矩形/多边形门、父子门层级、stale/refresh 统计、Q03 语义、undo/redo、快照重开）、`__init__.py`、`README.md`。
- `adapters/flow_formats/`：`envelope.py`、`fcs.py`（`parse_fcs` 只读 FCS 2.0/3.0 子集：HEADER+TEXT+DATA，`$MODE=L`，FLOAT32/无符号 INTEGER 16/32，升/降字节序，保留 keywords，显式拒绝 ANALYSIS/补偿/多数据集/非支持类型/坏格式）、`workspace.py`（`parse_workspace_manifest`/`resolve_workspace_samples`：内部合成 `flowjo.workspace.v1`、同名样本按 `sampleId+locator+sha256` 区分、缺失样本/引用单列、SHA-256 校验、只读字节解析）、`__init__.py`、`README.md`。
- `tests/events/run_tests.py`（仅标准库薄入口，无第一方导入）+ `tests/events/README.md`；`tools/events/run_events_tests.py`（22 断言：B01–B07、F01–F03、H01_01–02、H02_01–03、Q03_01、H03_01–04、C01–C02）。
- 证据目录本文件所在 `docs/workstation/evidence/MOD-H/MOD-H-build-01/`（14 文件，见下表）；交接 `tasks.json`（MOD-H REVIEW/owner/evidence 14 项/reviewer 空，current=MOD-H）、`HANDOFF.md` 顶部 MOD-H 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **H01 样本导入** | 在全新 workdir 合成两个不同目录/内容/散列但同名 `sample.fcs` 的 FCS 文件与内部 `flowjo.workspace.v1` 清单；清单含缺失样本 `sample-0003`（locator 无 blob）及引用 `ref-0001`（指向缺失样本）/`ref-0002`（指向不存在 sample-ghost）。`resolve_workspace_samples` 按 `sampleId+locator+sha256` 解析 2 个同名样本（不靠 basename，事件/散列/目录互异），缺失列表 3 项（`sample_not_found`/`referenced_sample_missing`/`missing_reference`），原件字节与 SHA-256 前后不变；`EventSession.import_workspace` 导入后事件 ID 稳定 `event-000001..000008`（样本 1 5 个、样本 2 3 个），逐事件数值/散点可复验，缺失报告保留，重复导入显式 `workspace_already_imported`；快照重开后工作区/样本/事件/缺失列表/散点与重开前一致。 | `03-h01-sample-import.json`、H01_01–02、F01–F03 |
| **H02 图窗与筛选** | 固定合成散点 x=[0,1,2,3,4], y=[0,1,1,2,0]（事件 `event-000001..000005`）通道值/散点/事件 ID 可复验；矩形门 `x∈[1,3], y∈[1,2]` 闭边界命中 `event-000002,3,4`（含边界 (1,1),(2,1),(3,2)，3 个成员逐个 ID 比对）；多边形门 `[[1,0],[4,0],[1,3]]` 闭边界命中 `event-000002,3,5`（边上 (1,1)、顶点 (4,0)、内部 (2,1) 均含；外部 (0,0),(3,2) 不含）；`point_in_gate` 逐点核对边界；11 类非法门/越界/空门（边界相等、NaN、短顶点、退化、自交、未知通道、同通道、越界矩形、空矩形、空多边形、未知样本）全部显式 PACT ErrorResponse（Schema 合法）、状态快照逐字段不变且不烧门 ID（随后首个合法门 `gate-0001`）。 | `04-h02-gates.json`、H02_01–03、ADR-09 §2.2 |
| **H03 父子关系 + Q03** | Q03 固定表 `(x,y)=(0,0),(1,1),(2,1),(3,2),(4,0)`（x=0..4）：父矩形 x∈[1,4], y∈[-1,3] → 父集 4 个 `event-000002..000005`；子矩形 x∈[3,4], y∈[-1,3] 且父为父门 → 子集 2 个 `event-000004,event-000005`；子集 ⊆ 父集逐事件 ID 验证；`parentCount=4`、`totalCount=5`、`percentOfParent=0.5`（50%）、`percentOfTotal=0.4`（40%）；根门占全集 0.8；其它根门 2 成员。更新父门 `x_min=2` 后查询返回 `invalid_command/statistics_stale`，`refresh_statistics()` 后父 3（`event-000003..5`）、子 2（`event-000004..5`）、占父 2/3、占全集 0.4，子集仍成立且其它分支成员/统计逐字段不变；撤销恢复父 4/子 2/0.5，重做后 stale 再刷新结果确定；父门改 x∈[4,5] 后父 1/子 1（占父 1.0、占全集 0.2）。环路/缺父/越界/空门/非法属性/未知门 6 类错误 PACT Schema 合法且状态不变。快照重开（去 sessionId 一致）保留层级/成员/统计/缺失报告/散点，重开后新门 `gate-0004` 命中 `event-000003,event-000004` 且可撤销/重做。 | `05-h03-q03-hierarchy.json`、Q03_01、H03_01–04、ADR-09 §2.2 |
| **FCS 只读子集与错误边界** | `parse_fcs` 解析合成 FLOAT32 小端/大端、INTEGER 32 大端、INTEGER 16 小端：保留 channels/parameters/labels/ranges/keywords、原始 SHA-256/字节长度、`readOnly=true`、`compensation.supported=false`、`analysisSegment.supported=false`，输入字节逐字节不变；FCS3.1、`$MODE=C`、`$DATATYPE=D`、`$SPILLOVER`、`$NEXTDATA`、ANALYSIS 段、截断头、数据长度不符、重复通道名共 9 类错误全部显式 PACT ErrorResponse（Schema 合法，`unsupported_format`/`unsupported_capability`/`validation_failed`）；`flowjo.workspace.v1` 坏 JSON/错 schema/重复 ID/重复 locator/坏指纹/坏引用、解析指纹不匹配（`fingerprint_mismatch/sample_fingerprint_mismatch`）、坏 FCS blob（附 sampleId/locator）、非法 blobs（`invalid_blobs`）全部 ErrorResponse Schema 合法。 | `05-h03-q03-hierarchy.json` 的 formats、`06-capabilities.json`、F01–F03 |
| **能力差异/外部未验/边界/ADR-09** | 10 项能力：supported=3（H01/H02/H03）、limited_degradation=1（FCS 只读子集+合成清单）、unsupported=5（H04 坐标变换、H05 模板批处理、H06 补偿矩阵、H07 工作区交换、H08 布局扩展）、unverified_external=1（真实 FlowJo 桌面/原生 WSP）；边界规则 `inclusive`，深拷贝隔离；`unverified_external_report()` verified=false，策略不启动/不下载/不安装 FlowJo、不读写用户工作区/样本/配置、原生 `.wsp`/完整 FCS 未支持。冻结 contracts 56 文件 0 差异；prestate 1282 受保护旧文件 0 变化、参考夹具 7 文件 0 变化；`editors/events` 仅标准库+同目录（无其他层/文件/GUI/网络/数据库 token）；`adapters/flow_formats` 仅标准库+同目录；薄入口仅标准库；无 numpy/pandas/scipy；ARCH 0 违规；所有回归与 `check.py` 三模式 0。 | `06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、B01–B07、C01–C02、ADR-09 |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（MOD-H TODO、current=MOD-H、DONE 24/34）、冻结 contracts 56 核对 0 差异、1282 个受保护既有文件散列、参考夹具 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `editors/events`、`adapters/flow_formats`、`tests/events`、`tools/events` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/FlowJo 启动说明 |
| `02-events-tests.json` / `02-events-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**22 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-h01-sample-import.json` | 同名样本身份区分、缺失样本/引用列表、原件散列未变、事件 ID、快照重开 |
| `04-h02-gates.json` | 合成散点/通道值、矩形/多边形闭边界门与精确成员 ID、11 类门错误与无 burned ID |
| `05-h03-q03-hierarchy.json` | Q03 固定表 4/2/50%/40% 与事件 ID、父子层级、父门更新/刷新/撤销重做、快照重开；FCS 只读子集解析与错误明细 |
| `06-capabilities.json` | `flowjo-style` 配置、10 项能力差异与计数、有限降级说明 |
| `07-external-unverified.json` | 真实 FlowJo 桌面/原生 WSP/完整 FCS/GUI 未验报告 |
| `08-boundary-static.json` | B01–B07 边界静态结果 + prestate/保护文件/参考夹具/契约/ARCH 计数/回归摘要 |
| `09-final-check.txt` | 最终校验：tests/events A/B 22/0、M1 6/6 215、既有回归 document/grid/slides/image/wps/references/plots/demo01/demo02、ARCH 0 违规、check.py 三模式 0、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-09-flow-events-workspace.md` | ADR-09「FlowJo 风格事件数据工作区与只读 FCS/工作区适配器」（决定/FCS 子集边界/有限降级/未验/回退） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/events` **22/0 exit 0**（A/B 新目录去 `ranAt` 一致、03–07 场景 JSON 一致）；Q03 逐事件 ID：父集 4 `event-000002..5`、子集 2 `event-000004..5`、占父 0.5（50%）、占全集 0.4（40%）；H01 同名样本身份/缺失报告/只读原件通过；H02 闭边界矩形+多边形精确成员与错误路径通过；H03 stale/refresh/undo/redo/snapshot 通过；FCS 只读子集与 ErrorResponse Schema 通过。
- **未验**：真实 FlowJo/FlowJo 桌面软件、原生 `.wsp` 与完整 FCS 2.0/3.0/3.1（非列表模式、补偿、ANALYSIS、多数据集、其它数据类型）、H04 坐标变换、H05 模板批处理、H06 补偿矩阵、H07 工作区移动/交换、H08 布局扩展、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动 FlowJo 或任何 GUI，未读取/修改用户真实工作区/样本/配置；无 numpy/pandas/scipy/第三方依赖。
- 交接：`tasks.json` MOD-H = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-H-build-01，evidence 14 项，reviewer 空），不置 DONE；current 保持 MOD-H，既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-09、README/WORKLOG，确认无残留进程/外部依赖/GUI/FlowJo 且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `editors/events/`、`adapters/flow_formats/`、`tests/events/`、`tools/events/`、`docs/workstation/evidence/MOD-H/`；恢复 MOD-H TODO/owner/evidence/reviewer/blocker 与原 resume「先用固定事件表验证父子选择」，删除 HANDOFF 顶部 MOD-H 条目并 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
