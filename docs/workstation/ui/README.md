# 实验档案科研工作站 · UI 正式基线与目录索引

> **唯一正式 UI 方向（2026-12-17 主人最终选定，item 22）**：**融合版 V2.5（场景自适应 · LabArchive Studio）**
>
> - **唯一正式预览入口（双击即可离线打开）**：[index.html](index.html)（默认加载 [v2-adaptive/app.html](v2-adaptive/app.html)，可一键切换 A/B/C 参考稿、V1 历史基线及查阅全部方案/规范/诊断文档）
> - **正式设计基线目录**：[v2-adaptive/](v2-adaptive/README.md)
>   - [正式 UI 方案（UI-PROPOSAL-V2.5.md）](v2-adaptive/UI-PROPOSAL-V2.5.md)
>   - [工程设计规范（DESIGN-SPEC-V2.5.md）](v2-adaptive/DESIGN-SPEC-V2.5.md)
>   - [机器可读设计 Token（design-tokens.json）](v2-adaptive/design-tokens.json)
>   - [正式交互原型（app.html）](v2-adaptive/app.html)
>   - [交付索引与验证证据（v2-adaptive/README.md）](v2-adaptive/README.md)

## 各目录定位（避免再在多个文件夹之间猜哪个算数）

| 路径 | 定位 | 说明 |
|---|---|---|
| `docs/workstation/ui/index.html` | **唯一正式总入口** | 主人与开发只记这一个地址；默认展示 V2.5 融合版，内置 A/B/C 参考、V1 历史对比与文档抽屉 |
| `docs/workstation/ui/v2-adaptive/` | **唯一正式 UI 基线（V2.5）** | 后续前端与宿主开发唯一设计/Token/交互依据 |
| `docs/workstation/ui/optimization-v2/` | 探索参考与 V1 诊断 | 保留 V1 体验诊断报告 `DIAGNOSIS.md` 与 A/B/C 三套独立风格探索稿 |
| `docs/workstation/ui-redesign-v2/` | V2.5 早期预览目录（兼容保留） | 保留原始预览稿，入口已标明跳转至唯一正式入口 `../ui/index.html` |
| `docs/workstation/ui/UI-PROPOSAL.md`、`DESIGN-SPEC.md`、`design-tokens.json`、`prototype/` | **历史基线（V1 归档）** | 仅作历史对照与审计保留，**不再作为新开发依据** |

---

# 历史归档：旧版 UI 方案与工程设计规范（V1 · 双轨档案台）

- **状态**：历史基线（已被 2026-12-17 主人选定的 **V2.5 场景自适应融合版** 取代，以下内容仅作归档保留）
- **日期**：2026-12-16
- **设计代号**：双轨档案台（Archival Bench）
- **交付位置**：`docs/workstation/ui/`（2026-12-16 由肥鱼复核并入库推送至 GitHub）

---

## 1. 主人要求与设计目标

按主人要求，**彻底抛弃原规划中的全部界面视觉、布局与交互样稿**，从产品功能需求（`PLAN.md` 模块 A–K、对标清单 `catalog.tsv`、核心场景 S1–S5 与数据/版本/事务契约）出发，重新建立一套自洽、可评审、可直接指导工程实施的全新 UI 方案、工程设计规范、机器可读 Token 与离线交互原型。

核心设计目标：
1. **焦点唯一外显与会话严格隔离**：支持同名文件（如 `实验组/G1.xlsx` 与 `对照组/G1.xlsx`）并排编辑，`⌘S` / `⌘Z` 严格作用于当前聚焦会话，零串写、零误撤。
2. **数据与版本语义正交编码**：将交互主色与「动态联动 / 冻结快照 / 草稿与过期 / 冲突与断链 / 共享与信息 / 只读降级」六类科研状态彻底分离，并强制「图标 + 文字 + 语义色」三重标识。
3. **视图与会话解耦的递归分屏工作区**：抛弃「每种窗格只能开一个」的平铺卡片，建立支持多标签、嵌套分屏与窗格级上下文工具条的精密工作台。
4. **离线可信与跨平台工程可落地**：100% 本地系统字体与离线运行，无任何外部网络依赖，面向 macOS 优先并兼容 Windows 与三档视口（1024×700 / 1440×900 / 1920×1080）及 2× HiDPI 缩放。

---

## 2. 旧设计废弃声明

本目录下文档与原型**完全替代**以下原规划界面资产，**严禁在后续实现中继续沿用旧基线**：
- `PLAN.md` 第 10 节（冷灰蓝 `#195BBD` / `#202733` / `#D8DEE8` 配色、固定 240pt/300pt 三栏与顶栏全局跳变工具条）
- `PLAN.md` 第 33 节、`docs/workstation/工作台.html`、`docs/workstation/figures/*.png`、`docs/workstation/evidence/UI-WB/`（整页单 `<svg>` 绘制、14px 浮空卡片阴影、顶部固定 4 按钮且每种窗格仅限单实例的旧交互样稿）

