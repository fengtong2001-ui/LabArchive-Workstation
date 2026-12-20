# 实验档案科研工作站 · 统一视觉与四合一图像定量规范（V2.6）

- **工单编号**：`UI-V2.6-UNIFIED`
- **状态**：正式设计规范（供大狗嚼接入 `runtime/mac_bridge.py` 与 `hosts/mac/web/`）
- **日期**：2026-12-19
- **取代范围**：取代 V2.5「一核三境」按页换色方案（`docs/workstation/ui/v2-adaptive/`）
- **同目录配套产物**：
  - [design-tokens.json](design-tokens.json)（机器可读 Token，仅含 `light` / `dark` 两套全局主题 + 独立 `--canvas-bg`）
  - [unified-theme.css](unified-theme.css)（自包含样式表，可直接替换 `hosts/mac/web/app.html` 内联 `<style>` 与 `app.css`）

---

## 1. 背景、主人拍板与架构决策记录（ADR）

### 1.1 主人实机反馈（Mac 桌面版首试）
1. **跨页跳色割裂**：V2.5 按页切换三套主题（第 1 步纯黑暗室 / 第 2 步冷蓝白 / 第 3&4 步暖米白），连续操作时视觉断裂感明显。
2. **第 1 步场景单一**：不能仅覆盖 WB 条带定量，还需支持实验室高频的 **细胞划痕（Wound Healing）**、**Transwell 迁移/侵袭计数** 与 **免疫荧光/免疫组化（IF/IHC）通用测量**。
3. **1 → 2 数据断流**：第 1 步测出的结果写入了 `gray_records.xlsx`（`wb` 角色），但第 2 步 `renderData()` 仅提供 `experiment` / `control` 下拉切换，导致主人「在 1 测出的数据在 2 里完全看不到」。

### 1.2 拍板结论与与 V2.5 的差异
| 决策项 | V2.5 旧方案 | V2.6 拍板方案 | 理由与代价 |
|---|---|---|---|
| 全局色彩体系 | `html[data-scene]` 切换 3 套主题（绿纸墨 / 蓝数据 / 青暗室） | **全站四页统一「清爽浅色科研风」**（单一海蓝主色 `#1A5FA3` + 冷中性白灰），顶栏提供 **全局 `html[data-theme="light" \| "dark"]` 开关**（四页同步切换，写入 `localStorage["labarchive.theme"]`） | 彻底消除跳色；禁止任何 CSS 再按 `data-scene` 切背景、卡片、描边或主色 |
| 看图画布底色 | 整个第 1 步页面变为纯黑 `#0D1016` | **仅第 1 步图像视口垫板保留中性深灰 `--canvas-bg`**（浅色模式 `#1F2227` / 深色模式 `#13161B`），工具栏/上下文条/结果表全部与全站统一 | 中性低饱和深灰不偏色、无眩光，兼顾 WB 灰阶条带、荧光通道与紫染细胞判读 |
| 第 1 步能力范围 | 仅矩形框选测 WB | **四合一科研图像定量台**：WB 条带 / 细胞划痕 / Transwell / IF-IHC 通用测量（共享 ImageJ1 1.54p 无头引擎） | 覆盖主场景；彩色单通道无损提取与新 RPC 待大狗嚼在后台补齐 |
| 1 → 2 → 3 联动 | `wb` 结果表孤立在 `gray_records.xlsx`，不进入第 2 步 | **第 1 步结果表成为第 2 步一等公民数据源**（顶部显式三段切换），支持按分组聚合统计、SVG 出图并直推第 3 步论文动态字段 | 无需用户手动复制粘贴到 Excel，保留原图与 ROI 溯源链 |
| 稿纸颜色 | 第 3 步暖黄宣纸 `#F7F5F0` / `#FFFDF6` | 浅色模式纯白 `#FFFFFF` 配 `#DDE3EC` 细描边，深色模式柔炭 `#1C212A` | 与顶栏、数据表保持一体清爽感，深色模式下不再刺眼 |

---

## 2. 统一视觉规范与 WCAG 2.1 AA 对比度核对

