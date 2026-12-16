# MIG-01-build-01 施工记录（WORKLOG）

工单：MIG-01「旧库导入与回退」（M5，role 迁移，depends DEMO-03；scope「迁移工具与隔离副本」；accept「第 09 节五步完成，同名文件、离线引用和重复导入均验证」；resume「先只读清点并输出差异清单」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 施工范围与步骤

1. 读取 `docs/workstation/PLAN.md` 第 09 节五步与 02/04/06–12、26–30 节、PACT-01 `contracts/` 1.0.0、ARCH-01、既有 `core.project.ProjectStore`/`hosts.fileio` 公开接口及 `mac/DeskPrototype/Room` 的旧结构参考；捕获 `00-pre-state.json`（受保护旧文件 1388、参考夹具 7、冻结 contracts 56 差异 0、`check.py`/`--baseline` 基线）；`tasks.json` MIG-01 置 ACTIVE（owner 我）。未修改任何既有文件/模块/测试/旧证据/正式应用/夹具。
2. 新增 `tools/migrate/envelope.py`：PACT 1.0.0 信封、canonical JSON、SHA-256。
3. 新增 `tools/migrate/capabilities.py`：`legacy-migration-v1` 配置、7 项能力差异（supported=3、limited_degradation=1、unsupported=2、unverified_external=1）、`unverified_external_report`（verified=false，全部特性 false，声明不启动/不下载/不安装任何外部桌面/GUI、不读写用户真实库/数据/配置、仅显式合成源副本）。
4. 新增 `tools/migrate/legacy_fixture.py`：`write_legacy_fixture(root)` 仅在全新/空 root 写合成旧库副本 12 文件（3 元数据+9 载荷，全部确定性合成字节；含同名不同目录图 `roots/micro/组织全景.png` 与 `roots/micro/sub/组织全景.png`、未映射位置图、观察记录、合成实验方案.docx、记录本 JSON+已附带照片、未分类 `.dat`、不支持 `.xyz`、离线根引用、有意缺失的第二张照片；记录本 4 页 `[2,2,1,1]` 页条目、照片 2（1 存 1 缺）；对象 9 含 `obj-0005 custom-corner` 与 `obj-0008` 离线；草稿 2 条）。schema marker `labarchive.legacy.workspace.v1`、`sourceVersion=legacy-2026-12-17` 明确其为内部合成子集而非真实旧库。
5. 新增 `tools/migrate/inspector.py`：`inspect_source`/`preview_migration` 只读校验显式非 home 源根与 marker、拒绝 symlink/非普通文件；逐文件 size/SHA-256 生成 `sourceDigest`；输出分类计数、源结构、确定性 `assetKey`、`targetLocator/preserveRelativePath/workspaceCopyPath`、同名组（2 个独立身份）、记录本页码/每页条目/照片引用（存在/缺失）、草稿映射（requiresReview）、对象与版式附加（`layoutInfoAdditions`/`layout-add-0001`）、`diff` 动作。
6. 新增 `tools/migrate/engine.py`（复用既有 `ProjectStore`）：
   - `MigrationEngine.execute(fail_at)`：目标根重叠/非空/非本工具状态拒绝；仅 migratable 7 项注册 `migration.reference.v1` 引用资产（`assetId=assetKey`、locator `legacy/<rel>`、fingerprint 源 SHA、`storageMode=reference`，不复制原字节/不建 `workspace/`）；已有资产核对冲突或跳过；写确定性 `migration-report.json`（完整 mapping、verification、idempotency、rollback、workspace）。
   - `verify_target`：新开 ProjectStore 重放日志，核对资产/修订内容哈希/locator/fingerprint、报告与新鲜预览逐段一致、可选 package 清单文件 SHA；恢复报告去除绝对沙盒路径保持 A/B 确定性。
   - `package_copy`：显式 migratable 路径子集，staging+源 SHA 核验+原子进入 `workspace/`；`package-manifest.json`（`migration.package.v1`）合并/重复幂等；错误原因明确且不改 workspace/报告；失败清理 staging/不建半成品。
   - `export_snapshot`/`restore_from_export`：`export.json`（`migration.export.v1`）默认不复制载荷，仅显式 `copy_paths` 复制到 `export/payloads/`；全新 restore 目录重建 7 资产并仅恢复显式载荷，写 `restored-report.json`；失败清理未完成导出目录。
   - `rollback_drill`：只读重选原源副本，不读取目标/新工具状态，返回 `mode=reselect_original_workspace`/`requiresNewToolState=false`/`previewDigest` 等；测试先把目标目录临时移开再调用以证明独立。
