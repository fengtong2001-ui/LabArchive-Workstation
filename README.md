# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.8

面向生物医学与理工科研日常的**按实验类型专精划分的桌面数据测量、统计与发表级作图工作站**（macOS 原生桌面端，离线本地优先）：打开项目即进入**实验大厅（Experiment Hub）**，涵盖 **Western Blot / 细胞划痕 / Transwell / IF-IHC（官方 `NIH ImageJ 1.54p`）** + **CCK-8 多时间点 Excel 工作台与通用多源表格导入（`openpyxl + NumPy / SciPy`）** ⇄ **Prism 科研统计与多图拼版中心**，辅以顶栏一键滑出的**双通道云同步**与 **GitHub 自动更新**。

> **版本里程碑**：
> - **`v0.8`（`0.8.2`，构建号 `52`，正式发布 macOS 安装包）**：**项目内实验大厅**（按实验类型专精分流，亮/暗双主题）+ **CCK-8 多文件 / 多时间点 Excel 专精工作台**（支持一次拖入/多选多份 `.xlsx/.csv/.tsv` 与多工作表，兼容真实酶标仪 `<dimension ref="A1"/>` 与复合时间文件名，8×12 96 孔板排板自动复用全部时间点、独立扣空白孔、支持分组折线图 / 柱状图 / 4PL IC50）+ **全站多源 Excel/CSV 批量合并导入** + **高分辨率大图 ImageJ1 引擎加固**（1GB 动态堆 + 5 分钟空闲休眠 + 64MB 像素预算缓存 + ROI 裁剪零副本分水岭 + 临时文件零膨胀通道直传 + 48-bit 压缩 TIFF / 32-bit Float TIFF 兼容 + OOM 自动重启恢复，实测 20MP 及 8×56MB 48-bit 显微镜大图零溢出秒过）+ **Transwell「结晶紫面积 %」官方 NIH ImageJ1 HSB 颜色阈值模式** + **全站深度界面瘦身与 4 波打磨**（图像定量大画布、WB 滚动球扣背景与 `⌘V` 贴图、划痕 0px 掩膜对齐、图内图例自由拖拽、全站 17 个二级菜单零溢出、原生深色画布、透明底 SVG/PNG/PDF 导出、论文统计描述与课题组跨项目模板）。
> - **`v0.6`（`0.6.3`，构建号 `42`）**：纯粹测量与作图工具大瘦身 + Prism 科研统计完全体 + **GitHub Releases 一键自动更新**。
> - **`v0.5`（`0.5.2`，构建号 `38`）**：双通道云同步引擎（本地云盘同步目录适配 + 纯标准库 WebDAV 钥匙串直连）+ 全链路易用性打磨。
> - **`v0.4`（`0.4.4`，构建号 `35`）**：100% 权威开源科学引擎零自写算法（`NIH ImageJ 1.54p` + `SciPy / statsmodels / scikit-posthocs / NumPy`）+ GraphPad Prism 9 深度作图工作台 + 微笑档案烧瓶 Mac 应用图标。
> - **`v0.2`（`0.2.0`，构建号 `26`）**：全软件 42+ 项核心操作 `< 30 ms` 极速引擎 + 画布直操。
> - **`v0.1`（`0.1.0`，构建号 `22`）**：首个正式发布基线。

## v0.8 核心升级亮点

1. **按实验划分的「实验大厅」与专注工作台（`v0.8.0`）**
   - 打开项目即进入清爽的**实验大厅**（亮/暗双主题）：清晰划分为「图像定量专精实验（WB / 划痕 / Transwell / IF-IHC）」「酶标仪与表格实验（CCK-8 / 通用多源 Excel 导入）」「项目汇总与出图中心（Prism 工作台）」，顶栏随时一键切回大厅。
2. **CCK-8 多时间点 Excel 专精工作台 + 全站多数据源兼容（`v0.8.0` / `v0.8.2`）**
   - 原生 macOS 多选与窗口拖放一次导入多份 `.xlsx / .csv / .tsv`（如 `24h / 48h / 72h`）及多工作表；自动兼容真实酶标仪 `<dimension ref="A1"/>` 与复合时间文件名（如 `（24h）1.5h`），智能排序时间点。
   - 彩色 8×12 交互式 96 孔板排板默认自动套用到全部时间点板，各板独立扣除空白孔 OD，严格走 `openpyxl + NumPy / SciPy` 计算细胞活力 %、多时间点增殖（支持**分组折线图 Mean ± SD** 与分组柱状图）及 4PL IC50 药敏曲线，一键直出 Prism 统计与顶刊图。
   - Prism 中心与图像记录区同步内置「通用多文件 Excel / CSV 批量导入」，支持按时间点/批次合并、纵向追加合并或每文件分表导入。
