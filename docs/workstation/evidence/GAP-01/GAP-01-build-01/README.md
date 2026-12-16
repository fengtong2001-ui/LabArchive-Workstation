# GAP-01-build-01 证据入口（登记全模块剩余差距 / M5）

工单：GAP-01「登记全模块剩余差距」（M5，role 质量，depends DEMO-03；scope「参考目录和逐项结果矩阵」；accept「按产品及平台拆分 P1/P2 扩展任务并报告全部差距，未验不算通过」；resume「从未达标的高频功能生成独立子卡」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 GAP-01-build-01）。

> **声明**：本报告不是对整体还原百分比的宣称，只是当前已验收/未验差距登记。权重 P0=5、P1=3、P2=1；仅 `passed_within_documented_scope` 计分；`partial`（含有限降级）/`not_implemented`/`unverified`/`blocked` 均计 0；Windows 当前没有实机验证，全部 Windows 项按 `unverified` 计 0。

路线：新增纯标准库只读报告生成/校验工具 `tools/gap/`（`envelope.py`、`assessments.py`、`report.py`、`generate_gap_report.py`、`run_gap_tests.py`、`__init__.py`、`README.md`），读取 `docs/workstation/catalog.tsv` 104 条种子条目与既有模块证据/任务卡，生成按 13 配置×2 平台逐项矩阵、汇总、P0 阻断清单、P1/P2 独立扩展子卡（128 张）与外部未验/平台差距登记；新增 `tests/gap/run_tests.py` 仅标准库薄入口 + README；证据 18 项。未修改既有模块/契约/旧证据/正式应用/夹具/`catalog.tsv`/34 项任务表结构（仅 GAP-01 自身交接字段完成后更新为 REVIEW）。设计与口径见 [ADR-14-gap-registry.md](ADR-14-gap-registry.md)，施工/自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/work-gap" --out-dir "$TMP/out-gap"
# 预期 exit 0；SUMMARY GAP-01 pass=16 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"   # 6/6、215 断言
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
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）须存在（仅 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。GAP-01 工具只读仓库证据、不联网/下载/安装依赖/启动外部桌面软件/GUI、不读取真实用户数据/库；合成畸形 catalog 只在全新 `--workdir` 生成；03–07 JSON/Markdown 输出只在全新 `--out-dir` 生成。

## 交付位置

- `tools/gap/`：`envelope.py`（PACT 1.0.0 信封）、`assessments.py`（104 条逐项评估表，所有引用证据路径须存在）、`report.py`（catalog 校验/证据路径校验/矩阵/汇总/差距/子卡/外部平台/确定性输出）、`generate_gap_report.py`（CLI，`--out-dir` 须全新/空）、`run_gap_tests.py`（16 断言）、`__init__.py`、`README.md`。
- `tests/gap/run_tests.py`（仅标准库薄入口，无第一方导入）+ `tests/gap/README.md`。
- 证据目录本文件所在 `docs/workstation/evidence/GAP-01/GAP-01-build-01/`（18 文件，见下表）；交接 `tasks.json`（GAP-01 REVIEW/owner/evidence 18 项/reviewer 空/current=GAP-01，其余 34 项任务定义/依赖/状态未改）、`HANDOFF.md` 顶部 GAP-01 条目、`STATUS.md`（`check.py --sync`）。

## 核心结果（实测）

- **逐项矩阵**：104 条 catalog 全覆盖无缺/无重，每条按 `macos-arm64` 与 `windows-x64` 两平台给出状态/计分/证据/差距/限制/未验项/依赖（208 条平台记录）；所有引用证据路径真实存在。
- **macOS arm64**：通过权重 161/338 = **47.6331%**（未加权 33/104 = 31.7308%）；状态分布 `passed_within_documented_scope` 33、`partial` 20、`not_implemented` 50、`unverified` 1（B06 真实 WPS 重开）、`blocked` 0；P0 通过 31/39（155/195，未全绿）、P1 通过 2/39（6/117：J04 EndNote/Zotero）、P2 0/26。按配置得分（总权重各 26）：Excel 15、WPS 5、Prism 10、ImageJ 15、Fiji 0、Origin 15、Word 15、PowerPoint 15、FlowJo 15、SPSS 15、EndNote 13、Zotero 13、Illustrator 15。
- **Windows x64**：104 条全部 `unverified`、得分 **0/338（0%）**、P0 0/39；WIN-01（Windows 宿主与实机）TODO，当前仅 macOS arm64 且不下载/安装 VM，纯标准库跨平台断言不替代实机证据。
- **P0 阻断清单**：共 47 条：macOS 8 条（B02、B03、C02、D01-Fiji、D02-Fiji、D03-Fiji、J02-EndNote、J02-Zotero）+ Windows 39 条（全部 P0）。即使模块任务卡已 DONE，有限降级/未验子条件与 Windows 实机缺失仍列为阻断差距。
- **全量差距**：175 条非通过平台条目（macOS 71 + Windows 104）；P1 未达标 76（macOS 37 / Windows 39）、P2 未达标 52（26 / 26）。
- **P1/P2 独立扩展子卡**：128 张（macOS 63 + Windows 65；P1 76、P2 52），稳定 ID `GAP-EXT-<profileSlug>-<catalogId>-<platform>`，与所有未达标 P1/P2 条目双向一一对应、无遗漏/无多出、通过项无卡；每卡含目标产品/平台/优先级/catalog ID 与通过条件/当前状态证据/差距原因/限制/依赖（Windows 含 WIN-01）/建议验收标准/未验项。仅写证据，不修改 `tasks.json` 34 项任务定义/依赖/状态/看板。
- **外部未验/平台登记**：14 项外部桌面软件/环境未验（覆盖 13 配置与 MIG-01 真实旧版 LabArchive，全部 `verified=false/unverified`、未启动任何外部桌面程序/GUI、不读写真实用户库/工程/配置）+ 5 项全局未验（Windows 平台、GUI/IME/录屏、真实桌面重开、原生格式保真、性能/并发/恢复 PLAN 26–30）。