7. 新增 `tools/migrate/__init__.py`、`tools/migrate/README.md`；`tools/migrate/run_migrate_tests.py` 17 断言（B01–B07、I01_01–02、M01–M06、C01–C02）；`tests/migrate/run_tests.py` 仅标准库薄入口（无第一方导入）+ `tests/migrate/README.md`。
8. 运行套件、修正自测失败（见 §2），A/B 复跑确认 02 去 `ranAt` 一致、03–07 场景 JSON 逐字节一致、无绝对临时路径泄漏；最终全量校验与证据 01–09 写入，更新交接资料并置 REVIEW（不置 DONE）。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **B04 静态 token 误报**：初版禁止 token 列表含 `"requests"`/`"open("`/`"mac/Desk"`，误命中 `engine.py` 文档字符串单词 “requests”、`os.fdopen(`（子串 `open(`）以及注释/能力说明中的 `mac/DeskPrototype` 参考来源。修正为只对真实函数调用 `(?<![\w.])open\s*\(` 检测、删除泛词并用用户主目录绝对路径前缀（拼接构造，避免源码出现该字面量）检查脱敏；保留全部禁止依赖/网络/GUI/子进程检查，未放宽。
2. **I01_02 `preserveRelativePath` 期望类型错误**：测试初版期望 `preserveRelativePath == rel`，实际实现按语义返回布尔 `True`（原相对路径已在 `relativePath`/`targetLocator` 中保留）。修正断言为 `is True`，并保留 `targetLocator=="legacy/"+rel` 检查；实现未改。
3. **M02 追加选择计数期望错误**：manifest counts 的 `skippedExisting` 是本次新增暂存的跳过数（追加新选择时为 0，重复同选择时为 2）；初版追加场景误期望 2。修正为 0（重复场景保留 2），`selected=4/copiedThisRun=2/workspaceFiles=4` 校验不变。
4. **M04 失败状态检查时机错误**：初版在重试成功后才断言 `not (fail2/"migration-report.json").exists()` 与 `not (fail3/"workspace").exists()`，重试已正确生成报告/workspace 导致误报。修正为在失败后、重试前捕获 `fail2_report_before_retry2`、`workspace_exists_after_pkg_fail`、`staging_entries_after_pkg_fail` 布尔快照再断言，并写入场景证据；失败注入/重试断言未减少。
5. **M05 排序期望写死顺序**：`sorted(export_b_tree_before)` 按 Unicode 排序为 `export.json` → `payloads/…照片/1111….jpg` → `payloads/…记录本.json`，初版手写列表把记录本排在照片前导致误报。修正为对期望列表同样使用 `sorted([...])`；导出文件集合/哈希校验不变。
6. **A/B 场景确定性**：04/06 场景初版含目标/导出绝对临时路径（`verify.recovery.sandbox`、`execute.targetRoot`、`exportRoot`），A/B 目录不同导致不等。修正实现：`verify_target` 的恢复摘要移除绝对 `sandbox` 路径、`execute` 不再返回绝对 `targetRoot`、`export_snapshot` 返回 `exportName` 而非绝对 `exportRoot`；A/B 去 `ranAt` 与 03–07 场景全部相等且输出无绝对路径。
7. **导出失败清理**：`export_snapshot(fail_at="mid_copy")` 中途源哈希不匹配/注入失败/复制校验失败路径补充 `rmtree(export)` 清理，确保失败后不留下半成品导出目录；重跑后 `not fail4_export.exists()` 通过。
8. **文档/说明一致性**：工具 README/ADR/证据 README 按实际 7 项能力（3/1/2/1）、17 断言、12 源文件（3 元数据+9 载荷）、11 条目与最终证据文件名统一核对。

