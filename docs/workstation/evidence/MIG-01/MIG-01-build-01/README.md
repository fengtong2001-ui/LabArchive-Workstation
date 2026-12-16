# MIG-01-build-01 证据入口（旧库导入与回退 / M5）

工单：MIG-01「旧库导入与回退」（M5，role 迁移，depends DEMO-03；scope「迁移工具与隔离副本」；accept「第 09 节五步完成，同名文件、离线引用和重复导入均验证」；resume「先只读清点并输出差异清单」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 MIG-01-build-01）。

路线：新增纯标准库无头迁移工具 `tools/migrate/`（复用既有 `core.project.ProjectStore` 作为新项目沙盒资产存储与 `hosts.fileio.GLOBAL_ORIGINAL_WRITE_ENABLED` 边界标志，不新建存储层、不复制业务逻辑）；标注旧库 schema 为内部合成 `labarchive.legacy.workspace.v1` 子集（受 `mac/DeskPrototype/Room` 的 `room.json`/`记录本.json` 结构启发，非真实旧库解析），合成源夹具只在全新 `--workdir` 生成；完整覆盖第 09 节五步、同名独立身份、离线引用、默认引用/显式打包复制、重复导入幂等、失败注入与重试、重启/导出/恢复演练、原工作区重选回退；不修改任何既有模块/测试/旧证据/正式应用/夹具。设计/限制/未验见 [ADR-13-legacy-migration.md](ADR-13-legacy-migration.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/work-mig" --out-dir "$TMP/out-mig"
# 预期 exit 0；SUMMARY MIG-01 pass=17 fail=0 contractVersion=1.0.0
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
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）须存在（仅 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。合成旧库源、目标项目、打包 workspace、导出/恢复目录只在全新 `--workdir` 生成；只读源副本全流程字节/散列不变；无网络、无下载/安装、无第三方依赖，不启动任何 GUI/旧版桌面应用/外部桌面程序，不读取/写入用户真实旧库/数据/工程/配置。

## 交付位置

- `tools/migrate/`：`envelope.py`（PACT 1.0.0 信封）、`capabilities.py`（`legacy-migration-v1` 能力差异/外部未验）、`legacy_fixture.py`（workdir 合成旧库副本 12 文件）、`inspector.py`（只读清点/预演/差异/同名/离线/记录本/草稿/版式附加）、`engine.py`（`MigrationEngine`/`verify_target`/`package_copy`/`export_snapshot`/`restore_from_export`/`rollback_drill`）、`run_migrate_tests.py`（17 断言）、`__init__.py`、`README.md`。
- `tests/migrate/run_tests.py`（仅标准库薄入口，无第一方导入）+ `tests/migrate/README.md`。
- 证据目录本文件所在 `docs/workstation/evidence/MIG-01/MIG-01-build-01/`（14 文件，见下表）；交接 `tasks.json`（MIG-01 REVIEW/owner/evidence 14 项/reviewer 空/current=MIG-01）、`HANDOFF.md` 顶部 MIG-01 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射（第 09 节五步 + 同名/离线/重复导入）

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **① 只读清点源副本** | 合成源 12 文件（3 元数据 `legacy-version.json`/`folders.json`/`room.json` + 9 载荷），源版本 `legacy-2026-12-17`，marker schema `labarchive.legacy.workspace.v1`；逐文件 size/SHA-256 与 `sourceDigest=sha256:2a6bc39f…` 复算一致；载荷 9 项：migratable 7、needs_confirmation 1、unsupported 1、offline 0（另 2 个离线引用项），实际条目共 11 项（7+1+1+2），总字节 5331、载荷字节 1460；`inspect_source`/`preview_migration` 只读（源树字节/散列不变、不创建目标）；缺失源、无 marker 任意目录均 PACT ErrorResponse 合法。 | `03-inspect-preview.json`、I01_01、B06–B07、ADR-13 §2.1 |
| **② 只读预演分类/差异/结构** | 7 个 migratable 确定 `assetKey="mig-asset-"+sha256("legacy-asset:"+rel)[:16]`（`04c3220f…` 观察记录.txt、`6e812e30…` 记录本.json、`813552fc…` sub/组织全景.png、`838fc73e…` 组织全景.png、`87e7d4eb…` 照片/11111111….jpg、`abb07220…` 未映射位置图.png、`e4e3250f…` 实验方案.docx）；保留相对结构 `preserveRelativePath=true`、`targetLocator="legacy/<rel>"`、`workspaceCopyPath="workspace/<rel>"`；同名 `组织全景.png` 两处（`roots/micro/`、`roots/micro/sub/`）2 个不同 assetKey/独立身份（`sameNameGroups` count=2/distinctIdentities=2）；`未分类.dat` → needs_confirmation/`unclassified_legacy_kind`；`旧仪器导出.xyz` → unsupported/`unsupported_legacy_format`；离线引用 `roots/offline-drive/离线文档.txt`（`offline_root_unavailable`）与缺失照片 `22222222….jpg`（`missing_legacy_photo`）；记录本 `journal-0001` 4 页、页码 `[1,2,3,4]`、每页条目 `[2,2,1,1]`、照片引用 2（1 存在映射 `87e7d4eb…`、1 缺失）；2 条草稿映射到对应独立 assetKey（`观察记录.txt` page0 rev-1 文本、`sub/组织全景.png` page0 rev-2 待确认图注，`mapped=true/requiresReview=true/status=mapped_requires_review`）；无法映射位置 `obj-0005 loc=custom-corner` → `layoutInfoAdditions`（`layout-add-0001`、位置 `[0.12,0.18]`）；9 个对象映射；12 项 `diff` 含 `register-reference`/`hold-for-confirmation`/`record-unsupported`/`record-offline`/`append-legacy-layout-addition`；`previewDigest=sha256:2ac7708f…`。 | `03-inspect-preview.json`、I01_02、ADR-13 §2.1 |
| **③ 新项目/确定 ID/默认引用** | `MigrationEngine.execute()` 在全新目标根创建 `project/`（既有 `ProjectStore(project_id="proj:mig:001")`，固定时钟，7 资产 `r1`，日志 8 条）与 `migration-report.json`（`migration.report.v1`），不创建 `workspace/`/清单；7 个 `migration.reference.v1` 资产（assetId/locator `legacy/<rel>`/fingerprint 源 SHA-256/`storageMode=reference`），未选择附件不写盘；待确认/不支持/离线项保留在报告 `mapping` 中不静默丢失；`originalWriteEnabled=false`、`defaultCopyMode=reference`；报告核验源 12/载荷 9/项 11/注册资产 7、源字节 5331/载荷字节 1460/注册载荷字节 1395、记录本页 4/每页条目 `[2,2,1,1]`/照片 2（1 存 1 缺）/草稿 2 已映射/版式附加 1/同名组 1 独立/复制载荷 0；`verify_target` 新开 STORE 重启复验 `restartVerified=true`、资产 7/日志 8/源不变；源全树不变。 | `04-five-step-migration.json`、M01、ADR-13 §2.2 |
| **④ 核对/重复导入/失败重试/显式打包** | **重复导入**：再次 `execute()` 返回 `newlyRegistered=0/skippedExisting=7/assetCount=7`，`idempotency={newlyRegistered:0,skippedExisting:7,assetCount:7,repeatSafe:true}`，`mapping/verification` 与首次相同、资产 7/日志仍 8/资产 ID 不变、无重复资产/日志或新副本，已有 workspace/清单保留。**显式打包复制**：`package_copy` 初选两张同名图 → workspace 恰好 2 文件、SHA 与源一致、`package-manifest.v1` counts `{selected:2,copiedThisRun:2,skippedExisting:0,workspaceFiles:2}`；重复同选择 `copiedCount=0/skippedExisting=2`、manifest 不变；追加记录本 JSON+照片 → 复制 2、总计 4 文件 `{selected:4,copiedThisRun:2,skippedExisting:0,workspaceFiles:4}`；`migration-report.json` 不被改；错误 `unsupported_capability/unsupported_file_kind`、`validation_failed/needs_confirmation_required`、`not_found/source_offline_unavailable`、`not_found/legacy_path_not_found` Schema 合法且不改 workspace/报告。**失败注入**：`after_asset_partial` 3 资产后 PACT `internal_error/injected_failure/recoverable=true/actions=["retry"]`（目标 3 资产/4 日志、无报告/无 workspace/无 staging 残留），重试注册剩余 4/跳过 3、最终映射/项目/验证与干净迁移一致；`before_report` 7 资产后无报告失败，重试 0 新注册/跳过 7、映射一致；`package_copy(fail_at=mid_copy)` staging 1 后失败并清理、重试复制 2；`export_snapshot(fail_at=mid_copy)` 清理导出目录；源全程不变。 | `05-same-name-offline-package.json`、`06-repeat-failure-retry-rollback.json`、M02–M04、B06、ADR-13 §2.2 |
| **⑤ 重启/导出/恢复/回退演练** | `verify_target` 重启复验（资产 7/日志 8/复制载荷 4）。默认 `export_snapshot` 不复制载荷：导出目录仅 `export.json`（`migration.export.v1`，7 资产含内容/指纹/修订哈希、`reportDigest` 与目标报告一致、`copiedPayloads=[]`、默认引用）；显式 `copy_paths` 记录本 JSON+照片 → `export/payloads/` 恰含 2 文件且 SHA 与源一致；`restore_from_export` 在全新目录重建 7 资产（内容哈希与导出一致）、只恢复 2 个显式载荷到 `restore/workspace/`、写 `restored-report.json`（`migration.restore.v1`）；无复制载荷导出恢复后 7 资产、0 载荷、无 workspace；导出/原目标/源在恢复后不变。**回退**：将原目标目录临时移开（模拟无新项目/新工具状态）调用 `rollback_drill(source)` 只读重选原源副本成功，`mode=reselect_original_workspace`、`requiresNewToolState=false`、`targetRequired=false`、源版本/摘要/文件 12/载荷 9/分类一致、`previewDigest=sha256:2ac7708f…` 与初始/最终预演一致；目标恢复后迁移报告/映射完整；源全树不变。 | `06-repeat-failure-retry-rollback.json`、M05–M06、ADR-13 §2.2 |
| **能力差异/外部未验/边界与回归** | `legacy-migration-v1` 7 项能力：`supported=3`（只读清点+源散列、只读预演分类/版式附加、五步迁移默认引用/幂等重试）、`limited_degradation=1`（内部合成 legacy schema 子集）、`unsupported=2`（真实旧版数据库/全部格式；原生入口切换/Windows GUI）、`unverified_external=1`（真实旧版桌面/用户数据/Windows/macOS 实机）；`unverified_external_report` 全部特性 false、`verified=false`、声明不启动/不下载/不安装任何外部桌面/GUI、不读写用户真实库/数据/配置、仅显式合成源副本；`tools/migrate` 仅标准库+既有层（core/hosts）+同目录导入，无 GUI/网络/第三方/用户路径 token；薄入口仅标准库；冻结 contracts 56 文件 0 差异；prestate 1388 受保护旧文件 0 变化、参考夹具 7 文件 0 变化；ARCH 0 违规；check.py 三模式 0；无残留进程/GUI；无提交/推送。 | `02-migrate-tests.json/.txt`、`07-capabilities-external.json`、`08-boundary-static.json`、`09-final-check.txt`、B01–B07、C01–C02、ADR-13 §2.1/§3 |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（MIG-01 TODO、current=MIG-01、DONE 28/34）、冻结 contracts 56 核对 0 差异、1388 个受保护旧文件散列、参考夹具 7 文件散列、新目录起始状态 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `tools/migrate`、`tests/migrate` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/外部桌面程序启动说明 |
| `02-migrate-tests.json` / `02-migrate-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**17 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-inspect-preview.json` | 只读清点/源散列/预演分类/同名独立/离线/不支持/待确认/记录本页照片/草稿/对象与版式附加/差异清单 |
| `04-five-step-migration.json` | 五步迁移报告/项目 7 资产/默认引用/核验计数与字节/记录本草稿版式/重启复验 |
| `05-same-name-offline-package.json` | 同名独立身份/离线与待确认/不支持项、显式打包复制初选/重复/追加、错误响应、默认引用保持 |
| `06-repeat-failure-retry-rollback.json` | 重复导入幂等、四类失败注入与重试、重启/导出/恢复（默认引用+显式复制）、回退重选原工作区 |
| `07-capabilities-external.json` | `legacy-migration-v1` 能力差异 7 项（3/1/2/1）与外部未验报告 |
| `08-boundary-static.json` | B01–B07/I/C 断言摘要、prestate/保护文件/参考夹具/契约/ARCH/回归/检查/扫描结果 |
| `09-final-check.txt` | 最终校验：tests/migrate A/B 17/0、M1 6/6 215、既有回归 12 套、ARCH 0 违规、check.py 三模式、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-13-legacy-migration.md` | ADR-13「M5 旧库导入与回退迁移工具（MIG-01）」 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/migrate` **17/0 exit 0**（A/B 新临时目录去 `ranAt` 一致，03–07 场景 JSON 一致）；五步迁移、同名独立身份、离线引用、默认引用/显式打包复制、重复导入幂等、失败注入/重试、重启/导出/恢复、回退重选原工作区与能力/外部未验全部通过。
- **未验**：真实旧版 LabArchive macOS/Windows 桌面应用、真实用户旧库/个人目录/原文档/配置、原生应用入口切换实机、bookmark/security-scoped access、资源分支/xattr、完整 Office/Prism 旧二进制、Windows 宿主、Finder/拖放/GUI、跨进程并发/磁盘满/断电/性能门槛（PLAN 26–30）；未下载/安装/启动任何外部桌面程序，未读取/写入真实用户数据；无 numpy/pandas/scipy/第三方依赖。
- 交接：`tasks.json` MIG-01 = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MIG-01-build-01，evidence 14 项，reviewer 空），不置 DONE；current 保持 MIG-01，既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-13、README/WORKLOG，确认无残留进程/外部依赖/GUI/桌面程序且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `tools/migrate/`、`tests/migrate/`、`docs/workstation/evidence/MIG-01/`；恢复 `tasks.json` MIG-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先只读清点并输出差异清单」），删除 HANDOFF 顶部 MIG-01 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
