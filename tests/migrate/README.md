# tests/migrate/ — MIG-01 旧库导入与回退测试入口

`tests/migrate/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/migrate/run_migrate_tests.py`。纯 Python 3.9 标准库 + `tools/migrate`（使用既有 `core.project.ProjectStore`/`hosts.fileio` 标志）；无 GUI/旧版桌面应用启动、无真实用户旧库/个人目录访问、无网络、无下载/安装/第三方依赖；合成旧库夹具/目标项目/打包/导出/恢复目录只在 `--workdir` 全新临时目录生成。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY MIG-01 pass=17 fail=0 contractVersion=1.0.0
```

## 覆盖（17 条断言）

- **B01–B07 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；MIG-01 prestate 受保护旧文件（1388）与参考夹具 7 文件 0 变化；`tools/migrate` 迁移模块仅标准库 + 既有层（core/hosts）+ 同目录导入，无 GUI/网络/第三方/用户路径 token；薄入口仅标准库且 README 齐备；5 类代表性错误（缺失源根、任意目录无 marker、非空目标、源/目标重叠、缺迁移报告）PACT `ErrorResponse` Schema 合法且非空目标/源不变；workdir 合成旧库 12 文件（3 元数据+9 载荷）与 9 载荷项、marker schema `labarchive.legacy.workspace.v1`、只读清点前后散列不变、无 numpy/PIL/cairo/tkinter/PyQt/PySide 加载。
- **I01_01 只读清点**：`inspect_source`/`preview_migration` 对合成源副本只读：12 源文件、9 载荷、11 项（含 2 离线引用）；分类 `migratable=7, needs_confirmation=1, offline=2, unsupported=1`；实际载荷文件分类 `7/1/0/1`；sha256 逐文件/源摘要复算一致；总字节一致；调用前后源树全部字节/散列不变；不创建目标；`readOnly=true`。
- **I01_02 预演/差异清单**：7 个 migratable 文件与确定 assetKey `mig-asset-<sha256("legacy-asset:"+rel)[:16]>`；同名 `组织全景.png` 两个不同目录（`roots/micro`、`roots/micro/sub`）2 个独立身份/不同 assetKey；`未分类.dat` needs_confirmation `unclassified_legacy_kind`；`旧仪器导出.xyz` unsupported `unsupported_legacy_format`；离线引用 `roots/offline-drive/离线文档.txt`（`offline_root_unavailable`）与缺失照片 `22222222…jpg`（`missing_legacy_photo`）；记录本 `journal-0001` 4 页页码 `[1,2,3,4]`、每页条目 `[2,2,1,1]`、照片引用 2（1 存在 1 缺失）、已存在照片映射到 `assetKeyTarget`；草稿 2 条（`观察记录.txt` rev-1 文本草稿、`sub/组织全景.png` rev-2 待确认图注）映射到各自独立 assetKey 且 `requiresReview`；未映射位置 `obj-0005 loc=custom-corner` 进入 `layoutInfoAdditions`（位置 `[0.12,0.18]`，`layout-add-0001`）；对象 9 个映射（obj-0008 offline、obj-0004 记录本 JSON）；`diff` 12 项含五类动作。
- **M01 五步迁移（默认引用）**：`MigrationEngine.execute()` 在全新目标创建 `project/`（`ProjectStore`）与 `migration-report.json`，不创建 `workspace/`/`package-manifest.json`；注册 7 个 `migration.reference.v1` 资产（assetId/locator `legacy/<rel>`/fingerprint 源 sha/格式/标题，内容存储 `storageMode=reference`），`logEntryCount=8`（project.init+7）；报告 `verification` 记录源文件 12/载荷 9/项 11/分类/字节总数/载荷字节/注册载荷字节/源摘要前后一致/记录本页 4/每页条目 `[2,2,1,1]`/照片 2（1 存在 1 缺失）/草稿 2 已映射/布局附加 1/同名组 1 独立/默认引用复制 0；报告 `mapping` 完整保留 migratable/needsConfirmation/offline/unsupported/files/objects/notebooks/drafts/layoutInfoAdditions/sameNameGroups/sourceFiles/diff；`rollback` 字段声明原工作区重选/不依赖新工具状态；`verify_target` 重新打开 STORE 验资产 7/内容哈希/日志 8/源不变/重启验 true/无复制载荷；源副本全树字节/散列不变。
- **M02 显式打包复制/默认引用保持**：初始目标无 `workspace/`（默认引用）；`package_copy` 选择同名两张图 → `workspace/` 恰含 2 文件且 SHA-256 与源一致；未选文件不复制；`package-manifest.json` selected 2、counts `{selected:2,copiedThisRun:2,skippedExisting:0,workspaceFiles:2}`；重复同选择 `copiedCount=0`、`skippedExisting=2`，manifest 不变；追加记录本 JSON+照片 → 复制 2、总计 4，workspace 4 文件；`migration-report.json` 不被 package_copy 修改；不支持 `.xyz`、需确认 `.dat`、离线文档、未知路径分别返回 `unsupported_capability/unsupported_file_kind`、`validation_failed/needs_confirmation_required`、`not_found/source_offline_unavailable`、`not_found/legacy_path_not_found`（Schema 合法、workspace/报告不变）；`verify_target` 报告 copiedPayloadCount=4；源不变。
- **M03 重复导入幂等**：再次 `execute()`（在已打包目标上）返回 `newlyRegistered=0/skippedExisting=7/assetCount=7`，报告 idempotency 记录 0/7，`project`/`mapping`/`verification` 与重复前相同，项目资产数 7、日志条目仍 8、资产 ID 不变，无重复/无新日志，已有 `workspace/`/打包清单保留，源不变。
- **M04 失败注入/安全重试**：`after_asset_partial` 返回 PACT `internal_error/reason=injected_failure/recoverable=true/actions=["retry"]`，details stage/newlyRegistered=3/reportWritten=false；目标仅存 3 资产/4 日志、无报告/无 workspace/无暂存残留；重试成功注册剩余 4、跳过 3，最终映射/project/verification 与干净迁移完全一致、日志 8、verify 通过。`before_report` 在 7 资产后失败且无报告；重试 0 新注册/跳过 7、映射一致、日志 8、verify 通过。`package_copy fail_at=mid_copy` 暂存 1 个后失败并清理 staging，目标无 workspace/清单、无 `.mig-stage-*` 残留，重试复制 2 成功。`export_snapshot fail_at=mid_copy` 失败并清理未完成导出目录（目录不存在/无半成品）；源全程不变。
- **M05 重启/导出/恢复演练**：`verify_target` 新开 STORE 重启验 true（资产 7、日志 8、复制载荷 4）。`export_snapshot` 默认不复制载荷：export 目录仅 `export.json`（asset 7、copiedPayloads=[]、reportDigest 与目标报告一致、默认引用）；显式 `copy_paths` 记录本 JSON+照片 → `export/payloads/` 恰含 2 文件且 SHA 与源一致；`restore_from_export` 到全新目录重建 7 资产（内容哈希与导出一致）、只恢复 2 个显式载荷到 `restore/workspace/<rel>`、写 `restored-report.json`；无复制载荷导出恢复后 7 资产、0 载荷、无 workspace；导出目录/原目标/源在恢复后均不变。
- **M06 回退演练**：将目标目录临时移开（模拟没有新项目/新工具状态）后调用 `rollback_drill(source)`：仅只读重选原源副本成功，`mode=reselect_original_workspace`、`requiresNewToolState=false`、`targetRequired=false`、源版本/摘要/文件 12/载荷 9/分类一致、`previewDigest` 等于初始与最终预演摘要；源树字节/散列不变；恢复目标目录后迁移报告仍完整、最终预览与初始一致。
- **C01–C02 能力差异/外部未验**：7 项能力 `supported=3`（只读清点、只读预演/差异、五步迁移默认引用/幂等重试）、`limited_degradation=1`（内部合成 legacy schema 子集）、`unsupported=2`（真实旧版数据库/全部格式；原生入口切换/Windows GUI）、`unverified_external=1`（真实旧版桌面/用户旧库/Windows/macOS 实机）；`legacy-migration-v1` 配置、深拷贝隔离；外部报告 `verified=false`，策略不启动/下载/安装旧版/GUI、不读写真实用户旧库/个人目录/原文档/配置、仅显式合成副本；全部特性 false。

## 未验

真实旧版 LabArchive macOS/Windows 桌面应用、真实用户旧库/个人目录、原生入口切换实机、Windows 宿主、Finder/拖放/GUI、bookmark/security-scoped access、资源分支/xattr、完整 Office/Prism 旧二进制、跨进程并发写者/磁盘满/断电硬件、PLAN 26–30 性能门槛；本卡未下载/安装/启动任何外部桌面程序，未读取/修改真实用户数据/旧库/配置；`image`/`demo02` 等回归复用仓库隔离 `构建/imagej/` headless 资产并关闭 helper。
