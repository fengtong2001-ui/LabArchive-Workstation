# V0.5.1-UX-CLARITY 验收证据（正式版 v0.5.1 · 构建 37）

## 落地摘要（4 项 P1 + 5 项 P2）

1. **P1-1 按实验模式隔离当前图像**（`hosts/mac/web/app.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 维护独立 `modeImageMap: { wb, wound, transwell, if_ihc }`（项目切换时重置），切到划痕 / Transwell / IF-IHC 若未选过图不再悄悄沿用 WB 图像，展示模式空态卡与「从项目图片选择 ▾（复用缩略图预览）」「从访达导入新图…」双入口；已选图时标出 `当前模式：… · 文件名` 与「更换图片 ▾」。
   - 修复 `fileSelect()` 空值占位选项（`— 请选择图片 —` / `— 请选择 .docx —`），并将 `modePickOpen/modePickItem/modePickImport` 提到全局 picker 关闭逻辑之前避免切换闪烁。
2. **P1-2 WB 下一步语义透明 + 默认就地更新不克隆重复表图**（`runtime/mac_bridge.py`、`hosts/mac/web/app.js`）：
   - `wb_slot.send_to_prism` 新增 `saveAsNew`（默认 `false`）：重复发送默认按 `targetTableId`/配对条件就地更新既有表，复用既有 `analysisId` 与 `graphId`（仅更新数据与分析，零克隆副本）；传 `saveAsNew=true` 时才另存新表新图。
   - `_sanitize_wb_notebook` 完整保留 `sentState`（内容指纹 `digest` 与已关联表/分析/图 ID），底栏与顶栏主按钮严格区分 4 态：`直接进入数据与统计 →` / `生成表和图并进入统计 →` / `进入数据与统计 →`（未改动时纯跳转零新建）/ `更新已有表图并进入 →`（已改动时就地更新，并附「另存为新表」次级按钮）。
3. **P1-3 Prism 左侧目录可读性与检索**（`runtime/prism_workspace.py`、`hosts/mac/web/prism.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 统计分析默认生成可读中文名（如 `Welch t 检验 · 表名`）并记录 `updatedAt` 时间戳；每条表/分析/图表/拼版下增设精简副标题（来源表 + 时间），悬停展示未截断全称。
   - 新增顶部实时过滤搜索框 `#p-tree-search`（不丢焦点，支持一键清空）与安全删除确认弹窗（`askDelItem` → `确认删除` → `delItem`，不阻塞无头环境且兼容既有直接删除测试）。
4. **P1-4 第 2 步与第 3 步 P 值绑定与同步对齐**（`hosts/mac/web/prism.js`、`hosts/mac/web/app.js`）：
   - 第 2 步分析卡片头部与底栏显式展示分析名与来源表（自动去重避免重复表名）。
   - 第 3 步静默预取 `prism.workspace`（`skipPreview: true` + 项目引用一致性守卫），顶部新增「当前绑定统计来源」下拉框与同步状态徽标（已同步绿标 / 待重算或第 2 步有更新黄标 + 一键「同步到论文」按钮）；右侧动态 P 值卡明确标注来源与联动状态，冻结快照独立标示。
5. **P2-1 / P2-2 非 WB 模式左图右参同屏 + 放大 ROI 手柄与撤销/重置**：
   - 划痕 / Transwell / IF-IHC 宽屏（`>= 1060px`）自动切为左图右参两栏布局，窄屏优雅回落；WB 传统模式保持 `class="image-layout"` 零尾随空格。
   - ROI 叠加层增加 8 方向 `≥ 18×18 px` 透明热区手柄（视觉白芯蓝框清晰），画布下方附单行操作提示，参数栏顶部提供「撤销 ROI」与「重置测区」。
6. **P2-3 第 3 步 DOCX 细分空状态与直接入口**（`hosts/mac/web/app.js`、`runtime/mac_bridge.py`、`hosts/mac/HostApp.swift`）：
   - 细分 3 类空状态（无 `.docx` / 空段落 / 不支持格式或解析失败），新增 `host.importDocx`、`project.import_docx` 与 `document.create_blank`（不覆盖既有文件）。
