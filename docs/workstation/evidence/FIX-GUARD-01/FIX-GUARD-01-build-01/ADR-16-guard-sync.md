# ADR-16 旧跨任务 prestate 守卫透明同步（FIX-GUARD-01）

- 决策编号：ADR-16
- 日期：2026-12-17
- 关联任务：FIX-GUARD-01「旧测试守卫同步（Prism、IO、GAP）」（phase EXT，role 质量，depends EXT-A04/GAP-01；scope「tools/prism、tools/fileio、tools/gap 及既有 17 个跨任务 prestate 守卫 runner（仅守卫豁免段与 GAP-01 G11 只读断言；不改业务代码与行为断言）」；accept「全量测试套件回归：tests/prism 50/0、tests/fileio 31/0、tests/gap 16/0 及既有 15 套件/m1/arch/check 全绿；仅过期跨任务守卫与 G11 冻结计数断言按先例透明同步，原散列记录、其余受保护文件 0 变化、行为断言与计数不变」；resume「按 FIX-DOCVER-01/EXT-A04 先例最小透明同步 tools/prism、tools/fileio、tools/gap 与下游 14 个守卫 runner（记录 17 文件原散列/豁免范围）、调整 GAP-01 G11 只读断言，恢复全量套件全绿并补证据」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；不修改业务模块/行为断言/旧证据。
- 依据：FIX-DOCVER-01 授权范围先例（DEMO-01 B03 的 `fix_docver_scope`）；EXT-A04 授权范围先例（13 个回归 runner B03 的 `authorizedExtA04Scope` 与 `authorizedRegressionGuardOriginalHashes`）；`tasks.json` FIX-GUARD-01 卡；各 runner 所用历史 prestate 文件；`docs/workstation/evidence/FIX-GUARD-01/FIX-GUARD-01-build-01/00-pre-state.json`。

## 1. 背景与问题

EXT-A04 复核通过后，对全部测试套件补扫发现行为断言全部通过，但 3 个历史套件的跨任务 prestate 守卫过期：

| 套件 | 修复前结果 | 过期守卫实际差异 | 根因 |
|---|---|---|---|
| `tests/prism`（MOD-C prestate，577 文件） | 49/1（仅 B03 失败） | 3 项：`editors/grid/{README.md,editor.py,workbook.py}` | EXT-A04 获准修改 editors/grid 三文件，MOD-C prestate 将其列为受保护旧文件。 |
| `tests/fileio`（IO-01 prestate，700 文件） | 30/1（仅 B03 失败） | 6 项：FIX-DOCVER-01 授权 `editors/document/session.py`、`tools/document/run_document_tests.py`、`tests/document/README.md` + EXT-A04 授权 grid 3 文件；修改 prism runner 后增加 `tools/prism/run_prism_tests.py` | IO-01 prestate 早于 FIX-DOCVER-01/EXT-A04；未按先例登记两个后继授权范围；同时其 prestate 包含 `tools/prism` runner。 |
| `tests/gap`（GAP-01 prestate，1412 文件） | 14/2（B02 + G11 失败） | B02：16 项＝grid 3 + EXT-A04 更新过的 13 个回归 runner；G11：当前 tasks 已由 34 项/current=GAP-01/DONE 29 增长为 36 项/current=FIX-GUARD-01/DONE 31 | GAP-01 prestate 早于 EXT-A04 对 runner 的后续更新；G11 写死了任务表冻结计数，后续合法扩展任务（EXT-A04/FIX-GUARD-01）使旧断言必然过期。 |

修改 `tools/prism`/`tools/fileio`/`tools/gap` runner 本身又会被下游历史 prestate 保护检查看到（17 个 runner 的 prestate 相互包含或包含早先 runner），因此必须按 prestate 实际交集对全 17 个跨任务守卫 runner 做最小、透明同步；`tools/grid/run_grid_tests.py` 当前 56/0 已绿且不依赖旧守卫，保持不变。

## 2. 决定（仅守卫豁免段与 GAP G11 只读断言）

### 2.1 FIX-GUARD-01 prestate

- `00-pre-state.json` 在修改任一 runner 前捕获：`protectedTreeFileCount=1441`，`protectedTreeHashes` 排除任务文档（`tasks.json`/`HANDOFF.md`/`STATUS.md`）、新证据目录 `docs/workstation/evidence/FIX-GUARD-01` 以及 **17 个授权改动 runner**；17 个 runner 的原散列记录在 `authorizedGuardSyncOriginalHashes`（路径→SHA-256）。
- 同时记录 `referenceHashes` 7 项、`contractsFrozenCheck` 56 项 0 差异、`catalogInfo`（`catalog.tsv` SHA-256 `0ece6bac…`、104 行）、`tasksState`（改动前 FIX-GUARD-01 TODO、current=FIX-GUARD-01、36 任务、DONE 31）、`beforeSuiteResults`（修复前实际基线：prism 49/1、fileio 30/1、gap 14/2，其余全部 0 失败）。