完整的旧→新逐项对照与替代原因见 [DESIGN-SPEC.md §5 旧设计废弃清单](DESIGN-SPEC.md#5-旧设计废弃清单逐项对照) 与 [UI-PROPOSAL.md §1.2](UI-PROPOSAL.md#12-旧设计废弃声明)。

---

## 3. 文件索引

| 文件 | 角色 | 核心内容 |
|---|---|---|
| [UI-PROPOSAL.md](UI-PROPOSAL.md) | 全新 UI 方案 | 设计原则、五层壳层信息架构（ASCII 线框 + Mermaid 架构/状态流）、S1–S5 关键工作流、A–K 全模块版式与里程碑边界、三档视口与跨平台策略、待确认假设 |
| [DESIGN-SPEC.md](DESIGN-SPEC.md) | 工程设计规范 | 明/暗/高对比全量 Token 与 WCAG 对比度核对表、22 类组件与完整状态矩阵、指针/拖拽/键盘/IME 组合保护/Esc 分层/三阶段保存交互协议、CSS 变量与 TS 枚举映射、旧设计废弃清单 |
| [design-tokens.json](design-tokens.json) | 机器可读 Token | 唯一数值数据源（含 `light` / `dark` / `highContrast` 色彩、系统字体栈、间距、圆角、描边、阴影、Z层级、动效、透明度、布局尺寸与断点） |
| [prototype/index.html](prototype/index.html) | 离线交互原型入口 | 双击即可离线打开；零外链、合成数据，演示五层壳层、S1/S2/S4 三套可交互场景、明/暗/高对比切换、命令面板（`⌘K`）、三阶段保存与冲突处理、右键菜单及全部边界异常态演练 |
| [prototype/styles.css](prototype/styles.css) | 原型样式表 | 1:1 映射 `design-tokens.json` 的 `--la-*` CSS 变量与响应式布局规则 |
| [prototype/app.js](prototype/app.js) | 原型交互逻辑 | 精确独立双样本 t 检验（含等方差与 Welch）、确定性 WB 8-bit 灰阶条带夹具、按会话隔离的撤销/重做栈、IME 组合保护与状态演练逻辑 |

---

## 4. 假设、边界与待确认项

1. **工具条位置（U-01）**：V1 采用**窗格级 36px 上下文操作条**（位于各窗格头正下方），避免跨窗格切换时顶栏剧烈重排；在 1024×700 紧凑模式下自动隐藏非聚焦窗格操作条。
2. **深色主题下的论文纸面（U-02）**：默认提供「印刷白底」与「护眼暗纸」一键切换（默认印刷白底以保证科研配图与纸面印刷色彩判读）。
3. **模块排期边界**：原型聚焦演示 M1–M3 最核心的 S1（表格/Prism/Word）、S2（ImageJ/表格/Prism）与 S4（文献/Word）链路及全部通用壳层状态；E/H/I/K（M4）与跨机迁移 S5（M5）的界面与降级契约已在方案与规范中定义，不虚构未规划能力。
4. **宿主技术路线衔接（U-05）**：鉴于 ADR-01 尚未冻结，规范基于标准 CSS Custom Properties + 语义 DOM，可无缝对接 WKWebView / Tauri / WebView2；若未来部分壳层采用原生 SwiftUI/WinUI，可直接由 `design-tokens.json` 生成平台常量。
5. **只读范围纪律**：本次未修改任何原仓库文件、未触碰并行开发中的 MOD-J 目录、未执行任何 git commit/push。

---

## 5. 验证记录与未验项

### 5.1 已执行验证（全部通过，退出码 0）

在未安装任何外部依赖、未联网、未启动可见 GUI 窗口的条件下，使用本机 `node` 与 `python3` 对 `out/docs/workstation/ui/` 执行了全量自动检查：

| 检查项 | 执行方式 / 命令摘要 | 退出码 | 结果 |
|---|---|---|---|
| JS 语法检查 | `node --check prototype/app.js` | `0` | `NODE_SYNTAX_CHECK=OK` |
| 零外部网络资源检查 | Python 扫描全目录所有文件是否含任何 HTTP/HTTPS 远程外链 | `0` | `EXTERNAL_URLS_COUNT=0` |
| 本地相对路径引用检查 | 校验 `prototype/index.html` 与 Markdown 相对链接存在性 | `0` | `HTML_LOCAL_REFS=['./styles.css', './app.js'] MISSING=[]` |
| Token 与 CSS 一致性 | 校验 `design-tokens.json` 全量浅/深/高对比色值均在 `prototype/styles.css` 存在 | `0` | `TOKEN_CSS_MISMATCHES=0` |
| 旧配色清除核验 | 扫描新 Token 与原型是否残留 `#195BBD` / `#202733` / `#D8DEE8` / `#F1F4F9` / `#225FEA` / `#245FE8` | `0` | `OLD_COLORS_IN_NEW_ASSETS=0` |
| WCAG 2.1 对比度核验 | 基于 `design-tokens.json` 计算浅/深主题全部 22 组正文/控件/语义色对比度（阈值 ≥ 4.5:1） | `0` | `WCAG_AA_FAILURES=0`（正文 14.21–16.95:1，语义色 5.17–8.92:1） |
| S1 统计数值基准（Q01） | 用 Node 提取 `app.js` 的 `tTestTwoSample` 对照 `PLAN.md` Q01（`B4=3` 与 `B4=6`） | `0` | `r7.t=-3.674234614175`（误差 `2.33e-13`）、`r7.p=0.02131164113`（误差 `1.24e-12`）、`r8.t=-1.224744871392`（误差 `4.11e-13`）、`r8.p=0.28786413473`（误差 `3.31e-12`），全部满足 `≤ 1e-10` |
| 只读参考仓完整性 | `git -C .../repo status --short` | `0` | 无任何变更 |

### 5.2 未验项（诚实披露）

- **真实浏览器渲染与视觉截图**：当前环境未安装独立无头浏览器（`chromium` / `google-chrome` / `playwright` 均不可用），且按纪律禁止弹出可见桌面浏览器窗口或下载依赖，因此**未执行 1024×700 / 1440×900 / 1920×1080 实机浏览器像素渲染截图、拖拽手感与系统原生中文 IME 实机组合测试**。建议主人在桌面浏览器双击 `prototype/index.html` 直接交互复核，并在 M1 接入 CI 无头渲染截屏回归。
