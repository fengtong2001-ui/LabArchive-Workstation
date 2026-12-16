# 实验档案科研工作站 · 工程设计规范（DESIGN-SPEC）

- **版本**：V1（工程可落地）
- **日期**：2026-12-16
- **单一数据源**：[design-tokens.json](design-tokens.json)（本规范所有色值、字号、间距、圆角、动效均与该 JSON 1:1 严格一致）
- **关联文档**：[UI 方案](UI-PROPOSAL.md) · [离线交互原型](prototype/index.html)

---

## 1. Design Token 体系

### 1.1 色彩系统（明/暗/高对比主题）

本系统**彻底弃用**旧规划冷灰蓝基调（`#195BBD` / `#202733` / `#D8DEE8` / `#F1F4F9`），采用两套暖中性档案主题：**浅色「宣纸档案」** 与 **深色「暗室显微」**，并将交互主色与数据状态语义色完全正交分离。

#### 1.1.1 表面、文字、边框与主交互色

| 语义用途 | CSS 变量名 | 浅色（Light） | 深色（Dark） | 使用规则 |
|---|---|---|---|---|
| 最外层窗口壳 | `--la-surface-shell` | `#F3F0E8` | `#141412` | 顶栏、分屏缝隙、底部状态栏底色 |
| 侧栏与活动条 | `--la-surface-rail` | `#EAE5DA` | `#1B1A17` | 左侧活动条、导航抽屉、非活动标签底 |
| 主内容与窗格面 | `--la-surface-canvas` | `#FDFCF8` | `#21201C` | 表格网格、检查器面板、活动窗格底 |
| 印刷纸面 / 暗室台面 | `--la-surface-paper` | `#FFFFFF` | `#121210` | 论文页面、统计图画布（深色下图像专用 `--la-surface-stage-dark`） |
| 弱对比底块 | `--la-surface-subtle` | `#F7F4EC` | `#292722` | 表头、次级按钮、信息摘要块 |
| 浮层与弹窗面 | `--la-surface-elevated` | `#FFFFFF` | `#2C2A24` | 命令面板、右键菜单、模态框、Toast |
| 图像暗室画布 | `--la-surface-stage-dark` | `#191916` | `#0D0D0B` | ImageJ/Fiji、FlowJo 散点图固定深色底，保证灰阶/荧光判读稳定 |
| 主正文 | `--la-ink-primary` | `#1B1A17` | `#F3EFE6` | 标题、正文、表格单元格数值 |
| 次正文 | `--la-ink-secondary` | `#4E4A42` | `#C2BCB0` | 标签、副标题、面板字段名 |
| 辅助文字 | `--la-ink-tertiary` | `#696459` | `#9B9588` | 快捷键提示、时间戳、坐标单位 |
| 禁用文字 | `--la-ink-disabled` | `#9C968A` | `#6A655B` | 不可操作按钮与禁用项（不承担关键信息） |
| 细分隔线 | `--la-border-subtle` | `#E4DFD4` | `#2E2C26` | 表格内部网格线、列表行分隔 |
| 标准边框 | `--la-border-default` | `#D7D1C4` | `#36342D` | 窗格边界、输入框默认边、按钮描边 |
| 强化边框 | `--la-border-strong` | `#ABA392` | `#565247` | 悬停边框、拖拽分隔条抓手、选中表头 |
| 聚焦轮廓 | `--la-border-focus` | `#0E6B5E` | `#4DD4C0` | `:focus-visible` 外轮廓环与窗格顶缘焦点条 |
| 主交互填充 | `--la-accent-default` | `#0E6B5E` | `#158474` | 主提交按钮、开关激活态（文字用 `--la-accent-on-accent: #FFFFFF`） |
| 主交互悬停 | `--la-accent-hover` | `#0A544A` | `#1A9A87` | 主按钮悬停态 |
| 主交互文字 | `--la-accent-text` | `#0B5D51` | `#4DD4C0` | 文本链接、活动标签文字、当前聚焦坐标 |
| 主交互柔底 | `--la-accent-soft` | `#E3F2EE` | `#15332E` | 选中行、选中列表项、当前聚焦单元格底 |

#### 1.1.2 科研数据与版本语义色（必须配合图标 + 文字）

