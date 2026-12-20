# tools/gap/ — GAP-01 全模块剩余差距登记（纯标准库，只读证据）

纯 Python 3.9 标准库的本地只读报告生成/校验工具：读取 `docs/workstation/catalog.tsv`（104 条种子条目，只读不改）与既有模块证据/任务卡/能力差异，生成按产品配置与平台拆分的逐项差距矩阵、汇总、P0 阻断清单、P1/P2 独立扩展子卡与外部未验/平台差距登记。不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/`、`tools/migrate`、`catalog.tsv`、`tasks.json` 的 34 项任务定义/依赖/状态（GAP-01 自身交接字段由主流程在完成后更新，工具本身不写 tasks.json）、旧证据、正式应用或夹具；不下载/安装依赖、不联网、不启动任何 GUI/Office/外部桌面程序、不读取真实用户数据/库、不提交/推送。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 `ok/error_response/canonical_json/sha256_hex`。 |
| `assessments.py` | 104 条 catalog ID 的逐项评估表：状态、真实存在的证据路径、差距说明、限制、未验项、依赖与建议验收补充。缺失/多余 ID 或引用不存在路径由 `report.py` 显式报错，不静默编造。 |
| `report.py` | `build_gap_report(root,catalog_path)` / `write_outputs(report,out_dir)` / `generate_files(...)`：严格校验 catalog 表头/104 行/13 配置×8 条/优先级 3-3-2/总权重 338；验证每条引用证据文件存在；生成 03–07 JSON/Markdown；平台/权重/状态独立可复算。 |
| `generate_gap_report.py` | CLI：`python3 tools/gap/generate_gap_report.py --out-dir <fresh dir>`；输出目录必须全新/空。 |

## 口径

- **平台**：`macos-arm64` 与 `windows-x64` 分开统计。`macos-arm64` 仅计既有已复核无头/内部范围断言；`windows-x64` 当前没有实机/宿主证据（`WIN-01` 为 TODO，且不下载/安装 VM），**全部 104 条按 `unverified` 计 0**，纯标准库跨平台断言不构成 Windows 通过。
- **状态**（`STATUSES`）：`passed_within_documented_scope` / `partial` / `not_implemented` / `unverified` / `blocked`。只有 `passed_within_documented_scope` 计分；`partial`（含 `limited_degradation`）、`not_implemented`、`unverified`、`blocked` 均计 0。`passed_within_documented_scope` 只表示既有已复核内部/无头断言满足 catalog 操作与通过条件；真实桌面软件/GUI/输入法/录屏/原生格式/Windows 实机未验单列在 07 登记，不冒充通过。
- **权重**：`P0=5`、`P1=3`、`P2=1`；13 配置 × 每配置 3 P0+3 P1+2 P2 = 每平台 338 权重（39 P0=195、39 P1=117、26 P2=26）。当前 macOS arm64：通过 33 条（31 P0 + 2 P1），得分 161/338（47.6331%），条目通过 33/104（31.7308%）；Windows x64：0/338（0%）。**不是对整体还原百分比的宣称**，只是当前已验收/未验差距登记。
- **P0 阻断**：所有未达到 `passed_within_documented_scope` 的 P0 条目（macOS 8 条 + Windows 39 条 = 47 条），阻断发布范围。
- **P1/P2 子卡**：每条未达标 P1/P2 能力按配置+平台生成独立子卡（`GAP-EXT-<profileSlug>-<catalogId>-<platform>`），共 128 张（macOS 63 + Windows 65），只写入证据，是否加入正式任务表由主人/肥鱼决定。
- **错误处理**：缺失/不可读 catalog、表头/行数/重复 ID/优先级/配置不匹配、评估覆盖不一致或引用证据文件不存在，均返回 PACT 1.0.0 `ErrorResponse`（Schema 合法）并显式给出 `reason`/`details`。

## 验收/限制

- 仅只读既有证据，不重跑模块实现也不替代真实桌面软件/GUI/Windows 实机验收；`docs/workstation/catalog.tsv` 既有条目/优先级/ID/通过条件未改，`tasks.json` 34 项任务/依赖/状态在工具运行时不被修改。
- macOS arm64：通过 33（31 P0 + 2 P1：J04 EndNote/Zotero）、`partial` 20（B02/B03/B04/B05、C02、D01–D04-Fiji、D05-Fiji、D05-ImageJ、E06、F04/F05/F06、J02/J06 EndNote+Zotero、K06）、`not_implemented` 50、`unverified` 1（B06 WPS 重开）、得分 161/338（47.6331%），P0 通过 31/39（8 条 P0 阻断：B02/B03/C02/D01-Fiji/D02-Fiji/D03-Fiji/J02-EndNote/J02-Zotero）。Windows x64：全部 104 条 `unverified`、0/338。全量差距 175 条；P0 阻断 47 条；P1 未达标 76、P2 未达标 52；独立扩展子卡 128 张（macOS 63 + Windows 65）。