### 2.1 核心色板（与 `design-tokens.json`、`unified-theme.css` 1:1 对齐）
| CSS 变量 | 浅色默认 (`light`) | 深色 (`dark`) | 用途 |
|---|---|---|---|
| `--bg` | `#F4F6F9` | `#111419` | 四页统一主画布背景 |
| `--panel` | `#FFFFFF` | `#181C23` | 顶栏、卡片、表格、弹层主面 |
| `--paper-bg` | `#FFFFFF` | `#1C212A` | 第 3 步论文稿纸承载面 |
| `--soft` | `#EEF1F6` | `#202630` | 表头、分段器槽、参数面板、KPI 卡 |
| `--hover` | `#E4E9F1` | `#29303D` | 控件/表格行悬停底 |
| `--ink` / `--ink-2` / `--ink-3` | `#111827` / `#434E5E` / `#596577` | `#ECEFF4` / `#B0BAC8` / `#909CAE` | 主文 / 次文 / 弱化提示（全部 AA 达标） |
| `--bd` / `--bd-strong` | `#DDE3EC` / `#BDC7D6` | `#2C3442` / `#424E63` | 1px 标准描边 / 输入框与弹层描边 |
| `--accent` / `--accent-fg` | `#1A5FA3` / `#FFFFFF` | `#63B0FF` / `#0B1726` | 唯一全局主色（科研海蓝）及按钮前景色 |
| `--accent-soft` / `--accent-bd` | `#EBF3FB` / `#A8CBEB` | `rgba(99,176,255,0.14)` / `rgba(99,176,255,0.40)` | 激活态柔和底与描边 |
| `--canvas-bg` / `--canvas-mat-inner` | `#1F2227` / `#181B20` | `#13161B` / `#0F1216` | **仅限第 1 步看图画布底衬**（中性低饱和深灰） |
| `--live-fg` / `--live-bg` | `#0D6B4A` / `#E6F6EF` | `#4ADE9E` / `rgba(74,222,158,0.13)` | 动态同步 / 原件已同步 / 自动识别细胞 |
| `--frz-fg` / `--frz-bg` | `#66389E` / `#F3EDFC` | `#CFA2FF` / `rgba(207,162,255,0.13)` | 冻结快照（锁定历史版本） |
| `--draft-fg` / `--draft-bg` | `#8E4B05` / `#FEF4E2` | `#FCD34D` / `rgba(252,211,77,0.13)` | 草稿脏格 / 待刷新 / 重复文献 |
| `--err-fg` / `--err-bg` | `#B0261E` / `#FEECEB` | `#FF8A80` / `rgba(255,138,128,0.14)` | 外部冲突 / 断链 / 误判删除 |
| `--info-fg` / `--info-bg` | `#145B96` / `#EAF3FC` | `#7CC4FF` / `rgba(124,196,255,0.14)` | 引文芯片 / 标定说明 / 已确认版本 |
| `--ok-bg` / `--ok-fg` | `#0D6B4A` / `#FFFFFF` | `#4ADE9E` / `#071A12` | 实心确认/成功按钮（避免深色白字对比度塌陷） |
| `--danger-bg` / `--danger-fg` | `#B0261E` / `#FFFFFF` | `#FF8A80` / `#260806` | 实心危险操作按钮 |
| `--viz-1` ~ `--viz-5` | `#1A5FA3` / `#0D7A5F` / `#B45309` / `#6D3FA8` / `#BE185D` | `#63B0FF` / `#4ADE9E` / `#FBBF24` / `#CFA2FF` / `#F472B6` | SVG 统计图色盲友好分组序列色 |

### 2.2 WCAG 2.1 AA 对比度实算核对表（脚本实测：110/110 通过，0 失败）
> 所有半透明 `rgba(...)` 背景均按实际合成到 `--panel` / `--soft` / 最差白底显微图后计算相对亮度对比度。文字标准 ≥ **4.5:1**，非文字图形/标注 UI 标准 ≥ **3.0:1**。