| 数据语义 | CSS 变量前缀 | 浅色（字 / 底 / 边） | 深色（字 / 底 / 边） | 对应产品语义 |
|---|---|---|---|---|
| **动态联动（Live）** | `--la-live-*` | `#166534` / `#E5F4EA` / `#86C99E` | `#4ADE80` / `#143020` / `#276440` | 动态引用字段、已同步最新版本、有效链接、确认成功 |
| **冻结快照（Frozen）** | `--la-frozen-*` | `#6B3FA0` / `#F1EBF9` / `#BDA0E0` | `#C79BF2` / `#2B1F3B` / `#583E78` | 冻结结果副本、锁定历史版本（不随上游变化） |
| **草稿 / 过期（Draft/Stale）** | `--la-draft-*` | `#9A5400` / `#FDF1DF` / `#E3B678` | `#F4B24A` / `#362712` / `#735121` | 会话草稿待确认、上游已变更待重算、过期缓存警告、IME 组合提示 |
| **异常 / 冲突 / 断链（Danger）** | `--la-danger-*` | `#B42D25` / `#FCEAE8` / `#E59A95` | `#F2746B` / `#3A1A18` / `#7D3430` | 外部文件冲突、引用断链、循环依赖报错、危险删除 |
| **共享 / 信息（Info）** | `--la-info-*` | `#0D5C75` / `#E4F1F6` / `#8BC2D4` | `#5BC4E0` / `#142E38` / `#286175` | 共享编辑会话、运行中计算任务、引文锚点、已记录 ROI |
| **只读 / 降级（Readonly）** | `--la-readonly-*` | `#575248` / `#ECE8DE` / `#C5BEB0` | `#B8B2A5` / `#2A2822` / `#4D4940` | 跨机缺失引擎快照、只读目录原件、不可编辑部件 |

#### 1.1.3 科学绘图数据色板（色觉障碍友好）

| 序列 | 变量名 | 浅色 | 深色 | 说明 |
|---|---|---|---|---|
| 系列 1 | `--la-viz-1` | `#0E6B5E` | `#4DD4C0` | 主处理组 / 第一序列 |
| 系列 2 | `--la-viz-2` | `#C2651A` | `#F09B4B` | 对照组 / 第二序列 |
| 系列 3 | `--la-viz-3` | `#6B3FA0` | `#C79BF2` | 第三序列 |
| 系列 4 | `--la-viz-4` | `#0D5C75` | `#5BC4E0` | 第四序列 |
| 系列 5 | `--la-viz-5` | `#A83B5E` | `#F07A9E` | 第五序列 |
| 系列 6 | `--la-viz-6` | `#5B7316` | `#A3C947` | 第六序列 |
| 活动 ROI | `--la-viz-roi-active` | `#EAB308`（外描边 `#423300`） | `#FACC15`（外描边 `#141412`） | 在 8/16-bit 灰阶条带上保持最高明度辨识度 |

#### 1.1.4 WCAG 2.1 对比度核对表（全部实测通过 AA / AAA）

| 组合 | 浅色实测对比度 | 深色实测对比度 | 达标等级 |
|---|---|---|---|
| 主正文 / 主内容面 | `16.95 : 1` | `14.21 : 1` | AAA |
| 次正文 / 主内容面 | `8.59 : 1` | `8.63 : 1` | AAA |
| 辅助文字 / 主内容面 | `5.73 : 1` | `5.47 : 1` | AA+ |
| 主正文 / 侧栏面 | `13.85 : 1` | `15.17 : 1` | AAA |
| 白色文字 / 主按钮底 | `6.40 : 1` | `4.58 : 1` | AA+ |
| 主交互文字 / 主内容面 | `7.58 : 1` | `8.92 : 1` | AAA |
| 动态绿字 / 动态绿柔底 | `6.27 : 1` | `8.18 : 1` | AA+ |
| 冻结紫字 / 冻结紫柔底 | `6.33 : 1` | `6.90 : 1` | AA+ |
| 草稿琥珀字 / 琥珀柔底 | `5.17 : 1` | `7.77 : 1` | AA+ |
| 异常朱红字 / 朱红柔底 | `5.41 : 1` | `5.58 : 1` | AA+ |
| 信息青字 / 信息青柔底 | `6.49 : 1` | `7.05 : 1` | AA+ |

