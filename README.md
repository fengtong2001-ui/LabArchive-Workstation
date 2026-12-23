# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.5

面向科研实验日常的一体化桌面工作站（macOS 原生桌面端，离线本地运行）：在同一工作区内打通 **WB/划痕/Transwell/IF-IHC 图像定量 → 数据表格与 Prism 9 级科研绘图 → 论文动态字段对照 → 安全归档与双通道云同步**。

> **版本里程碑**：
> - **`v0.5`（`0.5.2`，构建号 `38`）**：双通道云同步引擎（本地云盘同步目录适配 + 纯标准库 WebDAV 直连与 macOS 钥匙串隔离 + 三路冲突保双副本）+ 全链路新手易用性大打磨（按模式隔离选图、WB 下一步就地更新零重复、中文分析目录与汇总表、第 2/3 步 P 值来源严格对齐、划痕左图右参同屏、全面去工程黑话）。
> - **`v0.4`（`0.4.4`，构建号 `35`）**：100% 权威科学开源引擎零自写算法（`NIH ImageJ 1.54p` + `SciPy / statsmodels / scikit-posthocs / NumPy`）+ GraphPad Prism 9 深度 1:1 作图工作台 + 全文件系统导出加固 + 全新微笑档案烧瓶 Mac 应用图标。
> - **`v0.2`（`0.2.0`，构建号 `26`）**：全软件 42+ 项核心操作 `< 30 ms` 极速引擎 + 波峰法主图大方框 + 画布直操。
> - **`v0.1`（`0.1.0`，构建号 `22`）**：首个正式发布基线。

## v0.5 核心能力与升级

1. **双通道科研数据云同步（离线优先、零丢数据）**
   - **通道 1 · 系统云盘同步目录深度适配**：自动识别本机 `iCloud Drive`、`Google Drive`、`OneDrive`、`Dropbox`、坚果云与国内网盘本地同步目录；支持一键「复制到云盘」（逐文件 SHA-256 核对、**完整保留本地原件做备份**），自动扫描网盘冲突副本与 macOS `.icloud` 云端占位文件并支持按需拉取；顶栏常驻低调位置徽标直达同步面板。
   - **通道 2 · 纯标准库 RFC 4918 WebDAV 通用直连**：零新增第三方依赖，直连坚果云、实验室群晖/威联通 NAS、Nextcloud 与 Alist 等标准服务；强制 HTTPS（仅允许本机/私网局域网 HTTP 并明示提醒）；**密码经 macOS `Security.framework` 直存本机钥匙串，绝不写入项目目录或日志**；支持先预览再同步（双向 / 仅上传 / 仅拉取），三路冲突自动保留本地原件与 `.remote-<时间戳>` 远端副本，绝不悄悄覆盖实验数据。
2. **全链路新手友好与信息透明升级（经外部盲测 + 2 名低思考新手盲走复验）**
   - **图像模式严格隔离 & 左图右参同屏**：WB / 划痕 / Transwell / IF-IHC 各自独立记忆图像（切模式绝不悄悄带入 WB 图）；非 WB 模式升级宽屏左图右参同屏布局、工具栏与识别方式双向联动、放大 8 方向 ROI 热区手柄（`≥18×18 px`）配撤销/重置与模式专属实时指标。
   - **WB → Prism 透明就地更新（零重复造表）**：底栏按钮按实际状态直白显示「生成表和图并进入 / 进入数据与统计 / 更新已有表图并进入」，默认就地更新既有表图（另留「另存为新表」可选）。
   - **中文统计目录、分析汇总表与论文 P 值严格对齐**：左侧目录显示中文分析名 + 数据源与时间副标题 + 实时筛选框 + 安全删除确认；分析汇总表全汉化并带真实组名，P 值统一 4 位小数，极小非零方差以科学计数精准呈现（不再误显 `0`）；第 3 步论文页顶部提供「当前绑定统计来源」下拉与绿色同步状态条，一眼核对与第 2 步严格一致的 P 值，DOCX 细分三类空态并支持直接导入/新建草稿。
   - **全面去除工程黑话**：第 3 步锁定值按钮改为「将锁定值更新为最新 P 值」，第 4 步三步归档以通俗步骤条明示状态、前置条件与预期改动，Toast 移至右上防遮挡按钮。
3. **完整继承 v0.4 全部硬核底座**
   - **100% 权威引擎零自写算法**：图像测量全走官方 `NIH ImageJ 1.54p`（`ImageJHelperV2`），统计与小提琴图 KDE 全走 `SciPy 1.13.1 / statsmodels 0.14.6 / scikit-posthocs 0.19.0 / NumPy 2.0.2`；
   - **GraphPad Prism 9 1:1 作图工作台**：7 层视觉解耦、默认对照组白柱黑框 + 一键「SCI 黑白发表（Prism）」质感、柱顶无括号直标 `*`、两段断轴/对数轴/45° 倾斜、11 套本机字体跨软件（AI/PPT/Word）无损携带；
   - **全文件系统安全导出 & 全新 Mac 图标**：移除 `os.link` 改独占写入兼容各类盘符/同步盘，内置 Apple HIG 连续超椭圆 `AppIcon.icns`。

## 本地构建与验证（macOS）

要求：macOS（含 Xcode Command Line Tools / `swiftc`、系统 `python3` 及科学计算库 `numpy` / `scipy` / `statsmodels` / `scikit-posthocs`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物默认生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、看板、云同步、导出与权威引擎检查
python3 tools/arch/check_deps.py
python3 docs/workstation/check.py
PYTHONPATH=. python3 tests/mac_app/cloud_sync_checks.py
PYTHONPATH=. python3 tests/mac_app/export_fix_checks.py
PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js
```

## 文档与验证证据

- [正式 v0.5 收口与盲测打磨证据](docs/workstation/evidence/V0.5.2-BLIND-POLISH/README.md)（6,985 项 Python 断言、115 项真无头 Edge 端到端实测、42/42 性能红线、双机回环 WebDAV 专项、5/5 导出专项、ImageJ 1.54p & SciPy 权威核验、隔离 `NSPasteboard` 双通道核验、362 项受保护基线零变动）
- [v0.5.1 4P1+5P2 易用性打磨](docs/workstation/evidence/V0.5.1-UX-CLARITY/README.md) · [v0.5.0 双通道云同步](docs/workstation/evidence/V0.5.0-CLOUD-SYNC/README.md)
- [正式 v0.4 证据](docs/workstation/evidence/V0.4.4-APP-ICON/README.md) · [v0.2 证据](docs/workstation/evidence/V0.2.0-DIRECT-UX/README.md) · [v0.1 首发证据](docs/workstation/evidence/V0.1-RELEASE/README.md)
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