| 检验分组 | 浅色 (`light`) 对比度 | 深色 (`dark`) 对比度 | 阈值 | 结论 |
|---|---|---|---|---|
| `ink` on `bg` / `panel` / `paper` / `soft` / `hover` | `16.39` / `17.74` / `17.74` / `15.67` / `14.55` | `16.01` / `14.82` / `14.01` / `13.19` / `11.50` | ≥4.5:1 | PASS |
| `ink-2` on `bg` / `panel` / `soft` | `7.79` / `8.43` / `7.45` | `9.41` / `8.71` / `7.75` | ≥4.5:1 | PASS |
| `ink-3` on `bg` / `panel` / `soft` | `5.46` / `5.91` / `5.22` | `6.64` / `6.14` / `5.47` | ≥4.5:1 | PASS |
| `accent` on `panel` / `accent-soft(panel)` / `accent-soft(soft)` | `6.54` / `5.84` / `5.84` | `7.47` / `5.80` / `5.12` | ≥4.5:1 | PASS |
| `accent-fg` on `accent` / `accent-hover` | `6.54` / `8.48` | `7.89` / `9.33` | ≥4.5:1 | PASS |
| `ok-fg` on `ok-bg` / `danger-fg` on `danger-bg` | `6.52` / `6.68` | `10.50` / `8.22` | ≥4.5:1 | PASS |
| `guide-ink` on `guide-bg`（最浅/最深端） | `8.45` | `10.92` | ≥4.5:1 | PASS |
| `live` fg on own bg (`panel`/`soft`) / on `panel` | `5.84` / `5.84` / `6.52` | `7.56` / `6.66` / `9.95` | ≥4.5:1 | PASS |
| `frozen` fg on own bg (`panel`/`soft`) / on `panel` | `6.98` / `6.98` / `8.00` | `6.50` / `5.73` / `8.35` | ≥4.5:1 | PASS |
| `draft` fg on own bg (`panel`/`soft`) / on `panel` | `6.09` / `6.09` / `6.65` | `8.70` / `7.66` / `11.85` | ≥4.5:1 | PASS |
| `error` fg on own bg (`panel`/`soft`) / on `panel` | `5.86` / `5.86` / `6.68` | `5.88` / `5.20` / `7.48` | ≥4.5:1 | PASS |
| `info` fg on own bg (`panel`/`soft`) / on `panel` | `6.31` / `6.31` / `7.08` | `6.81` / `6.00` / `9.11` | ≥4.5:1 | PASS |
| `toast-fg` on `toast-bg` / button on `toast-action` | `14.23` / `8.72` | `12.48` / `8.20` | ≥4.5:1 | PASS |
| `canvas-fg` / `canvas-fg-muted` on `canvas-hud` | `14.17` / `7.83` | `16.23` / `8.73` | ≥4.5:1 | PASS |
| `tool-btn` default / active / add / danger on HUD | `12.01` / `7.89` / `10.60` / `6.91` | `14.07` / `7.89` / `10.60` / `6.91` | ≥4.5:1 | PASS |
| `cell-marker` 补点 `+` / 删误判 `×`（最差纯白显微底图） | `6.48` / `5.10` | `6.48` / `5.10` | ≥4.5:1 | PASS |
| `scaleBar` on `scaleBarBg` | `18.32` | `19.33` | ≥4.5:1 | PASS |
| ROI/标记描边 (`roiActive`/`roiRecorded`/`cellAuto`/`cellManualAdd`/`cellManualDelete`) on `canvas-mat` | `11.27` / `8.50` / `8.98` / `10.34` / `6.24` | `12.26` / `9.25` / `9.77` / `11.25` / `6.79` | ≥3.0:1 | PASS |
| `dataViz` `series1–5` on `panel` | `6.54` / `5.29` / `5.02` / `7.18` / `6.04` | `7.47` / `9.95` / `10.23` / `8.35` / `6.45` | ≥3.0:1 | PASS |

**非纯色双重标识**：所有语义状态必须同时具备「图标/符号 + 中文短语 + 语义色」（如 `● 动态 v2`、`🔒 冻结 v1`、`◐ 草稿未确认`、`+ 补点`、`× 已删误判`）。

### 2.3 排版、布局与切换动效
- **离线字体栈**：UI 使用系统无衬线，论文正文使用 `"Songti SC", "Noto Serif CJK SC", "STSong", Georgia, serif`，所有数值/坐标/表格/统计 P 值强制 `.mono` / `tabular-nums` 右对齐。
- **主题切换 `0ms`**：严禁在 `html/body` 上加长跨明暗 `transition`，防止浅↔深切换出现灰浊中间帧；微悬停 `130ms`，分段切换 `150ms`。
- **响应式断点**：`≤1160px` 隐藏 `.env-tag` 并收窄项目路径；`≤1040px` 四页双栏均自动折叠为单列；`≤760px` 紧凑顶栏隐藏步骤箭头，指标卡 2 列排布。
- **强制铁律**：样式表首条规则固定 `[hidden] { display: none !important; }`；严禁在任何组件中出现外部 URL 或 `@import`。