7. **P2-4 第 4 步三步归档状态化 + 保留双云同步卡**（`hosts/mac/web/app.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 三步归档升级为带 `已完成 ✓ / 当前可执行 ● / 需先完成上一步 ○` 的有序步骤卡，明确每步前置条件与预期改动（保留 `.labarchive_workstation` 说明与下方 `系统云盘` + `WebDAV 手动同步` 双卡）。
8. **P2-5 全局可读性与单行轻引导**：
   - 浅色 `--ink-3: #475569`、深色 `--ink-3: #b0bccb`（满足 WCAG AA 清晰度），常用按钮 `min-height: 28px`；顶部单行引导条改为「目标 → 下一步 → 完成标志」简洁表达，保留欢迎页极简新图标。

## 校验结果（全部保留既有能力与红线）

| 检查项 | 结果 |
| --- | --- |
| `tests/mac_app/run_tests.py`（`0.5.1` 构建 `37` + 无头 Edge 新截图） | `PARTIAL`（exit `2`，仅因 `MAC-APP-13: isolated NSPasteboard SKIPPED`；6,982 项 Python 断言、109 项真实无头 Edge 检查、362 项受保护基线零变动、42 项热中位全部低于上限、无残留 Edge 进程） |
| `V0.5.1-UX-CLARITY` 后端专项 | `PASS`（重复发送零克隆并复用 `tableId`/`analysisId`/`graphId`，`saveAsNew=true` 新建副本，中文默认分析名 + `updatedAt`，空白 `.docx` 防覆盖，`sentState` 持久化） |
| `tests/mac_app/cloud_sync_checks.py` | `PASS`（exit `0`） |
| `tests/mac_app/export_fix_checks.py` | `PASS`（exit `0`，5/5） |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`，`1.54p`，`jdkPackaged=false`） |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） |
| `codesign --verify --strict` | `PASS`（exit `0`） |
| `tools/arch/check_deps.py` | `PASS`（exit `0`，317 文件 / 0 违规） |
| `docs/workstation/check.py --sync` + `check.py` | `PASS`（exit `0`，53 tasks / 104 cases） |
| `node --check`（4 份 JS） | `PASS`（exit `0`） |
| 包体资产 | `AppIcon.icns`、`helper-v2`、`cloud_sync.py`、`webdav_sync.py` 均在包内，无 `jdk-21` |

详见 [01-run-tests.txt](01-run-tests.txt) 与 [01-run-tests.json](01-run-tests.json)。

## 强制肉眼审图截图（纯合成数据，相对路径）

- [ux-01-mode-isolation-sidebyside.png](screenshots/ux-01-mode-isolation-sidebyside.png)：划痕模式隔离选图后左图右参同屏、8 方向放大手柄、`撤销 ROI` / `重置测区` 与单行提示。
- [ux-02-prism-sidebar-search-cn.png](screenshots/ux-02-prism-sidebar-search-cn.png)：左侧中文分析名、来源与时间副标题、顶部筛选搜索框与去重后的来源标签（`P = 0.5108`）。
- [ux-03-paper-p-binding-and-empty.png](screenshots/ux-03-paper-p-binding-and-empty.png)：第 3 步顶部统计来源下拉框与同步状态条，与第 2 步、动态 P 值卡及 DOCX 动态字段四处一致（`P = 0.5108`）。
- [ux-04-step4-archive-and-cloud.png](screenshots/ux-04-step4-archive-and-cloud.png)：第 4 步三步归档状态/前置/预期改动卡片与下方系统云盘 + WebDAV 手动同步双卡完整协调。

## 诚实说明的未验证项

- 本次全程无头验证，未启动可见 `.app` 窗口，无真实 WKWebView 原生 `NSOpenPanel`（导入 `.docx`）、真实 Finder/Dock 图标缓存与硬件中文 IME 核验。
- 未执行隔离 `NSPasteboard` 剪贴板测试（`MAC-APP-13: isolated NSPasteboard SKIPPED`）。
- 第 3 步 3 种细分 DOCX 空状态与「无图」模式空态已通过逻辑/DOM 检查，未单独另存额外截图（4 张截图按要求聚焦指定状态）。
