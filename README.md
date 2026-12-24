# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.6

面向生物医学与理工科研日常的**纯粹桌面数据测量、统计与发表级作图工具**（macOS 原生桌面端，离线本地优先）：聚焦 **`① 图像定量`（官方 `NIH ImageJ 1.54p`）⇄ `② 数据与作图`（`SciPy / statsmodels` + `GraphPad Prism 9` 级绘图工作台）**，辅以顶栏一键滑出的**双通道云同步**与 **GitHub 自动更新**。

> **版本里程碑**：
> - **`v0.6`（`0.6.3`，构建号 `42`，首个附带可直接下载 macOS 安装包的 GitHub Release）**：纯粹测量与作图工具大瘦身（移除冗余论文对照与归档标签，云同步优雅收进顶栏滑出抽屉）+ Prism 全链路深度修复与科研级完全体（列联表卡方/Fisher、正态性与方差齐性智能体检、Welch 与标准 Type III Sum 编码非平衡双因素方差分析、4PL 95% 置信带与 IC50 区间、Mean+SD+N 汇总直录、右栏 4 页签瘦身、多图拼版首屏预览与 Equalize 统一字号缩放）+ **GitHub Releases 一键自动更新**（系统代理兼容、SHA-256 防篡改、旧版自动备份与原子替换重启）。
> - **`v0.5`（`0.5.2`，构建号 `38`）**：双通道云同步引擎（本地云盘同步目录适配 + 纯标准库 WebDAV 钥匙串直连）+ 全链路易用性打磨。
> - **`v0.4`（`0.4.4`，构建号 `35`）**：100% 权威开源科学引擎零自写算法（`NIH ImageJ 1.54p` + `SciPy / statsmodels / scikit-posthocs / NumPy`）+ GraphPad Prism 9 深度作图工作台 + 全文件系统导出加固 + 微笑档案烧瓶 Mac 应用图标。
> - **`v0.2`（`0.2.0`，构建号 `26`）**：全软件 42+ 项核心操作 `< 30 ms` 极速引擎 + 波峰法主图大方框 + 画布直操。
> - **`v0.1`（`0.1.0`，构建号 `22`）**：首个正式发布基线。

## v0.6 核心升级亮点

1. **纯粹双核聚焦 + 顶栏滑出云同步（`v0.6.0`）**
   - 顶栏仅保留 **`① 图像定量 ⇄ ② 数据与作图`** 两大核心区，彻底移除桌面端冗余的「论文对照」「文献与归档」标签与警示噪音，长项目名完整呈现，静默绿点「已自动保存」。
   - 双通道云同步（系统云盘同步目录适配 + 纯标准库 RFC 4918 WebDAV 钥匙串直连）优雅收进顶栏 **`☁️ 云同步`** 毛玻璃右侧滑出抽屉，随用随开、不占主视觉。
2. **Prism 全链路 P0 根治（`v0.6.1`）**
   - 根治前后配对图（Before-After）与 XY 剂量曲线首组全白隐身、负值柱子误差棒/星号/`y=0` 轴错画、断轴区间数据静默压扁（新增醒目告警与标准 `<clipPath>` 裁切）、对数轴整数幂次刻度（`0.1 / 1 / 10 / 100`）、45°/90° 长标签防裁切、柱顶直标默认仅相对对照组、7 层覆写全图型生效、SVG 标准 `xmlns` 保留、禁止静默导出无字空壳 PDF。
   - 消灭页脚陈旧 P 值、统计表头/数字精确右对齐并补齐效应量与中文方法名、开放分组表行标题双击改名（如 `0h–24h`）并打通双因素事后显著性括号、后端支持科学计数法输入、8 组×50 重复大表绑定 Tukey 改格由 **550 ms 降至 ~16 ms**（与 SciPy 对拍误差 `4.44e-16`）。
