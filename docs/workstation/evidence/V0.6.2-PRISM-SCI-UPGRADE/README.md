# V0.6.2-PRISM-SCI-UPGRADE（正式版 v0.6.2，构建号 41）

完成 Phase 2/2 科研能力前端升级、右栏 4 页签折叠瘦身、拼版首屏同屏预览与 Equalize、全套回归适配（含协同修复 Phase 1 双因素 Type III ANOVA `Sum` 对比编码）、重打包严格签名 `0.6.2`（构建号 `41`），并产出 6 张纯合成无头 Edge 复验截图。

## 主要改动

1. **列联表（`contingency`）与卡方 / Fisher 精确检验 UI**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 新建数据表升级为 5 卡片网格，新增 `列联表（频数/阳性率）` 与 `汇总直录（Mean + SD + N）`；目录树图标 `χ²` 与换行时间戳展示。
   - 列联表行标题支持双击 / 右键 `rename_row`，非负整数校验清晰反馈；分析页提供检验方法（自动 / Fisher / 卡方）、单双侧 `alternative`、Yates 连续性校正；结果页显示 `P 值`、`方法`、`比值比 OR` 与两行 `95% CI`（不折数）、`Cramér's V` 及小期望频数单次告警条；图表支持 `contingency_bar` 与 `100% 堆叠百分比柱状图`。
2. **科研统计体检卡、Welch ANOVA、单双侧、配对容错与 4PL 置信带**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 新增「数据前提体检（Shapiro-Wilk 正态性 · Levene 方差齐性）」紧凑卡，显示每组正态 P 值、Levene P 值与建议文案；新增 `shapiro_wilk` 结果表与 `welch_anova` 多重校正（Holm / Bonferroni / Šídák）。
   - 定向检验支持双侧 / 单侧 `(>)` / 单侧 `(<)` 切换；配对检验呈现 `完整配对 / 跳过` 与告警；`four_pl` 开放可折叠参数约束上下界与 `4PL 拟合参数与 95% 置信区间` 表（`Bottom / Top / logIC50 / HillSlope / IC50` + `R² / Sy.x / df`），XY 图支持 `95% 置信带` 与 `IC50 / R² 摘要` 开关。
   - 补齐 `dfBetween/dfWithin/k/N/yates`、`OR` 标题与布尔 `是/否` 汉化，去除重复告警条，加宽检验方法下拉框。
3. **汇总直录（`mean_sd_n`）与表头水平拖拽调列序**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 锁定 3 行为 `均值 (Mean) / 标准差 (SD) / 样本量 (N)` 并显示徽章，禁用增删改行入口。
   - 非 X 列头支持水平指针拖拽重排（`≥ 6px` 触发指示线，松手调用 `reorder_groups`，支持 `⌘Z` 撤销并提示中文动作名）。
4. **右栏 4 页签折叠大瘦身**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 图表样式右栏收拢为 4 个粘性页签（`概览` / `柱与点` / `轴与字` / `显著性`），次要选项折入 `<details>`，作用域文案改为无截断的 `仅此组 / 全部组`，配色标签 `SCI 黑白发表 (Prism)` 全量完整显示，1280×800 下 4 页签 `scrollHeight / clientHeight ≤ 1.8`。
5. **多图拼版首屏同屏预览与 Equalize**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 槽位条压缩置于上方，实时 SVG 预览提至首屏（实测 `top=245px`、`width=724px`），新增 `统一子图缩放与字号 (Equalize)` 默认勾选、`拼版字体` 选择器、`bottom-right` 角标位置，并对重名图选项去重区分。
6. **回归与协同修复**（[prism_checks.py](../../../tests/mac_app/prism_checks.py)、[run_tests.py](../../../tests/mac_app/run_tests.py)、[node_ui_harness.js](../../../tests/mac_app/node_ui_harness.js)、[edge_headless_verify.js](../../../tests/mac_app/edge_headless_verify.js)）
   - Phase 1 后端按实测反馈将双因素 Type III ANOVA 改为 `C(row, Sum)*C(col, Sum)` 对比编码（平衡 2×2 恢复 `SS_row=18 / F=9`、`SS_col=50 / F=25`、`交互=2 / F=1`），已完整重打包入 `0.6.2` 构建 `41`。
   - `prism_checks.py` 适配 V0.6.2 配对容错（排除/缺失 1 行保留 2 对有效数据，排除/缺失 2 行触发 `stale` / `至少需要 2 对`）与 4PL `<path data-role="ci-band">` 置信带标签，保留 `unbalanced two_way_anova Type III SS` 验证。
   - `run_tests.py` 串联 `prism_v062_checks.py`；`node_ui_harness.js` 适配 4 页签与 `ps62-fig-slots`；`edge_headless_verify.js` 新增 V0.6.2 校验与 6 张截图，并修复 Edge `stdout` 管道未消费阻塞与 `saveShot` `rAF` + 超时重试（支持 `EDGE_SHOT_PREFIX`）。
   - 版本同步至 `0.6.2` / 构建号 `41`（[app.html](../../../hosts/mac/web/app.html)、[build-app.sh](../../../hosts/mac/build-app.sh)）。

