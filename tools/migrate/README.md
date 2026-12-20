# tools/migrate/ — MIG-01 旧库导入与回退迁移工具（纯标准库）

仅使用 Python 3.9 标准库与既有公开层（`core.project.ProjectStore` 作为新项目资产存储、`hosts.fileio.GLOBAL_ORIGINAL_WRITE_ENABLED` 边界标志）；不修改 `mac/`、`contracts/`、既有模块、`demo/`、测试或夹具；不访问真实用户旧库/个人目录；不下载/安装依赖、不启动任何 GUI/旧版桌面应用；不新建存储层（新项目资产由既有 STORE 沙盒管理，`migration-report.json`/`package-manifest.json`/`export.json` 是迁移输出清单/报告）。

## 文件

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 信封、canonical JSON、SHA-256。 |
| `capabilities.py` | `legacy-migration-v1` 配置与 7 项能力差异（supported=3、limited_degradation=1、unsupported=2、unverified_external=1）、外部未验报告。 |
| `legacy_fixture.py` | 在显式全新 workdir 生成合成旧库副本（内部 marker schema `labarchive.legacy.workspace.v1`，受 `mac/DeskPrototype/Room` 旧结构启发的子集）：`legacy-version.json`、`folders.json`、`room.json`（对象/位置/drafts）、`roots/micro/...`（同名不同目录图、原文档、观察记录、未分类 `.dat`、不支持 `.xyz`、未映射位置图、记录本 `记录本.json` + `照片/<uuid>.jpg`，有意缺失第二张照片与离线根引用）；所有字节确定合成，非真实旧库。 |
| `inspector.py` | `inspect_source(source_root)`/`preview_migration(source_root)`：只读校验 marker、源文件逐文件 size/SHA-256 与 `sourceDigest`；分类 `migratable/needs_confirmation/offline/unsupported`；稳定/确定 assetKey（按完整相对路径，同名独立）；对象/记录本页码条目/照片引用/草稿映射/旧布局附加信息 `layoutInfoAdditions`；差异清单 `diff`；不改源/不建目标。 |
| `engine.py` | `MigrationEngine.execute(fail_at)` 五步迁移执行：复用 `ProjectStore` 注册迁移引用资产（默认 `storageMode="reference"`，不复制原件字节；`workspace/` 默认不创建）；`verify_target` 重启复验；`package_copy` 显式选择打包复制；`export_snapshot`/`restore_from_export` 导出/恢复演练；`rollback_drill` 重新选择原工作区回退验证；`preview_digest`。 |
| `run_migrate_tests.py` | 17 断言套件（B01–B07、I01_01–02、M01–M06、C01–C02）。 |

## 五步语义与 API