高对比度模式（`[data-contrast="high"]` 或 `@media (prefers-contrast: more)`）：浅色内容面切纯白 `#FFFFFF`、主正文纯黑 `#000000`、边框加深至 `#5A564D`；深色内容面切纯黑 `#000000`、主正文纯白 `#FFFFFF`、焦点环高亮 `#6FFFE9` 且轮廓增至 `2px` 实线。

---

### 1.2 字体与排版规范（100% 本地系统字体栈）

禁止引用任何远程 WebFont 或需下载的字体文件，严格采用本机操作系统内置字体回退链：

- **界面字体 `--la-font-ui`**：`-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif`
- **数据/等宽字体 `--la-font-mono`**：`ui-monospace, "SF Mono", "Cascadia Mono", "Consolas", "PingFang SC", monospace`
- **论文正文预览字体 `--la-font-editorial`**：`"Songti SC", "Noto Serif CJK SC", "STSong", "SimSun", Georgia, serif`

| 阶梯 | 变量名 | 字号 | 行高 | 字重 | 特殊排版属性 | 用途 |
|---|---|---|---|---|---|---|
| Micro | `--la-text-micro` | `11px` | `16px` | `500` | `letter-spacing: 0.01em` | 状态栏徽标、单元格行列标、版本芯片 |
| Caption | `--la-text-caption` | `12px` | `18px` | `400` | — | 辅助说明、路径副标题、时间戳、Tooltip |
| Body | `--la-text-body` | `13px` | `20px` | `400` | — | 默认界面正文、导航树、表单控件、列表项 |
| Body Strong | `--la-text-body-strong` | `13px` | `20px` | `600` | — | 活动标签、属性段标题、强调按钮 |
| Subhead | `--la-text-subhead` | `14px` | `22px` | `600` | — | 抽屉标题、面板小节标题 |
| Title | `--la-text-title` | `16px` | `24px` | `600` | `letter-spacing: -0.01em` | 模态框标题、论文小节标题 |
| Heading | `--la-text-heading` | `20px` | `28px` | `600` | `letter-spacing: -0.015em` | 论文主标题、空态引导标题 |
| Data | `--la-text-data` | `12.5px` | `18px` | `400` | `tabular-nums` | 表格单元格数值、像素坐标、统计摘要表 |
| Metric | `--la-text-metric` | `20px` | `26px` | `600` | `tabular-nums` | ROI 实时灰度均值、关键 P 值大号读数 |

---

### 1.3 间距、圆角、描边、阴影、层级、动效与透明度

- **间距体系（4px 基准，含 2px/6px 精密微阶）**：`--la-space-0.5: 2px`、`1: 4px`、`1.5: 6px`、`2: 8px`、`3: 12px`、`4: 16px`、`5: 20px`、`6: 24px`、`8: 32px`、`10: 40px`、`12: 48px`。
- **圆角（克制精密，禁用 14px 大卡片圆角）**：`--la-radius-none: 0px`（窗格拼接面）、`xs: 3px`（徽标/芯片/单元格选中框）、`sm: 5px`（按钮/输入框/标签内框）、`md: 8px`（下拉菜单/卡片提示/右键菜单）、`lg: 10px`（模态框/命令面板）、`pill: 9999px`（保存状态胶囊/徽章计数）。
- **描边与阴影**：
  - 窗格与主面板之间**不使用投影**，统一使用 `1px solid var(--la-border-default)` 拼接，确保视觉干净与高密度。
  - 投影仅用于真正浮于界面之上的层级：`--la-shadow-subtle`（轻抬升按钮）、`--la-shadow-popover`（菜单/浮层）、`--la-shadow-modal`（模态框/命令面板）。