## 6 张纯合成无头 Edge 复验截图

- 列联表与 Fisher 精确检验（OR 两行 CI、单次告警、汉化汇总）：![列联表与 Fisher](screenshots/v062-01-contingency-fisher.png)
- Welch ANOVA 与 Shapiro-Wilk / Levene 前提体检卡：![体检卡与 Welch](screenshots/v062-02-assumptions-welch.png)
- 4PL 剂量响应曲线与 95% 置信带：![4PL 置信带](screenshots/v062-03-4pl-ciband.png)
- Mean + SD + N 汇总直录表（含拖拽列序与撤销验证）：![汇总直录表](screenshots/v062-04-mean-sd-n-table.png)
- 1280×800 右栏 4 页签紧凑布局（`≤1.8×`、零省略号）：![右栏紧凑布局](screenshots/v062-05-inspector-compact-1280.png)
- 多图拼版首屏实时预览与 Equalize（`拼版字体`）：![拼版首屏与 Equalize](screenshots/v062-06-layout-equalize-preview.png)

## 验证结果

- `node --check`（JS 文件）：`0`
- `hosts/mac/build-app.sh`：`0`（`0.6.2` / 构建号 `41`，`AppIcon.icns` `601720` 字节、`helper-v2` 在包内、无 `jdk-21`）
- `tests/mac_app/run_tests.py`：退出码 `2`（`PARTIAL`，按红线跳过真实 WB 原图与隔离 `NSPasteboard`）
  - Python 断言：`6,863` 项通过
  - `prism_v062_checks.py`：`0`（`OK`）
  - `prism_p0_checks.py`：`0`（`643 SF probes, max diff 1.17e-13`）
  - `export_fix_checks.py`：`0`
  - `imagej_v2_checks.py`：`0`
  - `node_ui_harness.js`：全部通过
  - 无头 Edge：`131` 项通过（零未捕获异常、零 console 错误、零 RPC 错误）
  - 42 项温热中位耗时红线全部达标；受保护基线 `362` 项 `changed=0`、`missing=0`
  - 详情见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)
- `cloud_sync_checks.py`、`authoritative_checks.py`、`tools/arch/check_deps.py`（`0` 违规）、`codesign --verify --deep --strict`：全部退出码 `0`
- 进程清理：无残留无头 Edge 进程

## 未验证项与说明

- 未触碰真实用户 WB 原图（`Private image check NOT_TESTED`）。
- 未运行 `MAC-APP-13` 隔离 `NSPasteboard` 剪贴板测试（`SKIPPED`，避免碰系统剪贴板）。
- 未在可见 `.app` 窗口 / 真实 macOS `WKWebView` 人工点按或硬件中文输入法（IME）组合态实测。
- 未连接真实 iCloud Drive / 远端 WebDAV 服务器联调。
- 未执行 `git commit` / `git push`。