### 2.4 全局顶栏结构（48px，四页完全一致）
```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ [档] 实验档案 Studio  ~/proj  |  [1 图像定量] → [2 数据与统计] → [3 论文对照] → [4 归档]  |  打开 新建  [☀浅/☾深] 轻引导 ⌘K ↶↷ ●已同步 QA │
└────────────────────────────────────────────────────────────────────────────────────────┘
```
- **文案更新**：第 1 步按钮文案从 `WB 图像定量` 改为 **`图像定量`**（兼容既有 `data-scene-go="wb"` 路由选择器，避免破坏测试钩子）。
- **主题开关**：新增 `.theme-toggle` 双段胶囊（`☀ 浅色` / `☾ 深色`），切换后仅修改 `document.documentElement.dataset.theme` 并同步所有 SVG 图表 CSS 变量；默认 `light`。
- **轻引导条（L2）**：保留风格 C 可一键关闭的轻引导条（默认开启，用浅海蓝渐变 `--guide-bg` 统一全站四页，不再变色）。

---

## 3. 第 1 步「图像定量」四合一工作台规范

### 3.1 总体布局线框（左图 `1.25fr` · 右表 `0.9fr`）
```text
┌──────────────────────────────────────────────────────────┬────────────────────────────────────────┐
│ [WB 条带] [细胞划痕] [Transwell] [IF / IHC]   Engine: IJ1 │ 测量结果表（直连第 2 步）  [N 行] [去统计↗]│
│ 图像[wb-01.png▾] ‹ › | 分组[实验组▾] 标记[0h▾] 通道[灰阶]  │ ┌──────────┬──────────┬──────────┐     │
│ 标定[0.325] μm/px [标定]                                  │ │ 当前模式KPI│  KPI 2   │  KPI 3   │     │
│ ┌──────────────────────────────────────────────────────┐ │ └──────────┴──────────┴──────────┘     │
│ │ HUD: [▭矩形][◌背景][✋移动]      [− 100% +][↻90°][无损]│ │ ┌──────────────────────────────────┐   │
│ │ ░░░░░░░░░ 中性深灰看图底衬 (--canvas-bg) ░░░░░░░░░░░░ │ │ │ ID | 图像 | 分组 | 标签 | 指标 | 动作│   │
│ │ ░░░░░░░ [实验图 + SVG ROI/多边形/细胞标注/掩膜] ░░░░░░ │ │ │ ...                              │   │
│ │ ░░░ [100 μm 比例尺] ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ │ │ │ (点击「定位」恢复画布选区/计数点)   │   │
│ └──────────────────────────────────────────────────────┘ │ └──────────────────────────────────┘   │
│ 参数条: [模式专属滑块/开关]              [主测量按钮]      │ 来源: gray_records.xlsx · 原像素未改    │
│ 缩略图条: [图1·3条] [图2·1条] [图3·0条]                   │                                        │
└──────────────────────────────────────────────────────────┴────────────────────────────────────────┘
```
> 只有 `.img-canvas-mat` 内部是中性深灰 `--canvas-bg`；外层卡片、模式分段器、上下文条、参数面板、缩略图条与右侧结果表全部跟随全局 `light` / `dark` 主题。

### 3.2 四种定量模式的工具栏、画布交互与计算口径