- **Z-Index 层级阶梯**：`base: 0` → `paneHeader: 10` → `sticky: 20` → `drawerOverlay: 30` → `popover: 40` → `contextMenu: 50` → `commandPalette: 60` → `modal: 70` → `toast: 80` → `tooltip: 90`。
- **动效时长与缓动**：`instant: 0ms`、`fast: 120ms`（按钮/悬停/标签切换）、`normal: 180ms`（抽屉展开/弹窗出现）、`slow: 240ms`（窗格重排过渡）；缓动 `standard: cubic-bezier(0.2, 0, 0, 1)`、`enter: cubic-bezier(0, 0, 0.2, 1)`、`exit: cubic-bezier(0.4, 0, 1, 1)`。系统开启 `prefers-reduced-motion: reduce` 时，全部时长归零 `0ms` 并关闭骨架脉冲。
- **透明度**：禁用态 `0.45`，非聚焦窗格工具条 `0.72`，遮罩层浅色 `0.36` / 深色 `0.68`，标签拖拽幽灵态 `0.82`。
- **栅格与窗格尺寸**：顶栏 `40px`（Mac）/ `36px`（Win）、状态栏 `26px`、活动条 `44px`、左导航默认 `228px`（180–360px）、右检查器默认 `288px`（240–420px）、窗格头 `34px`、窗格操作条 `36px`、单窗格最小尺寸 `300×220px`、分屏分隔条视觉 `4px` / 命中热区 `8px`。

---

## 2. 组件清单与完整状态规范

所有交互组件遵循最小点击命中区 ≥ `28×28px`（工具栏微按钮外部保留足够热区），且**禁用态不得吞掉悬浮解释**（必要时提供原因 Tooltip）。