修正后 `tests/migrate`：**17 PASS / 0 FAIL**，exit 0；A/B 去 `ranAt` 一致且 03–07 场景 JSON 一致。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/migrate/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MIG-01 pass=17 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/m1/run_m1.py`：6/6、215 断言 exit 0。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0、`tests/demo03` 16/0 均 exit 0（既有代码/断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（扫描计数见 `08-boundary-static.json`/`09-final-check.txt`）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current MIG-01`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1388 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/Office/旧版 LabArchive/SPSS/FlowJo/Illustrator/EndNote/Zotero/Origin/ImageJHelper/Java 残留进程。
- 关键实测值：源摘要 `sha256:2a6bc39f…`；预览摘要 `sha256:2ac7708f…`；资产 ID `04c3220f…`/`6e812e30…`/`813552fc…`/`838fc73e…`/`87e7d4eb…`/`abb07220…`/`e4e3250f…`；报告核验源 12/载荷 9/项 11/注册资产 7、源字节 5331/载荷字节 1460/注册载荷字节 1395、记录本页 4/每页条目 `[2,2,1,1]`/照片 2（1 存 1 缺）/草稿 2 已映射/版式附加 1/同名组 1 独立；显式打包 2→重复 0→追加 2（总计 4）；失败注入部分注册 3 资产/4 日志→重试 4 新注册+3 跳过；导出默认 0 载荷/显式 2 载荷、恢复 7 资产；回退重选原工作区 `previewDigest=sha256:2ac7708f…`、源不变。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-migrate-tests.json`、`02-migrate-tests.txt`、`03-inspect-preview.json`、`04-five-step-migration.json`、`05-same-name-offline-package.json`、`06-repeat-failure-retry-rollback.json`、`07-capabilities-external.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-13-legacy-migration.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实旧版 LabArchive macOS/Windows 桌面应用、真实用户旧库/个人目录/原文档/配置、原生入口切换实机、bookmark/security-scoped access、资源分支/xattr、完整 Office/Prism 旧二进制、Windows 宿主、Finder/拖放/GUI、跨进程并发/磁盘满/断电/性能门槛（PLAN 26–30）未验；未下载/安装/启动任何外部桌面程序，未读取/写入真实用户数据/库/配置；无 numpy/pandas/scipy/第三方依赖。
- 仅内部合成 `labarchive.legacy.workspace.v1` 子集（PNG/JPEG/DOCX 合成字节头+文本），非真实旧库数据库；`image`/`demo02`/`demo03` 等回归复用仓库隔离 `构建/imagej/` headless 资产并关闭 helper；未新建存储层。

## 5. 交接与回退

- `tasks.json`：MIG-01 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MIG-01-build-01，2026-12-17），evidence 14 项，reviewer 空，current 保持 MIG-01），不置 DONE；既有 DONE 未改。`HANDOFF.md` 顶部追加 MIG-01 条目；`check.py --sync` 重建 `STATUS.md`。
- 独立复核建议：全新临时目录串行运行 `tests/migrate/run_tests.py` A/B（预期 17/0 exit 0，02 去 `ranAt` 一致、03–07 场景 JSON 一致）、`tests/m1/run_m1.py`（6/6、215 断言）、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03、`tools/arch/check_deps.py`（0 违规）与 `check.py` 三模式；抽查 03–09、ADR-13、README/WORKLOG；确认无残留进程/外部依赖/GUI/桌面程序且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `tools/migrate/`、`tests/migrate/`、`docs/workstation/evidence/MIG-01/`；恢复 `tasks.json` MIG-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先只读清点并输出差异清单」），删除 `HANDOFF.md` 顶部 MIG-01 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