| 模式 ID | 工具栏（`.canvas-hud`） | 画布交互细节 | 参数条（`.quant-params`） | 右侧 KPI（3 张） |
|---|---|---|---|---|
| **`wb`**<br>WB 条带定量 | `矩形框选` (`rect`)<br>`背景采样框` (`bg-rect`)<br>`移动/缩放` (`pan`) | 拖拽矩形 ROI（黄实框 `#FACC15` + 黑外描边）；已测条带保留青虚框 `#5BC0F8`；背景框为琥珀点虚框；双击结果行高亮并定位对应泳道 | 角色选择（`目的蛋白` / `内参基准` / `背景`）；「扣除背景（Mean × Area）」开关；「计算内参比值」开关；主按钮「测量 ROI 并追加记录」 | 已测条带数 / 当前净 IntDen / 相对内参比值 |
| **`wound`**<br>细胞划痕 | `多边形手绘` (`polygon`)<br>`阈值自动识别` (`auto-wound`)<br>`清空选区` (`clear`) | 单击依次落下顶点（黄色虚线预览），**≥3 点时首点变绿脉冲提示闭合**（`.poly-vertex.is-close-target`），双击或点击首点闭合；闭合后支持拖顶点微调；`auto-wound` 调用 ImageJ1 阈值生成半透明红/青掩膜叠加 | 时间点快捷胶囊（`0h` / `12h` / `24h` / `48h`）；阈值双滑块（`low`/`high`）；反转掩膜开关（适配亮场白缝 / 荧光黑缝）；掩膜不透明度；「计算面积与愈合率」 | 基准(0h)面积 / 当前划痕面积 / 愈合率 `(A0−At)/A0 × 100%` |
| **`transwell`**<br>迁移/侵袭 | `一键自动数细胞` (`auto-count`)<br>`手动补点 +` (`add-point`)<br>`点击删误判 ×` (`del-point`)<br>`限定框` (`rect`) | 一键调用 `ParticleAnalyzer` 返回质心，渲染**绿圆环**（`.cell-marker.is-auto`）；切到 `add-point` 单击空白漏检细胞落下**琥珀 `+` 圆点**；切到 `del-point`（或直接点击已有绿点）切换为**红虚线 `×` 排除态**（可再点恢复，不丢自动识别记录）；纯白亮场下标记内部自带深色半透明衬底以保 AA 对比度 | 阈值滑块（`low`/`high`）；最小/最大细胞面积（`minSize` / `maxSize`，`px²` 或 `μm²`）；实时计数芯片：`自动 N · 补点 +M · 删误判 −K · 净计数 = N+M−K`；「保存当前视野计数」 | 已录视野数 / 当前净计数 / 当前组均值 ± SD |
| **`if_ihc`**<br>IF / IHC 与通用测量 | `矩形` (`rect`) / `椭圆` (`oval`) / `多边形` (`polygon`)<br>`两点拉尺标定` (`ruler`)<br>`阈值掩膜预览` (`mask-toggle`) | 通道分段器切换 `灰阶` / `R` / `G` / `B`（明确徽章「无损视图提取，不改原图」）；`ruler` 模式拖拽两点输入真实长度（如 `100 μm`）自动反算 `μm/px`；左下角实时渲染比例尺角标（未标定时标注 `px · 未标定`） | 通道胶囊（灰/R/G/B）；阳性阈值双滑块（`low`/`high`）；掩膜叠加色（红/青）；物理标定 `μm/px` 输入框；「测量并追加记录」 | ROI 面积（`px²`/`μm²`） / 阳性面积占比 `%` / 平均荧光强度 |

**显示与测量分离铁律（继承 `editors/image/README.md`）**：亮度、对比度、窗宽窗位、`90°` 视图旋转和通道预览仅更新预览层，不改变原始像素散列 `rawPixelHash` 与文件字节；HUD 右侧常驻 `原像素未改动` 状态胶囊。

### 3.3 右侧结果表列名规范与统一底层 Schema
为了既方便各模式看懂专业列、又能让第 2 步统一聚合，底层 `gray_records.xlsx`（或向后兼容扩展版 v2 工作表）保留前 5 个既有基础列兼容旧文件，并按统一扩展字段呈现：

- **统一核心字段**：`rowId`（记录ID）| `mode`（`wb`/`wound`/`transwell`/`if_ihc`）| `imageFile`（图像文件）| `group`（分组）| `label`（时间点/泳道/视野）| `channel`（`gray`/`r`/`g`/`b`）| `roiType`（`rect`/`oval`/`polygon`/`full`）| `primaryMetric`（主指标键）| `primaryValue`（主指标值）| `unit`（单位）| `included`（纳入统计，布尔）| `rawPixelHash` | `imageVersion`
- **各模式右侧结果表默认可见列**：
  - **WB 条带定量**：`记录ID` | `图像` | `分组` | `泳道/条带` | `角色(目的/内参/背景)` | `面积(px)` | `灰度均值` | `IntDen` | `扣背景净值` | `内参比值` | `定位/删除`
  - **细胞划痕**：`记录ID` | `图像` | `分组` | `时间点` | `方式(多边形/阈值)` | `划痕面积` | `基准面积` | `愈合率(%)` | `阈值` | `定位/删除`
  - **Transwell**：`记录ID` | `图像` | `分组` | `视野` | `自动识别` | `补点(+)` | `删误判(−)` | `净细胞数` | `过滤条件` | `定位/删除`
  - **IF / IHC 通用**：`记录ID` | `图像` | `分组` | `视野` | `通道` | `ROI 类型` | `面积` | `阳性占比(%)` | `平均强度` | `IntDen` | `标定` | `定位/删除`