| # | 组件 | 尺寸与基准 Token | 必须覆盖的交互与数据状态 |
|---|---|---|---|
| 1 | **按钮（Button）** | `sm 24px` / `md 28px` / `lg 34px`，圆角 `sm 5px`，分 `primary` / `secondary` / `ghost` / `danger` 四变体 | `default`、`hover`、`active`（微压暗，无弹跳）、`focus-visible`（2px 焦点环）、`disabled`（opacity 0.45，禁鼠标事件）、`loading`（内嵌 12px 静态/旋转指示器 + 锁定宽度防抖） |
| 2 | **输入框（Input / Formula Input）** | 高 `28px`，`--la-surface-canvas` 底，`1px --la-border-default` 边；公式栏用 `--la-font-mono` | `default`、`hover`、`focus`（边框转 `--la-border-focus` + 1px 内环）、`disabled`、`readonly`（`--la-readonly-bg` + 只读锁图标）、`error`（`--la-danger-solid` 边 + 下方行内错误码）、`composing`（IME 组合底虚线指示） |
| 3 | **窗格上下文工具条（Pane Action Strip）** | 高 `36px`，位于窗格头正下方，分组间用 `1px × 16px` 竖线隔开 | `focused`（opacity 1.0 全亮）、`unfocused`（opacity 0.72；1024×700 紧凑模式自动折叠）、`overflow`（超宽命令收入末尾 `···` 溢出处） |
| 4 | **窗格头与标签（Pane Header & Tab）** | 高 `34px`；活动窗格顶缘绘制 `2px --la-accent-default` 实线；单标签含身份色点 + 文件名 + 消歧父目录 + 草稿点/只读锁 + 关闭按钮 | `default`、`hover`、`active`（抬升至 `--la-surface-canvas` 并连通下方内容区）、`focused-pane`、`unfocused-pane`、`dirty`（琥珀色实心圆点）、`dragging`（opacity 0.82 + 插入落点竖线）、`drop-target`（左/右/上/下/中五向热区高亮） |
| 5 | **分屏分隔条（Splitter）** | 视觉 `4px`，热区 `8px` | `default`、`hover`（高亮 `--la-border-strong` 并切 `col-resize/row-resize` 光标）、`dragging`（高亮 `--la-accent-default`）、`focus-visible`（支持键盘方向键按 24px 步进调整宽度） |
| 6 | **项目档案树（Project Tree）** | 行高 `28px`，每级缩进 `16px`，支持文件夹、工作簿子节点（工作表）、图片集、统计项、文档与文献库 | `default`、`hover`、`selected`（`--la-accent-soft` + 左侧 2px 指示条）、`expanded/collapsed`、`dirty`、`readonly`、`broken-link`（朱红警示徽章）、`empty`（空目录引导） |
| 7 | **菜单与右键上下文菜单（Menu / Context Menu）** | 最小宽 `196px`，圆角 `md 8px`，项高 `28px`，左侧图标槽 `16px`，右侧快捷键靠右对齐 | `default`、`hover/keyboard-active`（`--la-accent-soft`）、`checked`、`disabled`、`danger`、`submenu-open` |
| 8 | **命令面板（Command Palette）** | 宽 `min(580px, 92vw)`，顶距 `12vh`，圆角 `lg 10px`，`--la-shadow-modal`，支持模糊匹配文件/命令/对象 ID | `open`、`typing`、`composing`（IME 组合不触发选中）、`empty-result`（显示无匹配与清空建议）、`active-item`、`keyboard-nav` |
| 9 | **模态对话框与提交抽屉（Dialog / Commit Sheet）** | 模态宽 `460–600px`，提交抽屉宽 `440px` 右侧滑入或居中卡片，带遮罩 `--la-surface-overlay` | `open`、`submitting`（禁用关闭并显示阶段进度）、`conflict-state`（高亮冲突项与三选一操作：对比/重载/另存）、`error`；关闭后焦点必返回触发控件 |
| 10 | **通知与 Toast（Notification / Toast）** | 固定右下角距状态栏上方 `12px`，最多同时显示 3 条；包含图标、一句话结论、可选动作（如「撤销」「定位」） | `info`、`live/success`、`draft/warning`、`danger/error`（错误类不自动消失，需手动关闭或处理） |
| 11 | **状态标签与版本徽标（Status Pill / Version Badge）** | 高 `20px`，圆角 `xs 3px` 或 `pill`，`11px/500`，**强制图标 + 短文案** | `live`（`● 动态 r8`）、`frozen`（`🔒 冻结 r7`）、`draft`（`◐ 草稿`）、`stale`（`⚠ 过期`）、`conflict`（`! 冲突`）、`broken`（`✕ 断链`）、`readonly`（`⊘ 只读`） |
| 12 | **数据表格与单元格（Data Grid & Cell）** | 表头高 `26px`（`--la-surface-subtle`），数据行高 `28px`，数字列右对齐 + `tabular-nums`，文本编号左对齐带文本微角标 | `default`、`hover`、`selected`（单一选中 2px `--la-accent-default` 边框 + 右下填充柄）、`range-selected`（`--la-accent-soft`）、`editing`、`dirty-draft`（单元格左下角琥珀三角）、`linked-source`（浅绿虚线边框提示正被下游引用）、`excluded`（Prism 排除格：删除线 + 弱对比底，与空值严格区分）、`error`（`#REF!` / 循环依赖朱红标记） |
| 13 | **内联科研引用/动态字段芯片（Inline Field Chip）** | 嵌于论文/演示正文行内，高 `20px`，圆角 `xs 3px`，双击回跳源对象 | `dynamic-synced`（绿底绿边 + 链图标 + 精度值）、`dynamic-stale`（琥珀底虚线边 + 警示图标）、`frozen`（紫底实边 + 锁图标 + 版本号）、`broken`（红底红边 + 断链图标 + 保留末次可读值）、`hover`（浮显来源 `ObjectRef` 摘要）、`selected` |
| 14 | **正文引文与文献条目（Citation & Reference Item）** | 引文芯片支持数字 `[1, p.42]` 与作者年份 `(张明等, 2025a)` 两种渲染；文献行双行展示（题名 + 作者/年份/期刊/附件态） | `default`、`selected`、`duplicate-flagged`（琥珀重复合并标记）、`attachment-missing`（附件失联提示）、`merged-undoable` |
| 15 | **图像画布与 ROI 选框（Image Stage & ROI）** | 暗室底 `--la-surface-stage-dark`，像素精确缩放；活动 ROI 双层描边（外深色内高对比黄 `#EAB308`）+ 四角 6px 句柄；已记录 ROI 青色虚线框 + 编号牌 | `idle`、`drawing`、`moving`、`resizing`、`recorded`、`display-adjusted`（顶部角标提示仅调显示未改像素）、`source-missing`（缺图快照降级态） |
| 16 | **滚动条（Scrollbar）** | 细槽 `8px`（热区 `12px`），滑块圆角 `pill`，Mac 默认自动隐藏、Win 常驻 | `default`、`hover`、`active` |
| 17 | **空态（Empty State）** | 居中最大宽 `340px`，单色线性图标 `28px` + 一句明确说明 + 最多 2 个可执行按钮 | `empty-project`、`empty-panes`、`empty-table`、`empty-search` |
| 18 | **加载与骨架（Loading & Skeleton）** | 骨架块采用 `--la-surface-subtle` 与表行/图表等几何占位 | `loading-inline`、`skeleton`（`reduced-motion` 下静态显示）、`cancellable-job`（进度条 + 已耗时 + 明确「取消」按钮） |
| 19 | **进度条（Progress Bar）** | 轨道高 `4px`，圆角 `pill`，分确定百分比与不确定流动两种 | `determinate`、`indeterminate`、`cancelling`、`failed` |
| 20 | **Tooltip 提示** | 最大宽 `280px`，延迟 `350ms` 出现，深色反转或高对比浮层，含快捷键药丸 | `open`（支持键盘聚焦触发，按 `Esc` 立即关闭不丢失当前焦点） |
| 21 | **三阶段保存胶囊（Save Stage Pill）** | 位于 L1 顶栏右侧，高 `28px`，展示当前项目最高待处理层级 | `clean`（`原件已同步` 绿点）、`draft`（`草稿已保存 · N 处` 琥珀点）、`confirmed`（`项目已确认 · 原件未写` 青点）、`conflict`（`存在冲突 · 需处理` 红点）、`readonly`（`只读工作区` 灰锁） |
| 22 | **聚焦会话撤销条（Scoped Undo Control）** | 位于 L1 顶栏，悬停明确显示「撤销：`实验组/G1.xlsx` — 修改 B4」 | `enabled`、`disabled`（当前聚焦会话无历史时独立置灰，不跨文件误触发） |