3. **高分辨率显微镜大图 0 溢出加固 + Transwell 结晶紫 HSB 面积模式（`v0.8.1` / `v0.8.2`）**
   - ImageJ1 1.54p 引擎升级 1GB 堆上限（5 分钟空闲自动休眠归还内存）、64MB 像素预算 LRU 缓存、ROI 裁剪零副本分水岭、大图通道临时文件零膨胀直传、32-bit 浮点 TIFF / 48-bit Deflate 压缩 TIFF 全面兼容与 OOM 自动重启恢复，轻松应对 2,000 万像素及连续多张 56MB 显微镜原图。
   - Transwell 同时支持 **「单细胞计数（固定明场深色细胞默认极性，防反选背景）」** 与 **「结晶紫阳性面积占比 %（官方 ImageJ1 `ColorProcessor.getHSBStack()` + `RankFilters.MEDIAN` 去膜孔 + `ParticleAnalyzer`）」** 双模式，实时紫色掩膜叠加并一键送入 Prism。
4. **全链路界面大瘦身、视觉打磨与顺手度跃升（`v0.7.0` – `v0.7.6`）**
   - 全局框架压薄至 70px（正文区占比 > 91%），图像定量升级锁定双栏大画布（左图不随屏幕滚动、划痕/荧光掩膜 `0px` 严丝合缝对齐）；WB 记录本支持滚动球扣背景（`BackgroundSubtracter`）、反相 LUT、`⌘V` 直接粘贴剪贴板图片、多条带首屏露出结果表。
   - Prism 工作台全面升级：原生深色科研画布、透明底 SVG/PNG/PDF 导出、画线标尺物理标定（`μm²` / `cells/mm²`）、中英文论文统计描述（Methods & 图注）一键复制、课题组跨项目样式模板、图内图例自由鼠标拖拽与右键重置、「当前组」交互切组下拉、全站 17 个二级浮层菜单零横向溢出。

## 下载安装与本地构建（macOS）

- **直接下载使用**：前往本仓库 [Releases 页面](https://github.com/fengtong2001-ui/LabArchive-Workstation/releases/latest) 下载 `LabArchive-Workstation-v0.8.2-macOS.zip`，解压后直接运行 `实验档案工作站.app`（已安装 `v0.6` 正式版的用户也可在软件右上角「更新」一键自动升级至 `v0.8.2`）。
- **本地从源码构建与验证**：需 macOS（Xcode Command Line Tools / `swiftc`、JDK 21 `javac`、系统 `python3` 及科学计算库 `numpy` / `scipy` / `statsmodels` / `scikit-posthocs` / `openpyxl`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、更新引擎、CCK-8 多源、20MP 大图压测、真实格式对拍与权威引擎检查
python3 tools/arch/check_deps.py
PYTHONPATH=. python3 tests/mac_app/v082_reallab_format_checks.py
PYTHONPATH=. python3 tests/mac_app/v081_imagej_highres_stress_checks.py
PYTHONPATH=. python3 tests/mac_app/v080_cck8_multisource_checks.py
PYTHONPATH=. python3 tests/mac_app/updater_checks.py
PYTHONPATH=. python3 tests/mac_app/cloud_sync_checks.py
PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js hosts/mac/web/cck8.js
```

## 文档与验证证据

- [正式 v0.8 收官与真实格式对拍证据（0.8.2 构建 52）](docs/workstation/evidence/V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY/01-run-tests.txt)（7,092 项 Python 断言、23/23 真实格式与 HSB 面积校验、11/11 20MP 大图压测与 OOM 自恢复、21/21 CCK-8 多源校验、全部无头 Edge 端到端实测、42/42 性能红线、Swift/Java 零警告构建与严格深度签名、架构 0 违规）
- [v0.8.1 高清大图 OOM 修复证据](docs/workstation/evidence/V0.8.1-IMAGEJ-HIGHRES-OOM-FIX/01-run-tests.txt) · [v0.6 正式版证据](docs/workstation/evidence/V0.6.3-GITHUB-AUTO-UPDATE/README.md) · [v0.5 证据](docs/workstation/evidence/V0.5.2-BLIND-POLISH/README.md) · [v0.4 证据](docs/workstation/evidence/V0.4.4-APP-ICON/README.md)
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
