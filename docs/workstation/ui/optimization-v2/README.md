# 实验档案科研工作站 · 测试网页体验诊断与 V2 优化预览（唯一正式入口）

- **交付日期**：2026-12-17
- **回应问题**：主人反馈 V1 测试网页「用起来很奇怪、界面很繁琐、逻辑有些混乱」
- **唯一入口**：双击打开本目录下的 **[index.html](index.html)**，即可一键切换体验三个风格预览，并在顶栏直接查阅问题诊断与优化方案（不改动原有 V1 文件）。

---

## 一、一句话结论

V1 之所以显得繁琐和混乱，是因为**把“工程师验收清单里的所有面板、状态开关与内部术语”一次性摊在了首屏，同时存在 `[hidden]` 失效导致输入法黄牌常亮、S2 6 栏挤压裁切、表格不能直接双击改数、跨窗格重绘导致双击失效、右侧面板和保存按钮在切场景后失联等真实缺陷**。

V2 的核心做法是**做减法 + 说人话 + 真联动**：把 ≥82% 的屏幕面积还给数据与论文，把所有操作做成所见即所得，并提供以下三种风格迥异的离线预览，方便主人直接点开试手感并拍板方向。

---

## 二、文件索引

| 文件 / 目录 | 说明 |
|---|---|
| [index.html](index.html) | **唯一统一预览入口**：一键切换风格 A / B / C，内置「诊断与方案速览」抽屉，并附完整文档链接与新窗口打开按钮 |
| [DIAGNOSIS.md](DIAGNOSIS.md) | **体验诊断报告（说人话）**：汇总代码逐行走查与历史 Chromium 实测发现的 7 大根因（含 P0 `[hidden]` 输入法黄牌误报、6 栏挤压裁切、双击失效与假联动等） |
| [OPTIMIZATION-PLAN.md](OPTIMIZATION-PLAN.md) | **全面优化方案（主人 + 开发双视角）**：三句话总览、减法清单、旧 vs 新操作步数对比、三层信息架构线框、人话状态映射表与三种风格选型建议 |
| [preview-a/index.html](preview-a/index.html) | **风格 A · 极简聚焦型**：像现代写作/笔记工具，一屏一件事、零常驻侧栏、原地气泡溯源、嵌入式活数据卡 |
| [preview-b/index.html](preview-b/index.html) | **风格 B · 科研工作台型**：左窄文件树 + 固定双栏（左改右看、永不乱跳）+ 真实可拖拽 WB 选框 + 暗色模式 + 底部可折对比栏 |
| [preview-c/index.html](preview-c/index.html) | **风格 C · 任务卡片向导型**：顶部 4 步进度条（选文件 → 改数据 → 核对自动刷新与定稿 → 安全保存/冲突对比），零学习成本 |

---

## 三、如何本地打开

所有页面均为**零外链离线网页**（无 CDN、无外部字体、无需安装任何软件）。推荐直接双击统一入口：

- **统一入口（推荐）**：`/Users/fengtong/Documents/LabArchive-Workstation/docs/workstation/ui/optimization-v2/index.html`

也可以单独双击任意风格文件：
- 风格 A：`/Users/fengtong/Documents/LabArchive-Workstation/docs/workstation/ui/optimization-v2/preview-a/index.html`
- 风格 B：`/Users/fengtong/Documents/LabArchive-Workstation/docs/workstation/ui/optimization-v2/preview-b/index.html`
- 风格 C：`/Users/fengtong/Documents/LabArchive-Workstation/docs/workstation/ui/optimization-v2/preview-c/index.html`

建议 1 分钟体验路径：
1. 切换「实验组 / G1.xlsx」与「对照组 / G1.xlsx」，感受同名文件隔离；
2. 直接点击表格里的数字（如把 `B4` 从 `3` 改成 `6`），观察统计图与论文中的绿色 P 值同步刷新（`0.02131 → 0.28786`），而紫色锁定定稿纹丝不动；
3. 点「保存」查看改动清单，并点「体验：假如原文件在外部被改了」查看左右并排差异对比与三选一安全处理；
4. 在风格 B 中点击左侧「WB 条带定量」，按住鼠标**真实拖动黄色选框**，按 `M` 记录到右侧表格、点表行跳回原图，或切换「暗色模式」。

---

## 四、验证记录与未验项

### 已执行验证（全部通过，退出码 0）
1. **JS 语法、无头模拟启动与 `[hidden]` 防泄漏检查**（Node v24 `vm.Script` + 隔离轻量 DOM 桩，无弹窗、零外部依赖）：
   - `index.html`、`preview-a/index.html`、`preview-b/index.html`、`preview-c/index.html` 全部通过语法校验与模拟 DOM 启动，无 JS 运行时报错，全部包含 `[hidden] { display: none !important; }` 防误显规则；
   - 三套预览内嵌 `tTest` 算法全部通过 `PLAN.md` Q01 精确数值基准（`B4=3 → P=0.02131`，`B4=6 → P=0.28786`，误差 `≤ 1e-10`）。
2. **零外部资源与本地链接检查**（Python 扫描 `optimization-v2/` 全目录）：
   - 外部 HTTP/HTTPS 链接数：`0`
   - HTML `href`/`src` 与 Markdown 相对链接缺失数：`0`
3. **收敛与只读范围核验**（`git status --short`）：
   - 已彻底删除重复目录 `docs/workstation/ui-redesign-v2/`；原 V1 文件、`PLAN.md`、`工作台.html`、`tasks.json`、`STATUS.md`、`HANDOFF.md` 均零改动。

### 未验项（如实披露）
- 本机无独立无头浏览器驱动且按纪律不弹可见桌面窗口，因此**未对最终收敛后的 `optimization-v2/` 四个 HTML 执行真实桌面浏览器像素截图、触控板拖拽手感与系统原生中文输入法实机组合测试**；请验收方或主人双击 `index.html` 直接实测手感。