---

## 3. 交互规范

### 3.1 指针、拖拽与多选

- **拖拽启动阈值**：指针按下移动距离 ≥ `4px` 才进入拖拽状态（防止点击标签或 ROI 时误触发拖移）。
- **标签跨窗拖拽**：拖出标签至窗格四边 `20%` 区域预览上/下/左/右新建分屏，拖至中央 `60%` 区域预览合并入目标窗格标签栏，拖至标签栏内预览排序插入竖线。
- **多选规则**：表格遵循 `Shift + 点击/方向键` 连续扩选、`⌘/Ctrl + 点击` 离散多选；幻灯片/矢量画布支持框选与 `Shift` 加减选；列表/文献树支持标准多选合并。
- **右键菜单**：所有文件标签、单元格、图表系列、正文动态字段、ROI 选框、文献条目均提供右键菜单，且必含「查看溯源 / 定位源对象」或「复制 / 复制为动态引用 / 复制为冻结快照」。

### 3.2 键盘导航、焦点顺序与快捷键

- **焦点环（Focus Ring）**：所有键盘聚焦元素必须绘制 `2px solid var(--la-border-focus)` + `2px` 偏移外框，禁止 `outline: none` 且无替代样式。
- **区域跳转**：`F6` / `Shift+F6` 在 `L1 顶栏 → L2 导航抽屉 → L3 活动窗格 → L4 检查器 → L5 状态栏` 之间循环；`⌥⌘1..4`（Win `Ctrl+Alt+1..4`）直达第 1–4 个分屏窗格。
- **核心快捷键映射（Mac / Windows）**：

| 动作 | macOS | Windows | 作用域与保护条件 |
|---|---|---|---|
| 打开命令面板 | `⌘K` | `Ctrl+K` | 全局（IME 组合期禁用） |
| 保存当前聚焦会话（确认/提交） | `⌘S` | `Ctrl+S` | **仅作用于当前聚焦会话**（IME 组合期禁用） |
| 打开全部待确认提交清单 | `⇧⌘S` | `Ctrl+Shift+S` | 项目级，先开影响清单抽屉不静默写盘 |
| 撤销 / 重做 | `⌘Z` / `⇧⌘Z` | `Ctrl+Z` / `Ctrl+Y` | **仅作用于当前聚焦会话** |
| 切换左导航抽屉 | `⌘B` | `Ctrl+B` | 全局 |
| 切换右溯源检查器 | `⌥⌘I` | `Ctrl+Alt+I` | 全局 |
| 切至下一/上一窗格 | `⌘\` / `⇧⌘\` | `Ctrl+\` / `Ctrl+Shift+\` | 中央分屏区 |
| 最大化/还原聚焦窗格 | `⇧⌘Enter` | `Ctrl+Shift+Enter` | 聚焦窗格 |
| ImageJ 测量并追加 / 下一张条带 | `M` / `N` | `M` / `N` | 仅图像画布聚焦且非文本输入/非 IME 组合 |
| 正文快速插入引文 | `⌥⌘C` | `Ctrl+Alt+C` | 仅文档编辑器聚焦 |
| 分层退出 | `Esc` | `Esc` | 拖拽 → 内联编辑 → 弹层/菜单 → 对话框 → 窗格最大化 |

### 3.3 中文输入法（IME）组合保护协议

```text
keydown 触发 → 检查 (isComposing === true || event.keyCode === 229 || imeActiveFlag)
  ├─ 是：立即放行给原生输入法，禁止调用 preventDefault()，禁止触发保存/换页/单键测量/命令提交，底部状态栏亮起「输入法组合中」徽章
  └─ 否：进入命令路由器，按当前焦点作用域匹配快捷键
