# MAC-APP-08（v2.11.0 · 构建号 10）交付与验收证据

## 一、核心落地内容与 5 项实战防错优化

1. **数据层追加 `AP..AS` 扩展列（100% 向后兼容旧项目）**：
   - 保持 `gray_records.xlsx` 既有列 `A..AO` 顺序与语义不变，从 `AP` 起追加：`AP` 泳道号（`laneIndex`）、`AQ` 条带角色（`proteinRole`：`target` / `internal`）、`AR` 蛋白名称（`proteinName`）、`AS` 膜组名称（`blotId`）。
   - **重要顺手排雷**：实测回归抓出 `measurement_delete` 原先硬编码平移 `A..AO`，未覆盖 `AP..AS` 会导致重测覆盖删除后残留旧蛋白/膜组列并造成错位；已修正为 `A..AS`（完整保留单次粘贴极速删除优化，5 连删 `23.41 ms`）。
   - 旧版无 `AP..AS` 列的记录表与既有 `referencePeak` / `peakAUC` 单图路径 100% 兼容。
2. **单一真源配对与归一化模块 [wb_pairing.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/wb_pairing.py)**：
   - 架构铁律：所有比值与归 1 均在配对预览、统计与同步 Prism 时**动态计算**，绝不向 `gray_records.xlsx` 写入 `foldChange` / `normRatio` 派生重复行。
   - `summarize_wb_blots`：聚合各 `(blotId, proteinRole, proteinName)`，输出 `wbBlots`、`wbSuggestedPairs`（自动识别磷酸化/总蛋白配对，如 `p-AKT / Total-AKT`）与 `blotLaneTemplates`。
   - `pair_normalize_wb`：严格按 `(blotId, laneIndex)` 一一配对，复用 `gel_profile.safe_relative_ratio`；对缺配对泳道、重复泳道、内参 `<= 0`、缺失对照组均显式告警/阻断，绝不静默错位；支持 `fold_change_per_blot`（推荐默认，消除多膜曝光批次差）、`fold_change_global` 与 `ratio`；每条配对携带完整双源 `sourceRef` 溯源。
   - 新增只读 RPC `image.wb_pair_preview`（已同步注册至 [mac_bridge.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/mac_bridge.py) 与 [HostApp.swift](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/HostApp.swift) 白名单，15 条 `prism.*` 契约数量保持不变）。
3. **Prism 同步与论文动态 P 值联动（[prism_workspace.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/prism_workspace.py)）**：
   - `METRIC_PRIORITY["wb"]` 首位保持 `peakAUC`；复用 `normRatio`（`WB 内参比值（目的/内参）`），新增 `foldChange`（`WB 相对表达量（对照组归 1）`）。
   - `prism.table.import_image` 扩展可选 `wbPair` 参数，支持一膜多靶共用同一内参批量生成独立 `ColumnTable`（如 `CD146 / GAPDH（相对表达量）`、`Bax / GAPDH（相对表达量）`），表元数据以 `(targetProtein, internalProtein, blotIds, normalizationMode)` 隔离，绝不互覆或覆盖旧 `WB 波峰定量` 表。
   - 完整走 `Workspace.call` → `sync()` → `inputDigest` → `refresh_binding()`，第 3 步论文动态 P 值自动联动，冻结快照纹丝不动。
4. **第 1 步 & 第 2 步前端交互与 5 项防错优化（[app.html](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.html)、[app.css](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.css)、[app.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.js)、[prism.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/prism.js)）**：
   - **优化 1（文件名自动识蛋白与内参）**：切换/打开 WB 图片自动识别 `gapdh / actin / tubulin / lamin / vinculin / hsp90 / histone / 内参` 并填规范名，否则预选目的蛋白并提炼蛋白名（随时可手改）；切「内参」时提供 `GAPDH / β-Actin / α-Tubulin / Lamin B1` 一键胶囊。
   - **优化 2（泳道号平移 + 自动沿用分组 + 上下缩略图对齐）**：条带表新增可编辑「泳道」列、`泳道 −1 / +1 / 顺延重排` 工具；切换至已有分组的膜组自动沿用 `{laneIndex -> group}` 并显示提示条；配对预览弹窗顶部上下并排显示目的/内参条带本地 PNG 缩略图（零外部链接）。
   - **优化 3（重测防重影确认）**：写入命中同 `blotId + proteinName` 旧记录时返回结构化冲突并弹窗二选一：「覆盖更新该蛋白（推荐）」或「另存为新膜组（自动递增 `膜组 2`）」。
   - **优化 4（配对前临时勾除破损/气泡泳道）**：配对预览表每行支持取消勾选，实时调 `image.wb_pair_preview` 重算对照组归 1 基准与全部比值（原记录保留，随时可勾回）。
   - **优化 5（一键复制 Source Data 明细 TSV）**：生成含 `膜组、泳道、分组、目的蛋白、目的灰度、内参蛋白、内参灰度、原始比值、归1表达量、源图文件名` 的 TSV，可直接粘贴进 Excel。
   - 第 1 步右侧增加可折叠「膜组配对概览」卡（就绪即亮「计算表达量 → 导入 Prism」）；第 2 步「从第 1 步同步」弹窗增加「单图指标 / 跨条带内参配对」双标签，支持一膜多靶多选批量建表。