### 2.2 17 个授权改动 runner 与每文件豁免集合

17 个授权改动文件（新散列均与原散列不同，逐文件原/新散列及实际变更见证据 `06-guard-sync-original-and-new-hashes.json`）：`tools/prism/run_prism_tests.py`、`tools/fileio/run_fileio_tests.py`、`tools/gap/run_gap_tests.py`、`tools/document/run_document_tests.py`、`tools/slides/run_slides_tests.py`、`tools/image/run_image_tests.py`、`tools/wps/run_wps_tests.py`、`tools/references/run_references_tests.py`、`tools/plots/run_plots_tests.py`、`tools/events/run_events_tests.py`、`tools/statistics/run_statistics_tests.py`、`tools/vector/run_vector_tests.py`、`tools/demo01/run_demo01_tests.py`、`tools/demo02/run_demo02_tests.py`、`tools/demo03/run_demo03_tests.py`、`tools/migrate/run_migrate_tests.py`、`tools/ext_a04/run_ext_a04_tests.py`。

`fix_guard_scope` 由脚本逐 runner 读取其历史 prestate 的 `protectedTreeHashes` 与 17 文件集合求交集计算（结果如下，代码中逐 runner 精确列出子集，未改动的文件不列入）：

| runner | 所用 prestate | fix_guard_scope（该 prestate∩17 runner） |
|---|---|---|
| `tools/prism/run_prism_tests.py` | MOD-C | （空） |
| `tools/fileio/run_fileio_tests.py` | IO-01 | `tools/document/run_document_tests.py`、`tools/prism/run_prism_tests.py` |
| `tools/gap/run_gap_tests.py` | GAP-01 | 15 项：demo01/02/03、document、events、fileio、image、migrate、plots、prism、references、slides、statistics、vector、wps 的 `run_*_tests.py` |
| `tools/ext_a04/run_ext_a04_tests.py` | EXT-A04 | `tools/fileio/run_fileio_tests.py`、`tools/gap/run_gap_tests.py`、`tools/prism/run_prism_tests.py` |
| `tools/document/run_document_tests.py` | MOD-F | `tools/prism/run_prism_tests.py` |
| `tools/slides/run_slides_tests.py` | MOD-G | demo01、document、fileio、image、prism（5） |
| `tools/image/run_image_tests.py` | MOD-D | demo01、document、fileio、prism（4） |
| `tools/wps/run_wps_tests.py` | MOD-B | demo01、document、fileio、image、prism、slides（6） |
| `tools/references/run_references_tests.py` | MOD-J | demo01、document、fileio、image、prism、slides、wps（7） |
| `tools/plots/run_plots_tests.py` | MOD-E | demo01、demo02、document、fileio、image、prism、references、slides、wps（9） |
| `tools/events/run_events_tests.py` | MOD-H | demo01、demo02、document、fileio、image、plots、prism、references、slides、wps（10） |
| `tools/statistics/run_statistics_tests.py` | MOD-I | demo01、demo02、document、events、fileio、image、plots、prism、references、slides、wps（11） |
| `tools/vector/run_vector_tests.py` | MOD-K | demo01、demo02、document、events、fileio、image、plots、prism、references、slides、statistics、wps（12） |
| `tools/demo01/run_demo01_tests.py` | DEMO-01 | document、fileio、prism（3） |
| `tools/demo02/run_demo02_tests.py` | DEMO-02 | demo01、document、fileio、image、prism、references、slides、wps（8） |
| `tools/demo03/run_demo03_tests.py` | DEMO-03 | demo01、demo02、document、events、fileio、image、plots、prism、references、slides、statistics、vector、wps（13） |
| `tools/migrate/run_migrate_tests.py` | MIG-01 | demo01、demo02、demo03、document、events、fileio、image、plots、prism、references、slides、statistics、vector、wps（14） |

### 2.3 各 runner 修改内容

- **`tools/prism/run_prism_tests.py`**：B03 增加 `ext_a04_scope`（grid 3 文件），豁免并断言这 3 项确实已变更、其余 MOD-C prestate 574 文件 0 差异；`fix_guard_scope` 为空；检查 ID/总数（50）与所有行为断言不变。
- **`tools/fileio/run_fileio_tests.py`**：B03 增加 `fix_docver_scope`（3 文件）、`ext_a04_scope`（grid 3 文件）与脚本按 IO-01 prestate 计算的 `fix_guard_scope`（document、prism 两 runner）；分别计算并断言三组授权范围均已实际变更、授权范围外其余 prestate 文件 0 差异；检查 ID/总数（31）与全部行为断言不变。
- **`tools/gap/run_gap_tests.py`**：
  - B02 增加 `ext_a04_scope`（grid 3 + EXT-A04 更新过的 13 个回归 runner）与 `fix_guard_scope`（按 GAP-01 prestate∩17 runner 计算出的 15 项），断言两组授权范围实际变更清单与集合相等、授权范围外其余 prestate 文件 0 差异；保留原 prestate 元数据/参考夹具/catalog/旧 tasksState 断言。
  - G11 重命名/更新为 `G11_tool_read_only_no_repo_mutation_and_valid_tasks`：保留只读核心不变量（`build_gap_report`/写输出前后 `tasks.json`、`catalog.tsv`、GAP-01 prestate 三散列不变；`r2["report"] == REPORT`；catalog SHA-256 与 GAP prestate 一致）；将过期冻结计数 `len(tasks)==34`/`current==GAP-01`/`DONE==29` 替换为任务表结构有效性（任务数 ≥34、ID 非空且唯一、state 属于 `TODO/READY/ACTIVE/REVIEW/BLOCKED/DONE`、`current` 存在于任务 ID 中）；总检查数 16 不变。