### 3.4 第 1 步全状态规范
- **无项目 / 无图像**：居中空态引导「打开项目文件夹」或「添加 PNG/TIFF 实验图」。
- **加载 / Engine 启动中**：画布中央半透明进度提示（`ImageJ1 无头引擎启动中…`），测量按钮置 `disabled`。
- **引擎不可用 / 文件损坏**：保留中性灰框，内嵌 `.error-line` 明确原因（如缺 `构建/imagej/` 资产、多页 TIFF 未支持），禁止弹窗卡死，原图字节不动。
- **彩色图尚未支持单通道提取时（过渡期降级）**：在 `R/G/B` 胶囊上标示 `待后台启用` 提示，不静默返回错误灰阶。
- **无标定物理单位**：面积列明确写 `px²` 与 `(未标定)` 弱化标签，绝不伪造 `μm²`。
- **只读模式**：禁用测量追加与编辑按钮，允许只读查看已有选区与结果表。

---

## 4. 第 1 步 → 第 2 步 → 第 3 步数据流与统计规范

### 4.1 真实数据流拓扑
```text
[1 图像定量]                       [2 数据与统计]                         [3 论文对照]
  ImageJ1 测量 / 划痕 /              顶部数据源切换:                        正文动态字段芯片
  Transwell / IF-IHC                ① ● 图像定量结果 (直连第 1 步 · N 行)  ● P = 0.0213 (v2)
        │                           ② 实验组工作簿 (实验组.xlsx)                  ▲
        ▼                           ③ 对照组工作簿 (对照组.xlsx)                  │ 显式发布
  gray_records.xlsx (草稿态)  ───►  原地编辑 + 纳入/排除勾选 + 分组聚合  ────────┘
        │                           (2 组: t 检验 / Welch；≥3 组: ANOVA 槽位)
        │                           右侧: 指标卡 + 纯内联 SVG 统计图
        └─── 溯源元数据: imageFile / roi / rawPixelHash ──► 轻浮溯源卡 ◄── 🔒 冻结快照 (仅显式升级)
```

### 4.2 第 2 步「数据与统计」布局线框
```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ 数据源: [● 图像定量结果 (直连第 1 步) 6] [实验组工作簿] [对照组工作簿]                  │
│ 模式筛选: [全部▾]  指标列: [净细胞数▾]  ·  溯源: 2 组 / 6 样本 / 0 排除   [设为论文统计源] │
├───────────────────────────────────────────────┬────────────────────────────────────────┤
│ 左侧 · 原地可编辑数据表 (.work-table)          │ 右侧 · 统计检验与 SVG 图表卡片          │
│ [✓] ID | 图像 | 分组 | 视野 | 净细胞数 | 定位  │ 检验: 独立双样本 t 检验  [□ Welch 校正] │
│ [✓] R1 | t1   | 对照 | F1   |     142  | ↗    │ ┌──────────┬──────────┐              │
│ [✓] R2 | t2   | 对照 | F2   |     156  | ↗    │ │ 对照 n/均值│ 实验 n/均值│              │
│ [✓] R3 | t3   | 实验 | F1   |     238  | ↗    │ ├──────────┼──────────┤              │
│ [ ] R4 | t4   | 实验 | F2   |     261  | ↗    │ │ t / df   │ 精确 P / CI│              │
│                                               │ └──────────┴──────────┘              │
│ (改动单元格琥珀高亮；取消勾选即 excluded 重算)  │ ┌────────────────────────────────────┐ │
│                                               │ │ 图型: [柱状+散点] [箱线/点] [折线]   │ │
│                                               │ │     [ 内联 SVG 统计图 + 显著性括号 ] │ │
│                                               │ └────────────────────────────────────┘ │
└───────────────────────────────────────────────┴────────────────────────────────────────┘
```

### 4.3 关键规则
1. **默认视角**：若第 1 步 `gray_records.xlsx` 已有有效记录（`rows.length > 0`），进入第 2 步默认优先高亮提示或直开「图像定量结果（直连第 1 步）」（同时一键切换回 `实验组工作簿` / `对照组工作簿`）；若无记录，展示居中引导并提供「前往第 1 步测量」按钮。
2. **三态样本管理**：每行前置「纳入统计」复选框，直接对齐 `workers/stats/ttest.py` 已有的 `value / excluded / empty` 三态；排除行添加 `.is-excluded`（降低透明度并加删除线），即时触发重算。
3. **分组与检验自适应**：
   - 恰好 **2 个有效组**：直接走 `StatsEngine` 真实双样本 t 检验（支持 `Welch 方差校正`），展示 `n`、`均值 ± SD`、`t`、`df`、`精确 P 值`（界面默认 6 位有效数字，悬停 title 展示 `toPrecision(12)`）、`95% CI` 与星号（`ns` / `*` `<0.05` / `**` `<0.01` / `***` `<0.001`）。
   - **≥3 个有效组**：明确展示多组均值 ± SD 卡片与柱状散点图，检验徽章显示 `One-way ANOVA 待后端扩展`（不伪造 F 值 / P 值），同时允许用户临时勾选任意 2 组立即执行真实 t 检验 / Welch。
   - **<2 个有效组或零方差**：显示友好提示与虚线空图占位，禁用「设为论文统计源」按钮并保留旧统计结果不静默覆写。