## 二、修改文件与备份
- 修改前只读备份：`/tmp/labarchive-backup-pre-2.11/`（`runtime/`、`hosts/mac/`、`tests/mac_app/`）。
- 新增：[wb_pairing.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/wb_pairing.py)
- 修改：[mac_bridge.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/mac_bridge.py)、[prism_workspace.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/prism_workspace.py)、[HostApp.swift](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/HostApp.swift)、[build-app.sh](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/build-app.sh)、[app.html](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.html)、[app.css](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.css)、[app.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.js)、[prism.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/prism.js)、[run_tests.py](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/run_tests.py)、[node_ui_harness.js](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/node_ui_harness.js)
- 打包产物：[实验档案工作站.app](file:///Users/fengtong/Documents/实验档案项目开发/构建/mac-app/实验档案工作站.app)（`2.11.0`，构建号 `10`）
- 严守边界：未修改 `contracts/`、362 个受保护基线、真实 WB 原图及旧证据目录；未执行 git commit/push；未启动可见 `.app` 或浏览器。

## 三、五条核验命令结果（全部 exit 0）

| 命令 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<外部只读路径> python3 tests/mac_app/run_tests.py` | **PASS（exit 0）**：Python 断言 **4118** 项；Prism 打包桥 **105** Node / **45** 数值 / **38** XML；2.8.1 拖选防误选 **54** 项；步进器与命名 **58** 项；极速删除 **31** 项（5 连删 `23.41 ms`）；MAC-APP-07 **23** 项全绿；MAC-APP-08 新增 **23** 项 Node UI 校验全绿；预览 PNG 校验 **50** 份；真实 WB 图 8 峰 / ±0.5° `[8, 8]` / 原图哈希一致 / 2D Net IntDen 与 ImageJ1 比值 `[0.9995, 0.9995, 1.0008, 0.9995, 1.0008, 0.9999, 0.9998, 1.0006]`；受保护基线 **362** 文件改动 0、缺失 0；宿主机 `user_presets.json` 未污染；`pythonExit=0`、`helperPidsAfterClose=[]`、无残留测试进程 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | **exit 0** |
| `python3 tools/arch/check_deps.py` | **exit 0**（303 文件，788 import，`violations: 0 {}`） |
| `python3 docs/workstation/check.py` | **exit 0**（`OK 47 tasks, 104 cases, current WIN-01`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js` | **exit 0** |

原始机器证据：[01-run-tests.json](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-08/01-run-tests.json)、[01-run-tests.txt](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-08/01-run-tests.txt)。

## 四、MAC-APP-08 专项回归覆盖清单
- 文件名识别（`gapdh_blot1.png`、`β-actin-20261220.tif`、`p-AKT_m1.png`、`CD146_scan.png`）；
- 单膜精准按泳道相除（先测内参再测目的蛋白，误差 `< 1e-9`）；
- 跳号（缺泳道 `1`）与泳道整体 `+1 / −1 / 顺延重排` 防错位；
- 异常重复泳道（`duplicate_lane`）与内参 `<= 0`（`non_positive_internal`）告警跳过；
- 一膜多靶共用同一内参（`CD146`、`Bax` ÷ `GAPDH`）分别独立成表，互不覆盖且不覆盖旧 `WB 波峰定量`；
- 多重复膜 `fold_change_per_blot` 消除 10× 曝光批次差（误差 `< 1e-9`）vs `fold_change_global` 全局均值核验；
- 缺失对照组样本时显式阻断错误归 1；
- 磷酸化 ÷ 总蛋白（`p-AKT / Total-AKT`）自动推荐配对；
- 重测冲突拦截（`wb_protein_conflict`）、覆盖更新无重影残留、另存为 `膜组 2`；
- 配对前勾除破损对照泳道实时重算归 1 基准；
- 目的/内参条带上下缩略图（本地 `data:image/png;base64,`）与 Source Data TSV 导出构造；
- 第 2 步跨条带配对表 → 第 3 步论文动态 P 值联动且冻结快照不动；
- `gray_records.xlsx` 无派生 `foldChange`/`normRatio` 污染行，且旧版无 `AP..AS` 列与 `referencePeak` 向后兼容。

## 五、未验证项与限制（如实声明）
1. **未开窗实机视觉与交互**：严守不开窗约束，未启动可见 `.app` / `WKWebView`，以下项目待主人双击 `构建/mac-app/实验档案工作站.app` 实机验收：
   - 膜组/角色/蛋白名行与 `泳道` 列在常见窗口宽度下的换行与紧凑度；
   - 配对预览弹窗内上下两张条带缩略图的肉眼对齐清晰度、滚动表现与深/浅双主题观感；
   - 重测冲突弹窗与 `navigator.clipboard.writeText` 在 WKWebView 下的真实剪贴板粘贴到 Excel 效果；
   - macOS 中文输入法（IME）在 `新膜组` / `蛋白名` 输入框中的组合输入手感。
2. **外部对拍限制**：二期内部统计/拟合算法仍未与外部 GraphPad Prism 桌面版逐值对拍。