```

- 在 `compositionstart` 置位 `imeActiveFlag = true`，在 `compositionend` 后延迟至下一微任务/事件循环再复位 `false`，防止 macOS WebKit 在 `Enter` 确认中文候选词的同一帧把 `Enter` 误判为「提交单元格/发送命令」。

### 3.4 反馈与无障碍门槛

- **撤销/重做反馈**：每次执行撤销/重做，底部遥测栏与轻提示明确报出「已撤销 `<文件名>` 的 `<动作名>`」，避免用户怀疑是否误撤了旁边窗格。
- **失焦与外部冲突提示**：窗口重新获焦时若检测到原件指纹变化，不在用户打字中途强制弹模态框打断，而是先在对应标签与顶部保存胶囊点亮红点「外部已变更」，点击或在提交前展开三路径冲突解决面板。
- **无障碍检查项**：文字对比度 ≥ 4.5:1（正文 ≥ 7:1）；图标按钮全部具备 `aria-label` 与中文 `title`；模态框打开时锁定焦点陷阱（Focus Trap），关闭时焦点无条件归还触发按钮；支持 `prefers-reduced-motion` 与 `prefers-contrast: more`。

---

## 4. 工程交付与验收规范

### 4.1 Token 到 CSS 变量映射约定

前端构建或运行时直接读取 [design-tokens.json](design-tokens.json)，按如下固定规则展平为 CSS Custom Properties（挂在 `:root` 与 `[data-theme="dark"]`）：

- 颜色路径 `color.<theme>.<group>.<name>` → `--la-<group>-<kebab-name>`（例如 `color.light.surface.canvas` → `--la-surface-canvas`；`color.light.semantic.frozen.fg` → `--la-frozen-fg`；`color.light.dataViz.series1` → `--la-viz-1`）。
- 字体、间距、圆角、层级、动效、布局 → `--la-font-*`、`--la-space-*`、`--la-radius-*`、`--la-z-*`、`--la-motion-*`、`--la-layout-*`。
- **禁止硬编码色值与魔法像素**：业务组件样式一律引用 `--la-*` 变量，审查时静态扫描裸 hex 颜色（除主题定义文件与测试夹具外视为不通过）。

### 4.2 组件命名与 TypeScript 状态枚举契约

建议前端工作区（`shell/` 与 `ui/`）采用稳定语义前缀 `la-`（DOM class）与强类型枚举（契约层 `contracts/` 保持框架无关）：

```ts
export type LinkMode = 'copy' | 'dynamic' | 'shared' | 'frozen';
export type SaveStage = 'clean' | 'draft_saved' | 'project_confirmed' | 'original_updated' | 'conflict' | 'readonly';
export type ObjectSyncState = 'synced' | 'computing' | 'stale' | 'frozen' | 'broken_link' | 'error';
export type PaneViewKind =
  | 'grid' | 'statistics' | 'image' | 'plot' | 'document'
  | 'slides' | 'events' | 'spss' | 'references' | 'vector';
export type EditorProfile =
  | 'excel' | 'wps' | 'prism' | 'imagej' | 'fiji' | 'origin'
  | 'word' | 'powerpoint' | 'flowjo' | 'spss' | 'endnote' | 'zotero' | 'illustrator';