## 验收映射

| 要求 | 实测/产物 | 证据 |
|---|---|---|
| 104 条逐项矩阵、每行字段完整、按平台分别结论与计分 | 104 行/208 平台记录，字段逐项等于 `catalog.tsv`，状态词汇受控，证据路径全部存在，得分/权重一致 | `03-gap-matrix.json`、G01–G04、B04、ADR-14 §2.2–2.4 |
| 13 配置×平台、模块、优先级汇总与权重公式 | 26 条配置×平台记录；模块 11 组（D/J 各 16 条/权重 52）、优先级 P0/P1/P2；独立重算权重 338、得分 161 vs 0、47.6331%/0%；免责声明与阈值 | `04-summary-by-profile-platform.json`、`04-summary-by-profile-platform.md`、G04–G05 |
| 全量差距与 P0 阻断清单 | 175 条非通过差距；P0 47 条（macOS 8 + Windows 39）明确列出；P1/P2 差距 76/52 | `05-gaps-and-p0-blockers.json`、`05-gaps-and-p0-blockers.md`、G06 |
| P1/P2 独立扩展子卡按配置+平台拆分 | 128 张（macOS 63/Windows 65；P1 76/P2 52），稳定 ID、逐项字段完整、与未达标项一一对应，不改任务表 | `06-p1p2-extension-cards.json`、`06-p1p2-extension-cards.md`、G07 |
| 外部未验/平台差距登记 | 14 项外部软件/环境全部 `unverified/verified=false`；Windows 全部未验 0 与 WIN-01 阻塞；5 项全局未验 | `07-external-unverified-and-platforms.json`、`07-external-unverified-and-platforms.md`、G08 |
| 错误显式/不静默编造、只读不改进度 | 缺/坏 catalog、评估缺键/证据缺失/越界路径、畸形优先级/配置/列均 PACT 1.0.0 `ErrorResponse` Schema 合法且不建部分输出；工具运行前后 `tasks.json`/`catalog.tsv`/prestate 散列不变、34 任务/current=GAP-01/DONE 29 保持 | `02-gap-tests.json/.txt`、`08-boundary-static.json`、B04、B05、G10–G11 |
| 边界/回归 | `tools/gap` 仅标准库+相对导入，薄入口仅标准库，无 GUI/网络/第三方/用户路径 token；冻结 contracts 56 文件 0 差异；prestate 1412 受保护旧文件/参考夹具 7/catalog 0 变化；ARCH 0 违规；check.py 三模式 0；全回归含 migrate 全 exit 0；无残留进程/GUI；无提交/推送 | `09-final-check.txt`、`01-env-and-files.txt`、B01–B03、G09、`08-boundary-static.json` |

## 关键口径/限制与交接

- 状态 `passed_within_documented_scope` 仅指既有已复核无头/内部范围断言满足该行操作与通过条件且能力为 supported；**不表示真实桌面软件/GUI/输入法/录屏/原生格式/Windows 实机通过**，这些均在 07 与各模块 gap/limitations/unverifiedItems 单列。有限降级/部分（`partial`）、未实现（`not_implemented`）、未验（`unverified`）均计 0；Windows 全部未验 0。
- 本卡未重跑/替代模块验收或真实桌面软件验收；`assessments.py` 为对既有已复核证据与 catalog 通过条件的静态映射，运行时验证证据路径存在与结构/计数/权重/子卡对应一致性；未验项不冒充通过。
- 交接：`tasks.json` GAP-01 = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 GAP-01-build-01，2026-12-17），evidence 18 项，reviewer/blocker 空，current=GAP-01；34 项任务其余定义/依赖/状态未改；DONE 29/34，GAP-01 REVIEW，4 项 TODO）。独立复核请在新临时 workdir/out-dir 串行运行上方命令，抽查 03–07、ADR-14、README/WORKLOG，确认 104 行×2 平台、权重/得分、P0 阻断、128 张子卡、外部未验登记与 prestate/回归/无残留进程；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `tools/gap/`、`tests/gap/`、`docs/workstation/evidence/GAP-01/`；恢复 `tasks.json` GAP-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「从未达标的高频功能生成独立子卡」），删除 HANDOFF 顶部 GAP-01 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收。
