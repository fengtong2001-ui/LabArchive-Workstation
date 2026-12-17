# 实验档案科研工作站 · 正式 UI 基线 V2.5（场景自适应融合版）

- **状态**：**唯一正式 UI 基线**（2026-12-17 主人选定，item 22）
- **唯一总入口**：[../index.html](../index.html)（双击本地浏览器打开，默认直接加载 [app.html](app.html)，顶部可一键切到 A/B/C 参考稿、历史 V1 及打开文档抽屉）
- **目录性质**：零外部网络依赖、零构建依赖、可直接指导前端与宿主工程落地

---

## 1. 文件清单

| 文件 | 角色 | 核心内容 |
|---|---|---|
| [../index.html](../index.html) | **唯一统一总入口** | 默认加载 V2.5 融合版，支持切换 A/B/C 参考与历史 V1，内置方案/规范/诊断文档抽屉 |
| [UI-PROPOSAL-V2.5.md](UI-PROPOSAL-V2.5.md) | **正式 UI 方案文档** | 30 秒人话总览、完整五区信息架构、四阶段自适应场景布局与交互、轻引导开/关两态、跨场景联动与撤销隔离、V1 问题根治对照 |
| [DESIGN-SPEC-V2.5.md](DESIGN-SPEC-V2.5.md) | **工程设计规范** | 三境色彩与 WCAG 2.1 AA 对比度表、离线字体与响应式断点、组件状态矩阵、快捷键/IME/`[hidden]` 铁律/拖拽与三阶段保存协议、与 V1 差异说明 |
| [design-tokens.json](design-tokens.json) | **机器可读设计 Token** | `paper` / `data` / `wb` 三境 79 个十六进制色值与尺度/布局/Z层级常量，与 `app.html` 1:1 对齐 |
| [app.html](app.html) | **正式 V2.5 交互原型** | 单文件离线运行，完整演示 ① WB 暗室（风格 B）→ ② 数据与统计（风格 C+B）→ ③ 论文对照（风格 A）→ ④ 文献与安全归档（风格 A+C） |
| [README.md](README.md) | **本索引与验证证据** | 交付范围、实测项与退出码、未验项披露 |

---

## 2. 验证证据（2026-12-17，无可见抢屏窗口）

### 2.1 本次升格交付实测（全部通过，退出码 0）

| 检查项 | 执行方式 | 退出码 | 结果 |
|---|---|---|---|
| 内联 JS 语法校验 | 提取 `ui/index.html` 与 `v2-adaptive/app.html` 全部 `<script>`，执行 `node --check` | `0` | `1_JS_SYNTAX_CHECK=OK` |
| 零外部网络资源检查 | Python 全量扫描 `ui/index.html`、`ui/README.md`、`v2-adaptive/*`、`ui-redesign-v2/index.html` | `0` | `2_EXTERNAL_URLS_COUNT=0` |
| 本地相对链接完整性 | Python 校验全部 HTML `href`/`src`/`data-src` 与 Markdown 相对路径存在性 | `0` | `3_LOCAL_LINKS_MISSING=0` |
| Token ↔ CSS 一致性 | 校验 `design-tokens.json` 中 `scenes` 全部 79 个十六进制色值均在 `app.html` 存在 | `0` | `4_TOKEN_CSS_PARITY=OK (checked=79, mismatches=0)` |
| WCAG 2.1 AA 对比度实算 | 基于 `design-tokens.json` 实算三境全部 29 组正文/主按钮/语义色对比度（阈值 ≥ 4.5:1） | `0` | `5_WCAG_AA_CHECK=OK (min=4.75:1, max=17.85:1, failures=0)` |
| S1 统计数值基准（Q01） | Node 直接执行从 `app.html` 提取的 `tTest` 验证 `B4=3` 与 `B4=6` | `0` | `r7.t=-3.674234614175`, `r7.p=0.02131164113`; `r8.t=-1.224744871392`, `r8.p=0.28786413473`（误差 `≤ 1e-10`） |
| 仓库看板一致性 | `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| 边界核查 | `git status --short` | `0` | 仅新增 `ui/index.html`、`ui/v2-adaptive/`，仅更新 `ui/README.md` 与 `ui-redesign-v2/index.html`；未触碰源码、V1 文件、`optimization-v2/` 及看板文件，未执行 commit/push |

### 2.2 历史实机浏览器验证说明
- `app.html` 同源核心逻辑与布局已于 2026-12-17 早前在本地 Chromium（`1440×900` 与 `1280×800`）完成四场景（WB 暗室 / 数据与统计 / 论文对照 / 文献归档）实机交互、截图与零溢出验收。
- 本次升格仅对 4 个三级/草稿文字色做了 WCAG AA 对比度加深微调并更新 `<title>`，未改动布局与交互逻辑。

### 2.3 未验项（如实披露）
- **本次升格后的再次可见浏览器点击验收**：按本次任务纪律不启动可见抢屏桌面窗口，因此未对新生成的总入口外壳 `ui/index.html` 的 iframe 切换动画与文档抽屉做本次实机点击截图（其内联 JS 语法与全部相对路径已通过自动校验）。
- **系统原生中文输入法实机组合与 Windows WebView2 渲染**：未在真实 macOS 原生中文输入法及 Windows 宿主 WebView2 环境下实测；建议在后续 M1/M5 接入 CI 无头渲染回归与实机验收。