```

### 4.3 工程验收清单（UI / 前端合并门槛）

- [ ] **Token 一致性**：`design-tokens.json` 与编译后 CSS 变量无缺失、无拼写漂移；明/暗/高对比三主题对比度自动脚本 100% PASS。
- [ ] **三视口与 2× 缩放**：在 `1024×700`、`1440×900`、`1920×1080` 及 `2x` DPR 下无内容截断、无横向溢出、单窗格不小于 `300×220px`。
- [ ] **焦点与隔离（T01）**：同名两文件并排打开时，焦点指示清晰，`⌘S` / `⌘Z` 100% 仅作用于当前聚焦会话。
- [ ] **S1 / S2 / S4 语义可视化**：动态、冻结、草稿、过期、冲突、断链、只读七种状态均有「图标 + 文字 + 语义色」，灰度下依然可分辨。
- [ ] **IME 与键盘（T06）**：中文拼音组合输入期间按 `Enter`/`Esc`/`⌘S`/`M`/`N` 零误触发；纯键盘可完成核心编辑与提交预览。
- [ ] **离线零外链**：离线断网启动无任何外部字体、CDN 脚本或远程图片请求。

---

## 5. 旧设计废弃清单（逐项对照）

| 序号 | 旧规则 / 旧元素 | 来源位置 | 状态 | 新规范替代项 |
|---|---|---|---|---|
| D-01 | 主题蓝 `#195BBD` / `#225FEA` / `#245FE8` 复用为按钮、选中态、窗格高亮与链接色 | `PLAN.md` §10、`工作台.html` | **废弃** | 主交互色 `--la-accent-default`（浅 `#0E6B5E` / 深 `#158474`）+ 6 套正交语义色（`live/frozen/draft/danger/info/readonly`） |
| D-02 | 冷灰底 `#F1F4F9`、深青灰字 `#202733` / `#17253C`、蓝灰边 `#D8DEE8` | `PLAN.md` §10、`工作台.html` | **废弃** | 暖宣纸浅色系（`#F3F0E8` / `#FDFCF8` / `#1B1A17` / `#D7D1C4`）与暗室显微深色系（`#141412` / `#21201C` / `#F3EFE6` / `#36342D`） |
| D-03 | 静态三栏（左 240pt + 中 + 右 300pt）+ 顶栏跨窗格跳变的全局上下文工具栏 | `PLAN.md` §10 | **废弃** | 五层可收折壳层（40px 极简命令栏 + 44px 活动条 + 228px 可折左抽屉 + 中央递归分屏内嵌 36px 窗格操作条 + 288px 可折右溯源抽屉 + 26px 遥测栏） |
| D-04 | 整页单 `<svg>` 渲染工作台、14px 圆角浮空卡片、底部偏置假阴影 `#E7EBF3` | `工作台.html`、`figures/*.png` | **废弃** | 语义 HTML/DOM 精密 1px 发丝线分屏面，圆角收敛为 `0 / 3 / 5 / 8 / 10px`，投影仅用于真浮层 |
| D-05 | 顶部固定 4 模块切换按钮且「每种窗格只能开一个」 | `工作台.html`、`PLAN.md` §33、`evidence/UI-WB` | **废弃** | 递归二元分屏标签树，支持多标签、同模块多实例、同名文件相对路径 + 身份色点消歧 |
| D-06 | 顶栏单一全局撤销/重做按钮 + 单一「导出表格」主按钮 | `工作台.html` | **废弃** | 严格绑定聚焦会话的 Undo/Redo 指示器 + 三阶段保存提交胶囊（草稿 → 项目确认 → 原件更新） |
| D-07 | 字体栈 `Arial, PingFang SC, Microsoft YaHei`、正文 `13–14pt`、控件 `28–32pt` | `PLAN.md` §10、`工作台.html` | **废弃** | 系统原生中英混排字体栈（`-apple-system` / `PingFang SC` / `Microsoft YaHei UI`）+ 等宽数据字体栈，基准正文 `13px/20px`，控件 `24 / 28 / 34px` 三档 |
| D-08 | 仅浅色单主题、仅演示 WB 单一场景的样稿说明弹窗 | `工作台.html`、`evidence/UI-WB` | **废弃** | 完整浅/深/高对比三主题 + 覆盖 S1/S2/S4 与全套异常态的离线 DOM 交互原型 |