- **下游 13 个回归 runner（document/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03/migrate）**：仅在既有 `authorizedExtA04Scope` 逻辑旁新增 `fix_guard_scope`（脚本按各自 prestate 交集生成精确子集）与 `fix_guard_changed` 计算/循环跳过/条件及详情字段；保留 `ext_a04_scope`、`ext_a04_required`、`authorizedExtA04Scope`/`authorizedExtA04Changed` 字段、demo01 的 `fix_docver_scope` 以及所有原断言/期望/计数。
- **复核退回修正（第二轮）**：首轮交付后独立复核发现上述 13 个 runner 的 `fix_guard_changed` 循环误写成 `if not gp.exists() or sha_file(gp):`（JSON 类 runner 为 `sha_bytes(gp.read_bytes()):`，返回非空 64 位 hex 恒真），未对照 prestate 散列，导致「`fix_guard_scope` 内文件确实已变更」检查会恒真并可能漏检回退。当时 17 文件确已变更故套件仍真实全绿，但该守卫缺陷必须修正：改为 `pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)` 与 `if not gp.exists() or sha_file(gp) != pre_hash:`（或 `sha_bytes(gp.read_bytes()) != pre_hash`）；`ext_a04`/`fileio`/`gap` 原本对照 prestate 散列或主循环正确，`prism` 的 `fix_guard_scope` 为空不涉及。断言 ID/期望/计数与豁免集合未改动；重跑 22 套件 + m1 + arch + check 三模式全绿，重新生成 `01–08` 证据（`06` 更新新散列/实际变更，`07` 增加 13 runner 对照 prestate 散列的静态核验）并再次置 REVIEW。
- **`tools/ext_a04/run_ext_a04_tests.py`**：B01 增加 EXT-A04 prestate∩17 runner 的 `fix_guard_scope`（fileio、gap、prism 3 项）并断言其全部变更、其余受保护 old prestate 文件 0 差异；保留 1423 计数、既有 `allowedScopeOriginalHashes` 3 项和 `authorizedRegressionGuardOriginalHashes` 13 项检查（13 原稿散列仍全部 != 且文本仍含 `authorizedExtA04Scope`）；20 断言总数不变。
- **不修改**：任何业务模块（`editors/`、`adapters/`、`core/`、`shell/`、`hosts/`、`workers/`、`demo/`）、`contracts/`、`tests/` 任何文件、`catalog.tsv`、旧证据/旧 prestate JSON、`tasks.json` 其他 35 项任务定义/依赖/状态、`tools/grid/run_grid_tests.py`；不新增依赖/网络/GUI/外部桌面软件。

## 3. 影响、兼容、限制与回退

- 修改：17 个 runner 的守卫豁免段（3 个核心修复 + 14 个下游闭包）与 GAP G11 旧冻结计数断言；新增 FIX-GUARD-01 证据（00–08、ADR-16、README、WORKLOG）；交接更新仅 `tasks.json` FIX-GUARD-01 字段、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、业务模块、`tests/`、`catalog.tsv`（SHA `0ece6bac…`）、旧证据、参考夹具 7 文件、其他 35 项任务定义/依赖/状态；FIX-GUARD prestate 1441 个受保护文件 0 差异（17 runner 原散列已记录并均实际变更为新散列）；未提交/推送。
- 限制：本次仅同步跨任务 prestate 豁免范围与 GAP G11 仅读/任务结构断言；不重新验收任何业务能力、不修改产品逻辑与任何行为断言；`fix_guard_scope` 是各历史 prestate 的静态交集（未来任务再次修改这些 runner 需按同一先例继续记录并透明更新）；GAP G11 不再冻结任务数量/current/DONE 计数，但保留任务表结构合法与只读核心不变量。
- 回退：按 `00-pre-state.json` 的 `authorizedGuardSyncOriginalHashes` 将 17 个 runner 还原原稿（或等价逆操作删除守卫豁免段与 G11 新断言并恢复旧 ID/旧冻结计数）；删除 `docs/workstation/evidence/FIX-GUARD-01/`；恢复 `tasks.json` FIX-GUARD-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；旧证据/业务模块/契约/夹具不涉及修改，回退后 prism/fileio/gap 将恢复 49/1、30/1、14/2 的已知过期守卫状态。
