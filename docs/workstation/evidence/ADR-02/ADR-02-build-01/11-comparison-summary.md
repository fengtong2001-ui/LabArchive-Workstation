# ADR-02 比较摘要（有限降级）

日期　2026-12-16　任务　ADR-02 办公引擎比较（工单 ADR-02-build-01）　负责人　叮咚鸡 DeepSeek V4.1 Flash 1214
完整决策见 `experiments/ADR-02/ADR-02-DECISION.md`。本文件只给复核者一页结论。

## 同一组三件套夹具

`fixtures/复制预览.xlsx`（20c91d26…a2c114，13 ZIP 部件，1 图，A2 文本 `0007`，B2 `=18+95`）、`fixtures/复制预览.docx`（71fea1a1…5d78b，18 部件，3 段，1 图）、`fixtures/复制预览.pptx`（404febf3…1d957，41 部件，演示顺序 2 页：第乙页+2 图、第甲页）。原件只读，测试只操作临时副本。

## 两条实测路线

| 维度 | 路线 A：Univer 开源 Node 无头 1.0.4 | 路线 B：openpyxl 3.1.5 + python-docx 1.2.0 + python-pptx 1.0.2 |
|---|---|---|
| 测试结果 | 16 PASS / 0 FAIL（均为有限范围/预期阻塞断言） | 46 PASS / 0 FAIL |
| xlsx | 仅内存快照：选择/公式（B2=113、C2=编号）/改写/undo/redo/快照重开通过；**原生 xlsx 导入导出 BLOCKED** | 选择/读写/候选校验/提交/重开/undo 精确还原/冲突拒绝全通过；限制：保存后公式缓存值丢失、不重算 |
| docx | **编辑 BLOCKED**（缺 `engine-render.render-manager.service`）；原生导入导出 BLOCKED | 全通过；仅 `word/document.xml` 变化（18 部件无增删） |
| pptx | **无 Node 预置/未安装（UNSUPPORTED）**；原生导入导出 BLOCKED | 全通过；5 个 slide/rels 部件重写（41 部件无增删） |
| 回退 | 仅内存 undo/redo 与 JSON 快照 | 草稿隔离 + 候选回读 + 部件检查 + 备份 + 原子替换 + undo 逐字节还原 + 外部改写拒绝 |
| 依赖/体积 | 81 npm 包，node_modules 103.73 MiB（du 128,172 KiB） | 10 Python 分发（8 运行锁包），venv 44.27 MiB（du 48,304 KiB） |
| 峰值 RSS | 155.41 MiB（末次 rss，单次） | 88.53 MiB（ru_maxrss，单次） |
| 许可 | 核心 Apache-2.0 等全宽松；**三件套 OOXML 需商业 Pro**（锁定树 25 包 `Univer Office SDK Licensing`，无密钥） | MIT/BSD/MIT-CMU/PSF-2.0 全宽松；可分发 |
| 准入 | 不通过（三件套） | **通过（明确有限降级）** |

## 未实测的待批准候选

- **LibreOffice headless 26.8.3（MPL-2.0）**：TDF 官方 macOS aarch64 dmg HTTP Content-Length 300,731,117 B（约 286.8 MiB），安装预计 >1 GB；本卡未下载、未安装、未试跑，待主人/肥鱼批准后补测。
- **ONLYOFFICE**：DesktopEditors v10.0.0 arm dmg 324.4 MB，AGPL-3.0；Docs Community 需 Docker/服务（本机无 Docker）；需批准 + 法务。
- **WPS Office 12.1.25205（已装 1.4 GB，专有）与 Apple iWork 14.4（已装约 1.4 GB，专有）**：GUI-only，硬边界禁止启动，未发现可用无头入口，排除。
- **Univer Pro exchange-node 1.6.3**：仅元数据估算 107 包/456.5 MiB（全平台），商业许可，未安装。

## 结论

**选定路线 B（轻量 OOXML 适配器）作为明确的有限降级**；不选 Univer 开源作为三件套引擎；LibreOffice headless 留作获批后的完整引擎升级/对照。路线 B 无排版渲染、无公式重算、无 UI，不构成完整还原或发布放行。独立复核请按 `experiments/ADR-02/README.md` 命令在新目录重跑并核对本目录证据。