3. **Prism 科研统计与排版完全体（`v0.6.2`）**
   - **权威科研统计全覆盖（100% SciPy / statsmodels，零自写公式）**：新增 **列联表（Contingency）+ 卡方/Fisher 精确检验**（含 OR 与 95%CI、Cramér's V、小期望频数提醒）、**Shapiro-Wilk 正态性 + Levene 方差齐性智能体检卡**、**Welch 单因素方差分析**、**标准 `C(row, Sum)*C(col, Sum)` Type III 正交编码非平衡双因素方差分析**、**单侧/双侧切换**、**配对缺值自动跳过容错**；
   - **4PL 剂量反应曲线专业化**：完整报告 `IC50 / logIC50 / HillSlope / Top / Bottom` 的 SE 与 95% 置信区间、参数约束开关、`X=0` 空白孔容错，以及图上半透明 **95% 置信带** 与 `IC50 / R²` 摘要；
   - **顺手度与拼版大升级**：新增 **`Mean + SD + N` 汇总直录模式**与表头拖拽调列序；右侧样式栏重构为 **4 组顶部分段页签**（1280×800 笔记本屏零截断、告别 4 屏滚动）；多图拼版改为**首屏置顶实时成品大图预览 + 一键统一子图缩放与字号（Equalize）+ 角标字体同步 + 新图防重名**；修补 `HostApp.swift` PDF 导出 1pt 精度。
4. **GitHub Releases 一键自动更新（`v0.6.3`）**
   - 启动后台静默查新版（断网零报错打扰），发现新版顶栏亮起柔和红点胶囊，点开毛玻璃「软件更新」抽屉可安全查看更新日志、一键实时进度下载（走 macOS 原生 `URLSession` 自动兼容系统代理）、强制核对 `SHA256SUMS.txt` 防篡改指纹与 Zip Slip 安全扫描、自动备份当前旧版并脱钩原子替换重启。

## 下载安装与本地构建（macOS）

- **直接下载使用**：前往本仓库 [Releases 页面](https://github.com/fengtong2001-ui/LabArchive-Workstation/releases/latest) 下载 `LabArchive-Workstation-v0.6-macOS.zip`，解压后直接运行 `实验档案工作站.app`（以后有新版可在软件右上角「更新」一键自动升级）。
- **本地从源码构建与验证**：需 macOS（Xcode Command Line Tools / `swiftc`、系统 `python3` 及科学计算库 `numpy` / `scipy` / `statsmodels` / `scikit-posthocs`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、看板、更新引擎、Prism 科研统计、云同步与权威引擎检查
python3 tools/arch/check_deps.py
python3 docs/workstation/check.py
PYTHONPATH=. python3 tests/mac_app/updater_checks.py
PYTHONPATH=. python3 tests/mac_app/prism_v062_checks.py
PYTHONPATH=. python3 tests/mac_app/prism_p0_checks.py
PYTHONPATH=. python3 tests/mac_app/cloud_sync_checks.py
PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js tests/mac_app/edge_v063_updater_verify.js
```

## 文档与验证证据

- [正式 v0.6 收官与 GitHub 自动更新证据（0.6.3 构建 42）](docs/workstation/evidence/V0.6.3-GITHUB-AUTO-UPDATE/README.md)（7,047 项 Python 断言、144 项真无头 Edge 端到端实测、42/42 性能红线、7/7 自动更新离线回环安全校验、9/9 科研统计与 10/10 P0 专项、双机 WebDAV、ImageJ 1.54p & SciPy 权威对拍、隔离 `NSPasteboard` 双通道、362 项受保护基线零变动）
- [v0.6.2 Prism 科研级升级](docs/workstation/evidence/V0.6.2-PRISM-SCI-UPGRADE/README.md) · [v0.6.1 Prism 硬伤全清零](docs/workstation/evidence/V0.6.1-PRISM-FIX/README.md) · [v0.6.0 纯粹测量与作图大瘦身](docs/workstation/evidence/V0.6.0-PURE-MEASUREMENT-STUDIO/README.md)
- [v0.5 证据](docs/workstation/evidence/V0.5.2-BLIND-POLISH/README.md) · [v0.4 证据](docs/workstation/evidence/V0.4.4-APP-ICON/README.md) · [v0.2 证据](docs/workstation/evidence/V0.2.0-DIRECT-UX/README.md) · [v0.1 首发证据](docs/workstation/evidence/V0.1-RELEASE/README.md)
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
