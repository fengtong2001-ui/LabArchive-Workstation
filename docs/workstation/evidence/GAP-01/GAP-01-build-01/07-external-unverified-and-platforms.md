# GAP-01 外部未验与平台差距登记（07-external-unverified-and-platforms）

> 外部桌面软件与平台实机未验均计入分母计 0；本卡未下载/安装/启动任何 GUI/Office/外部桌面程序，未读取/写入真实用户数据/库/工程/配置。

## 平台差距

| 平台 | 实机/宿主证据 | 条目 | 总权重 | 通过 | 得分 | 状态分布 |
|---|---|---:|---:|---:|---:|---|
| macos-arm64 | 现有 macOS arm64 宿主上运行无头/纯标准库断言；真实桌面软件/GUI 未启动未验。 | 104 | 338 | 33 | 161 | passed_within_documented_scope=33, partial=20, not_implemented=50, unverified=1 |
| windows-x64 | 无 Windows 实机/宿主；WIN-01 TODO；不下载/安装 Windows VM。 | 104 | 338 | 0 | 0 | unverified=104 |

Windows 阻塞/前置：

- WIN-01 Windows 宿主与实机 TODO
- 当前环境仅 macOS arm64，无 Windows 实机
- 不下载/安装 Windows VM 或外部依赖
- Win 任务状态：TODO；证据：`docs/workstation/tasks.json`、`docs/workstation/PLAN.md`

## 外部桌面软件未验（全部 verified=false）

| 模块 | 配置 | 外部软件/环境 | 状态 | 说明与所需验证条件 | 证据 |
|---|---|---|---|---|---|
| MOD-A | Excel | Microsoft Excel | unverified | 内部无头表格模型/有限 xlsx 子集；真实 Excel GUI、公式引擎互操作与重开未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-A/MOD-A-build-01/09-final-check.txt`、`docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md` |
| MOD-B | WPS | WPS Office 12.1.25205 (文字/表格/演示) | unverified | 配置适配器显式 verified=false；三组件 *.external.reopen 返回 unsupported_capability，未启动 WPS。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `adapters/wps_config/README.md`、`docs/workstation/evidence/MOD-B/MOD-B-build-01/07-external-wps-reopen-unverified.json` |
| MOD-C | Prism | GraphPad Prism | unverified | 仅内部无头统计模型与独立基准对照；真实 Prism GUI/图形/结果面板与重开未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-C/MOD-C-build-01/08-ref01-baseline-compare.txt`、`docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md` |
| MOD-D | ImageJ | ImageJ 1.53 desktop / ImageJ1 1.54p helper | unverified | ImageJ1 1.54p headless helper 已运行；真实 ImageJ.app 1.53 GUI/桌面打开未启动未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-D/MOD-D-build-01/ADR-03-image-engine.md`、`docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md` |
| MOD-D | Fiji | Fiji (ImageJ distribution) | unverified | Fiji 未安装/未启动；仅内部 fiji 配置档共享 ImageJ1 helper，非 Fiji 应用/插件环境验收。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md`、`editors/image/README.md` |
| MOD-E | Origin | Origin / OriginPro | unverified | 真实 Origin 桌面/原生 .opj/.opju/导出未验；未下载/安装/启动。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-E/MOD-E-build-01/07-external-unverified.json`、`docs/workstation/evidence/MOD-E/MOD-E-build-01/ADR-08-plots-linear-fit.md` |
| MOD-F | Word | Microsoft Word / WPS Writer | unverified | DOCX 仅内部 OOXML 子集与静态 PNG/文本降级；真实 Word/WPS 重开与复杂域未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `adapters/doc_formats/README.md`、`docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md` |
| MOD-G | PowerPoint | Microsoft PowerPoint / WPS Presentation | unverified | PPTX 仅内部 OOXML 子集；真实 PowerPoint/WPS 重开、渲染、放映与动画未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `adapters/slide_formats/README.md`、`docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md` |
| MOD-H | FlowJo | FlowJo | unverified | 真实 FlowJo 桌面/原生 .wsp/完整 FCS 未验；仅合成 flowjo.workspace.v1 与 FCS 只读子集。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-H/MOD-H-build-01/07-external-unverified.json`、`docs/workstation/evidence/MOD-H/MOD-H-build-01/ADR-09-flow-events-workspace.md` |
| MOD-I | SPSS | IBM SPSS Statistics | unverified | 真实 SPSS 桌面/SAV/ZSAV/SPV/输出查看器未验；未下载/安装/启动。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-I/MOD-I-build-01/07-external-unverified.json`、`docs/workstation/evidence/MOD-I/MOD-I-build-01/ADR-10-spss-statistics-workspace.md` |
| MOD-J | EndNote | EndNote | unverified | 真实 EndNote 桌面/原生 .enl/.enlp/.sqlite/Word 插件域/PDF 批注/同步未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-J/MOD-J-build-01/07-external-unverified.json`、`editors/references/README.md` |
| MOD-J | Zotero | Zotero | unverified | 真实 Zotero 桌面/zotero.sqlite/storage/Word 插件域/PDF 批注/同步未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-J/MOD-J-build-01/07-external-unverified.json`、`editors/references/README.md` |
| MOD-K | Illustrator | Adobe Illustrator | unverified | 真实 Illustrator 桌面/原生 .ai/.ait/.pdf/可编辑图层未验；未下载/安装/启动。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MOD-K/MOD-K-build-01/07-external-unverified.json`、`editors/vector/README.md` |
| MIG-01 | LabArchive legacy | 旧版 LabArchive macOS/Windows 桌面应用与真实旧库 | unverified | 仅内部合成 labarchive.legacy.workspace.v1 子集；真实旧版应用、真实用户旧库/原文档/原生入口切换未验。（主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。） | `docs/workstation/evidence/MIG-01/MIG-01-build-01/ADR-13-legacy-migration.md`、`docs/workstation/evidence/MIG-01/MIG-01-build-01/README.md` |