4. **纯内联 SVG 统计图规范（零第三方图表库）**：
   - 统一使用 `viewBox="0 0 420 240"` 响应式 SVG，所有颜色走 `--viz-1..5`、`--viz-grid`、`--viz-axis`、`--viz-errbar`，**切换浅/深主题零重绘瞬时适配**；
   - 默认推荐：`柱状图 + 个体散点 + ±SD 误差棒 + 显著性括号`；划痕模式存在 ≥2 个时间点时自动推荐 `划痕愈合率时间折线图`（X 轴 `0h / 24h / 48h`）；
   - 个体散点支持 `<title>` 原生提示（样本 ID、图像名、精确值），点击散点可高亮左侧对应表格行。
5. **同步第 3 步论文**：
   - 当统计源设为 `quant` 时，`mac_bridge` 发布新的 `analysis_binding`（`inputRefs` 携带 `gray_records.xlsx` 具体行范围及 `mode/metric`）；
   - 第 3 步动态芯片自动更新（`● 动态 vN`），**冻结快照（`🔒 冻结 vK`）保持不变**直至用户显式点击「升级冻结快照」；
   - 轻浮溯源卡展示完整四级血缘：`原图 (ImageJ1 + rawPixelHash) → gray_records.xlsx 行号 → 统计版本 vN → 论文动态字段`。

---

## 5. 给大狗嚼的 RPC 接口扩展建议表（对照 `runtime/mac_bridge.py` 现状）

> 经核实：`adapters/imagej/engine.py` 现已具备 `measure_roi`（矩形/椭圆/多边形）、`threshold`、`particle_analysis`、`set_calibration`、`render_display`；`editors/image/session.py` 已有对应编排；`workers/stats/engine.py` 目前仅支持独立双样本 t 检验（含 Welch），尚无 One-way ANOVA；`ImageJHelper` 当前仅接受 8/16 位灰阶 `ByteProcessor/ShortProcessor`。以下为最小无破坏扩展建议：

| RPC 方法 | 状态 | 请求参数建议 | 返回核心字段与说明 |
|---|---|---|---|
| `image.open` | **扩展** | `{path, mode?, channel?}` | 在现有返回上补充 `isColor`, `channels`, `activeChannel`, `calibration`, `pixelRange`, `displayParams`；待 `ImageJHelper` 支持彩色图无损单通道提取 |
| `image.set_channel` | **新增** | `{channel: "gray"\|"r"\|"g"\|"b"}` | 不修改原图字节，返回新 `previewDataURL`, `channel`, `rawPixelHash`, `changedRawPixels: false` |
| `image.set_display` | **新增** | `{windowLow?, windowHigh?, brightness?, contrast?, rotation?, invert?}` | 复用 `ImageSession` 显示层与 `render_display`，返回 `previewDataURL`, `displayHash`, `changedRawPixels: false` |
| `image.set_calibration` | **新增** | `{pixelWidth, pixelHeight, unit: "um"\|"mm"\|"px"}` | 包装 `ImageJEngine.set_calibration`，返回 `calibration`, `rawPixelHash` |
| `image.roi` | **扩展** | `{type?: "rect"\|"oval"\|"polygon", x?, y?, width?, height?, points?: [[x,y],...], role?: "target"\|"reference"\|"background"}` | 省略 `type` 时完全兼容现有矩形 `x/y/width/height`；`polygon` 透传至 `ImageJEngine.measure_roi` |
| `image.threshold_preview` | **新增** | `{low, high, invert?, channel?, maskColor?: "red"\|"cyan"}` | 包装 `ImageJEngine.threshold` 并生成半透明掩膜 PNG `maskDataURL`，返回 `aboveCount`, `belowCount`, `percentArea`, `aboveMean`, `belowMean` |
| `image.particle_count` | **新增** | `{low, high, minSize?, maxSize?, roi?, channel?}` | 包装 `ImageJEngine.particle_analysis`，返回 `count`, `particles: [{id, x, y, areaPx, areaUm2}]`, `summary` |
| `image.measure` | **扩展** | `{mode, group, label, channel?, role?, roi?, threshold?, manualAdds?, excludedParticleIds?, baselineRowId?}` | 计算 WB 扣背景/内参比值、划痕愈合率、Transwell 净细胞数或 IF/IHC 阳性占比；写入统一 `gray_records.xlsx`（保留 A–E 兼容列或升级 sheet v2）并标记草稿态 |
| `quant.records` | **新增** | `{mode?, group?, includeExcluded?}` | 供第 1 步与第 2 步直连读取结构化记录列表、可用模式与指标清单 |
| `quant.edit_row` / `quant.delete_row` | **新增** | `{rowId, patch}` / `{rowId}` | 支持第 2 步原地编辑分组/标签/数值/纳入状态（`included`），入撤销栈，重算统计并同步第 3 步 |
| `stats.set_source` | **新增** | `{kind: "workbooks"}` 或 `{kind: "quant", mode, metric, groups?, excludedRowIds?}` | 切换当前统计与论文动态字段绑定的数据源，调用 `_stats_sync()` 与 `_document_publish_current()` |
| `stats.view` | **扩展** | `{}` | 在现有字段上补充 `source`, `availableSources`, `availableMetrics`, `groups: [{name, n, mean, sd, sem, values, rowIds}]`, `ci95`, `chartData`, `anova: null \| {status: "unsupported"}` |

