# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.1

面向科研实验日常的一体化桌面工作站（macOS 原生桌面端，离线本地运行）：在同一工作区内打通 **WB 图像定量 → 数据表格与统计绘图 → 论文动态字段对照 → 文献与档案归档**。

> **版本说明**：本仓库 **`v0.1`（`0.1.0`，构建号 `22`）** 为首个正式发布版本；此前所有早期迭代与方案探索均视为前期构思与历史设计记录。

## v0.1 核心能力

1. **Western Blot 一页式实验记录本与 ImageJ 金标准定量**
   - **科研金标准算法**：默认采用「逐道等宽矩形框 + 上下局部环带扣背景」，保留 16-bit 原始动态范围与过曝预警，与内置 ImageJ1 1.54p 逐像素对拍误差 `0.0`；支持一键切换旧版波峰切分法。
   - **跨条带内参配对与多靶共用**：单膜单蛋白、一膜多目的蛋白共用内参或磷酸化÷总蛋白配对，支持单孔 Marker 标记忽略与自动顺排、对照组归 1 与原始净灰度双行透明展示。
   - **极简直觉画布交互**：默认 0 框起手，一拉定全图框大小、单击盖章加下一个同大小框、8 方向边角手柄全图同步缩放、右键直接拖动画布、右键短点弹出二级菜单；只放大图片本体、框线/标签/小叉恒定细巧；旋转前台 0ms 即时预览、后台 ~45ms；删/加/移/改/清框 0ms 乐观更新、后台 <5ms。
2. **类 Prism 数据统计与科研绘图工作台**
   - **Excel 手感数据表**：连续矩形选区、单击选中/双击编辑、全套方向键/Tab/Enter/Delete、双向 TSV `⌘C/⌘X/⌘V` 自动扩行列、填充柄、撤销重做、选区计数/均值/求和与右键菜单。
   - **0ms 实时样式精修与出版级导出**：5 套期刊配色 + 自定义配色、锚定式科研取色器、双击原地改标题、柱/散点/误差线/字号 0ms 实时预览。
   - **唯一「导出 ▾」菜单与白纸右键菜单（支持 `⌘⇧C`）**：
     - **剪贴板真矢量（贴 Adobe Illustrator / Keynote 可解散编组二次编辑）**：原生 `NSPasteboard` 依次写入 `com.adobe.pdf` + `public.svg-image` + 300/600 DPI `public.png` 兜底；
     - **剪贴板高清位图（贴 PowerPoint / Word 字体零偏移）**：写入 300/600 DPI `public.png` + `public.tiff`；
     - **文件导出**：SVG / 矢量 PDF / 300 或 600 DPI PNG 落项目 `exports/` 并可访达定位。
3. **论文动态对照与科研档案归档**
   - 修改数据表单元格后，图表与正文中的动态统计字段同步刷新，冻结快照保持原样；支持原件保护、原子事务写盘、项目级隔离与离线本地运行。

## 本地构建与运行（macOS）

要求：macOS（含 Xcode Command Line Tools / `swiftc` 与系统 `python3`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物默认生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、看板与自动化校验
python3 tools/arch/check_deps.py
python3 docs/workstation/check.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js
```

## 文档与验证证据

- [正式 v0.1 复核与发布证据](docs/workstation/evidence/V0.1-RELEASE/README.md)（5,273 项 Python 断言、30 项无头浏览器端到端校验、隔离 `NSPasteboard` 双通道核验与全操作响应时限门禁）
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
- [早期 UI 方案与历史设计归档](docs/workstation/ui/README.md)（前期构思归档）