## 全局未验/发布门槛差距

| ID | 范围 | 状态 | 说明 | 证据 |
|---|---|---|---|---|
| GAP-PLATFORM-WINDOWS | Windows x64 全部 13 配置 / 104 条 | unverified | 当前仅 macOS arm64 宿主且不下载/安装 Windows VM；WIN-01（Windows 宿主与实机）为 TODO，全部 Windows 条目按未验计 0，纯标准库跨平台断言不能替代实机证据。 | `docs/workstation/tasks.json`、`docs/workstation/PLAN.md`、`docs/workstation/evidence/MIG-01/MIG-01-build-01/09-final-check.txt` |
| GAP-UI-GUI-IME | 全部 13 配置 | unverified | 真实 GUI 窗口、菜单/工具栏、系统输入法候选、剪贴板、拖放、焦点/快捷键分发、三档窗口截图与操作录屏均未验；各模块仅无头状态机/模型与合成断言。 | `docs/workstation/PLAN.md`、`tests/m1/README.md` |
| GAP-REAL-DESKTOP-REOPEN | 全部 13 配置 | unverified | 真实 Excel/WPS/Prism/ImageJ/Fiji/Origin/Word/PowerPoint/FlowJo/SPSS/EndNote/Zotero/Illustrator 桌面软件重开、渲染、打印/PDF 导出与插件/宏均未验；未启动任何外部桌面软件。 | `docs/workstation/PLAN.md`、`docs/workstation/evidence/MIG-01/MIG-01-build-01/README.md` |
| GAP-NATIVE-FORMATS | 全部 13 配置 | unverified | 原生格式保真往返（.xlsx 完整部件、.docx 复杂域/修订、.pptx 母版/动画/媒体、.pzf/.pzfx、.opj/.opju、.wsp、.sav/.zsav/.spv、.enl/.sqlite、.ai/.ait 等）未验/多数显式 unsupported；仅内部有限 OOXML/PNG/JSON/文本子集。 | `docs/workstation/PLAN.md`、`docs/workstation/evidence/GAP-01/GAP-01-build-01/00-pre-state.json` |
| GAP-PERF-CONCURRENCY-RECOVERY | PLAN 第 27 节 T01–T06 性能与稳定性 | unverified | 交互 P95、联动 P95、大文件导入取消、200 次循环项目内存、10 万行/100 MB 规模、跨进程并发、磁盘满/断电/三处终止进程全量性能与稳定性门槛（PLAN 26–30）未验；仅有 T04 子集与模块级故障注入。 | `docs/workstation/PLAN.md`、`tests/m1/README.md` |

- 本卡未下载/安装任何依赖或外部桌面软件，未启动 GUI/Office/专业软件，未读取真实用户数据/库/工程/配置，未提交/推送。