> **安全边界提示**：所有新方法仍走项目根校验（`_project_child`）、禁止符号链接越界、禁止原图写入；`gray_records.xlsx` 修改先落草稿态，遵循现有「保存草稿 → 确认版本 → 自动备份并原子提交」三步安全归档流。

---

## 6. 前端接入与验收清单

### 6.1 `hosts/mac/web/` 最小接入要点（供后续施工）
1. 移除 `app.html` 中的 V2.5 内联 `<style>`，改由 `unified-theme.css` 作为唯一主样式表加载（保留 `[hidden] { display: none !important; }` 在首行）。
2. 将 `<html lang="zh-CN" data-scene="paper">` 改为 `<html lang="zh-CN" data-theme="light">`，不再依赖 `document.documentElement.dataset.scene` 换色。
3. 顶栏增加 `.theme-toggle` 双段开关，第 1 步按钮文本由 `WB 图像定量` 改为 `图像定量`（保留 `data-scene-go="wb"`）。
4. 论文单栏态（`splitPaper === false`）使用 `.work-grid.is-solo`（注意**不要**把无 `is-split` 的 `.work-grid` 自动塌缩为单列，以免影响第 2 步双栏布局）。
5. 保留既有 IME 组合守卫：`compositionstart`/`compositionend` 驱动 `#foot-ime`，所有全局快捷键首行判断 `if (event.isComposing || event.keyCode === 229) return;`。
6. 快捷键补充（非输入框内）：`T`（可选）切换浅/深主题、`1–4` 或 `⌘K` 切四步、`M` 执行当前模式测量、`Esc` 退出多边形绘制或分层关闭浮层。

### 6.2 静态校验结果与未验证项声明
- **已验证（静态脚本）**：
  - `design-tokens.json` JSON 解析通过；严格仅含 `light` 与 `dark` 两套全局主题，无 `scenes` 字段；独立提供 `canvas.bg`；
  - `unified-theme.css` 顶行声明 `[hidden] { display: none !important; }`、花括号配平、零 `data-scene` 选择器、零外部 URL/`@import`；
  - Light `82` 个变量与 Dark `73` 个主题变量（外加 `9` 个跨主题字体/圆角常量 = `82`）与 JSON 1:1 匹配；`78` 处 `var(--*)` 引用全部有定义；
  - **WCAG 2.1 对比度核对：浅色 `55/55` 通过、深色 `55/55` 通过，总计 `110/110` 全部通过（0 失败）**。
- **未验证（须大狗嚼落地后实机补验）**：
  - 未启动浏览器或 Mac `.app` 弹窗验证实际 WKWebView 渲染、滚动、焦点环、DPI 缩放与主题切换手感；
  - 彩色图像无损单通道提取、`One-way ANOVA` 后端计算及 `quant.*` RPC 尚未在 `ImageJHelper` / `StatsEngine` / `mac_bridge.py` 中实现与联调；
  - 多边形闭合顶点拖拽、Transwell 大图千级细胞标注点性能与缩略图缓存未做实机基准测试。
