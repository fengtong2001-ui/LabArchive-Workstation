# 实验档案科研工作站（LabArchive Workstation）— 正式版 v0.2

面向科研实验日常的一体化桌面工作站（macOS 原生桌面端，离线本地运行）：在同一工作区内打通 **WB 图像定量 → 数据表格与统计绘图 → 论文动态字段对照 → 文献与档案归档**。

> **版本里程碑**：
> - **`v0.2`（`0.2.0`，构建号 `26`）**：全软件 42+ 项核心操作压进 `< 30 ms` 极速引擎 + 波峰法主图大方框与像素级对齐 + 科研图表所见即所得画布直操 + Excel 表格美颜与图内无缝原位编辑。
> - **`v0.1`（`0.1.0`，构建号 `22`）**：首个正式发布基线（此前所有早期迭代归为前期构思）。

## v0.2 核心能力与升级

1. **Western Blot 一页式实验记录本 & ImageJ 金标准定量**
   - **科研金标准算法**：默认「逐道等宽矩形框 + 上下局部环带扣背景」，保留 16-bit 原始动态范围与过曝预警，与内置 ImageJ1 1.54p 逐像素对拍误差 `0.0`。
   - **波峰切分法全面重造**：主图自带绿色虚线**「波峰测区大方框」**（8 手柄自由缩放至源图边界、右键一键重画与复位），叠加层 `0.03 px` 紧贴图片像素盒、泳道圆点 `0 px` 对齐、旋转自动保线随裁切框平移、支持单击加线 / 拖线 / 双击·顶部×·右键·Delete 删线。
   - **极简交互与零闪极速**：默认开启条带自动定位（仍保持干净 0 框起手，精修抽屉内随时可关）；右键直接拖动画布 + 右键二级菜单；组别胶囊双击/右键原地改名（自动同步对照归 1 与新胶默认组）；旋转离屏预解码零闪烁（8 位 ~23 ms / 16 位 ~27 ms）；删/加/移/改框 0ms 乐观更新（后台 2–3 ms）；WB 同步写表提速 39× 至 16 ms、发送到 Prism 提速 44× 至 29 ms。
2. **类 Prism 科研绘图直操工作台 & Excel 手感数据表**
   - **所见即所得画布直操**（静置与导出 SVG/PDF/PNG/剪贴板零手柄残留）：直接在图上拖柱子边缘改柱宽、拖 X/Y 轴端与角手柄拉伸轴长度（`plotWidth`/`plotHeight`）、上下拖显著性括号（多层自动防重叠）、双击 Y 轴顶刻度原地改上限、右键柱子直接弹窗改色或改名。
   - **真·图内无缝原地文字编辑**：双击主标题、X/Y 轴标题、X 轴组名与 Y 轴上限时自动隐藏底层原字，透明同字号无缝打字（零双影、`Esc` 零残草稿）。
   - **Excel / Apple Numbers 质感数据表**：清爽无衬线与等宽对齐数字（`tabular-nums`）、单框外沿焦点、连续矩形选区、全键盘导航、双向 TSV `⌘C/⌘X/⌘V` 自动扩行列、填充柄、撤销重做、选区汇总与右键菜单。
   - **唯一「导出 ▾」菜单与白纸右键菜单（支持 `⌘⇧C`）**：
     - **剪贴板真矢量（贴 Adobe Illustrator / Keynote 可解散编组二次编辑）**：原生 `NSPasteboard` 依次写入 `com.adobe.pdf` + `public.svg-image` + 300/600 DPI `public.png` 兜底；
     - **剪贴板高清位图（贴 PowerPoint / Word 字体零偏移）**：写入 300/600 DPI `public.png` + `public.tiff`；
     - **文件导出**：SVG / 矢量 PDF / 300 或 600 DPI PNG 独占原子落盘项目 `exports/` 并可访达定位。
3. **论文动态对照、文献归档与全模块性能门禁**
   - 修改数据表单元格后，图表与正文动态统计字段同步刷新，冻结快照保持原样；全软件 4 大模块 42+ 项核心操作均已固化严格响应时限门禁。

## 本地构建与验证（macOS）

要求：macOS（含 Xcode Command Line Tools / `swiftc` 与系统 `python3`）。

```sh
# 1. 构建并签名 macOS 本地桌面应用（产物默认生成在 构建/mac-app/实验档案工作站.app）
bash hosts/mac/build-app.sh

# 2. 运行架构、看板与语法检查
python3 tools/arch/check_deps.py
python3 docs/workstation/check.py
node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js
```

## 文档与验证证据

- [正式 v0.2 验证与复核证据](docs/workstation/evidence/V0.2.0-DIRECT-UX/README.md)（6,474 项 Python 断言、75 项真实无头 Edge 端到端实测、42 项全模块响应时限硬门禁、隔离 `NSPasteboard` 双通道核验与大狗嚼增量盲审 5 项 P1 全清零）
- [v0.1.2 波峰像素级对齐证据](docs/workstation/evidence/V0.1.2-PEAK-ALIGN/README.md) · [v0.1.1 全软件性能普查与提速证据](docs/workstation/evidence/V0.1.1-PERF-PEAK/README.md) · [v0.1 首发证据](docs/workstation/evidence/V0.1-RELEASE/README.md)
- [项目规划书](docs/workstation/PLAN.md) · [开发进度](docs/workstation/STATUS.md) · [任务表](docs/workstation/tasks.json) · [Agent 接手入口](AGENTS.md)