1. **只读清点**：`inspect_source(source_root)` 仅接受显式源副本根 + marker `labarchive.legacy.workspace.v1`（非根目录/非用户 home），列出来源结构（12 文件=3 元数据+9 载荷，共 9 个实际载荷项 + 2 个离线引用项 = 11 项），逐文件 SHA-256/size，`sourceDigest = sha256(canonicalJson(manifest))`；不写源、不建目标。
2. **只读预演/差异**：`preview_migration(source_root)` 返回分类：migratable=7（同名 `组织全景.png` 在不同目录各 1 个独立 assetKey；`观察记录.txt`；`实验方案.docx`；`未映射位置图.png`；记录本 JSON；记录本照片 jpg）、needs_confirmation=1（`未分类.dat`，`unclassified_legacy_kind`）、offline=2（缺失记录本照片 `missing_legacy_photo` + 离线根 `offline_root_unavailable`）、unsupported=1（`旧仪器导出.xyz`，`unsupported_legacy_format`）；保留原目录结构（`preserveRelativePath`、`targetLocator="legacy/<rel>"`、`workspaceCopyPath="workspace/<rel>"`）；无法映射 `obj-0005 loc=custom-corner` 进入 `layoutInfoAdditions`；记录本 `journal-0001` 4 页、页码 1..4、每页条目数 `[2,2,1,1]`、照片引用 2（1 存在 1 缺失）；草稿 2 条映射到对应文件 assetKey（含同名子目录图独立 assetKey）；`diff` 含每条动作（`register-reference`/`hold-for-confirmation`/`record-offline`/`record-unsupported`/`append-legacy-layout-addition`）。
3. **新项目/ID 映射/默认引用**：`MigrationEngine(source_root, target_root).execute(fail_at=None)` 在全新/可恢复目标根创建 `project/`（`ProjectStore(project_id="proj:mig:001")`），为每个 migratable 文件注册不可变引用资产：`assetId=assetKey="mig-asset-"+sha256("legacy-asset:"+relativePath)[:16]`、`locator="legacy/"+relativePath`、`format="migration.reference.v1"`、`fingerprint=源文件sha256`、`content=canonicalJson({schema:"migration.reference.v1", legacyItemId, relativePath, name, kind, size, sha256, sourceVersion, sourceDigest, storageMode:"reference", legacyLocator, preserveRelativePath, notebook?})`。默认不复制原件字节：目标不创建 `workspace/`，未选择附件不写盘；无法迁移/离线/不支持/待确认项保留在 `migration-report.json` 映射中，不静默丢失；写 `migration-report.json`（`schema="migration.report.v1"`），包含源版本/摘要、project 资产列表、完整 mapping（migratable/needsConfirmation/offline/unsupported/files/objects/notebooks/drafts/layoutInfoAdditions/sameNameGroups/sourceFiles/diff）、verification（文件数/字节/哈希/记录本页/照片/草稿/布局附加/同名独立/默认引用）、idempotency、rollback。
4. **核对/幂等/失败重试**：
   - `verify_target(source_root,target_root)` 重新打开新 ProjectStore 重放日志，核对资产数/当前修订 contentHash/locator/fingerprint 与报告一致、源摘要一致、映射与新鲜预览一致、打包清单与文件哈希（若存在 `package-manifest.json`）；返回 `verified/restartVerified/assetCount/assetIds/logEntryCount/sourceUnchanged/...`。
   - 重复 `execute()`：按确定 assetId 检测既有资产并核对内容，返回 `newlyRegistered=0/skippedExisting=7/assetCount=7`，不追加 ProjectStore 日志/不产生重复资产/不改变映射；`migration-report.json` 的 idempotency 计数更新，`mapping/project/verification` 保持。
   - 失败注入：`fail_at="after_asset_partial"`（注册前 3 个资产后返回 PACT `internal_error/reason=injected_failure/recoverable=true/actions=["retry"]`，不写报告/不建 workspace，目标只留有效 ProjectStore 部分状态）、`fail_at="before_report"`（全部资产后、报告前失败）、`package_copy(..., fail_at="mid_copy")`（暂存 1 个文件后失败并清理 staging，不建/不改 `workspace` 与清单）、`export_snapshot(..., fail_at="mid_copy")`（清理未完成的导出目录）。重试均无重复/无半成品，最终映射与干净迁移一致，源副本不变。
   - 显式打包复制：`package_copy(source_root,target_root,relative_paths,fail_at=None)` 仅接受 migratable 相对路径的显式列表；`needs_confirmation` 返回 `validation_failed/needs_confirmation_required`、`unsupported` 返回 `unsupported_capability/unsupported_file_kind`、离线返回 `not_found/source_offline_unavailable`、未知路径 `not_found/legacy_path_not_found`；字节先暂存并验证 SHA-256 再原子进入 `workspace/<rel>`，清单 `package-manifest.json`（`schema="migration.package.v1"`，selected/counts）；重复同选择 `copiedCount=0/skippedExisting`，追加选择合并清单；未选择文件不复制。
5. **重启/导出/恢复/回退演练**：
   - 重启：`verify_target` 新开 ProjectStore 重放，返回 `restartVerified=true`、logEntryCount=8、资产 7 引用完整。
   - 导出：`export_snapshot(source_root,target_root,export_root,copy_paths=None)` 生成 `export.json`（`schema="migration.export.v1"`，project assets 内容/摘要/指纹、reportDigest、copiedPayloads），默认不复制载荷；显式 `copy_paths` 时才把所选文件复制到 `export/payloads/<rel>` 并逐一核验 SHA-256。
   - 恢复：`restore_from_export(export_root,restore_root)` 在全新目录重建 ProjectStore（7 资产，内容哈希与导出完全一致），仅恢复导出中显式复制的载荷到 `restore/workspace/<rel>`（核验 SHA），写 `restored-report.json`；不修改导出与目标。
   - 回退：`rollback_drill(source_root,target_root=None)` 仅重新只读选择原源副本（不读取目标/新工具状态），返回 `mode="reselect_original_workspace"`、`requiresNewToolState=false`、源版本/摘要/分类/预览摘要；验证源目录字节/散列不变、回退不依赖新项目。
- 错误信封全部为 PACT 1.0.0 `ErrorResponse`（`invalid_request`、`unsupported_format`、`not_found`、`version_conflict`、`validation_failed`、`unsupported_capability`、`fingerprint_mismatch`、`internal_error` 等冻结码）。

## 限制与未验

- 合成内部 `labarchive.legacy.workspace.v1` 子集（受 `mac/DeskPrototype/Room/room.json`、`Notebook.swift` 记录本/照片/drafts 结构启发）；不是完整旧版应用数据库，不解析真实 bookmark/资源分支/xattr/符号链接/完整 Office 二进制/旧 Prism 数据库；仅 PNG/JPEG/DOCX 合成字节头 + 文本。
- 真实旧版 macOS/Windows 应用、真实用户旧库/个人目录、原生入口切换实机、Windows 宿主、GUI/Finder/拖放、跨进程并发、性能门槛（PLAN 26–30）未验；本工具未下载/安装/启动任何外部桌面程序，未读取/写入用户真实数据/库/工程/配置。
