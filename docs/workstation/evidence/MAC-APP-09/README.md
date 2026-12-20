# MAC-APP-09（v2.12.0 · 构建号 11）交付与验收证据

## 一、「方案 B：一页式 WB 实验记录本」核心重构摘要

按主人拍板的 **方案 B** 彻底重构第 1 步 WB 交互体验，消灭旧版 7 框平铺顶栏、「写入本次测量」按钮与切页找「同步第 1 步」的割裂流程：

1. **极简顶栏控制条（零技术词）**：
   - 左侧：胶块切换（默认 `第 1 块胶` + `＋ 加一块重复胶`）。
   - 右侧：人话实时状态（如 `✅ 上下 8/8 泳道已对齐 · 结果已实时更新` 或 `⚠️ …未对齐`）+ 全场唯一主 CTA **`送到 Prism 精修与出图 →`**。
2. **第 1 区：上样顺序排布栏（整块胶共享）**：
   - 放入第一张条带图自动按检出条带数生成 `L1..LN`（支持 `−1 孔 / +1 孔` 微调）。
   - 复用 2.10.0 自定义常用分组（5 组 MRU + `更多 ▾` + `＋ 新增分组`）；先选组别画笔再点击或拖过孔位卡片（沿用 `beginDrag` 防误蓝选机制）。
   - 每个孔位带紧凑「排除本孔 / 已排除·恢复」开关：破损/气泡/空孔一点排除，整块胶所有条带同步跳过并 0 延迟重算对照组归 1 基准（原数据保留，随时可恢复）。
3. **第 2 区：条带贴纸区（一页上下叠放、逐泳道垂直对齐）**：
   - **行 1 — 内参条带（分母 · 可选）**：虚线槽支持项目选图与本机导入；载入后自动识别蛋白名（双击就地改名 + `GAPDH / β-Actin / α-Tubulin / Lamin B1` 快捷胶囊），画布下方标注 `1..N` 序号气泡与每道 2D 净积分光密度（与 ImageJ1 1.54p 对齐）。
   - **行 2+ — 目的蛋白条带（分子）**：紧贴内参行下方 1 孔对 1 孔对齐；每道直接实时亮出相对表达量（如 `2.15×`）或未放内参时的 2D 净积分光密度；条带数不一致时本行弹出琥珀色人话指引；行头提供分母切换（默认内参 / 同胶任意其他条带如 `Total-AKT` 支持 `p-AKT ÷ Total-AKT` / 不归一化）。
   - 点击 **`微调条带`** 在本行下方展开精修抽屉（独立 `±0.5° / 0° / ±90°` 旋转拉直、极性/基线/灵敏度、点击补/删切点的 SVG 波峰曲线、泳道 `−1 / +1 / 重置`、更换图片），全程不离开当前页、不影响其他条带。
   - 贴纸区下方提供 **`＋ 再贴一条同胶目的蛋白`**（一膜多靶共用同一行内参）。
4. **第 3 区：底部实时结果速览 + 唯一明确出口**：
   - 前端 0 延迟纯 JS 实时重算，后台静默防抖（`320 ms`）调用 `wb_slot.sync_blot` 自动覆盖写入 `gray_records.xlsx`（无手动“写入”按钮、零重影重复行）。
   - 左侧：清晰结果表 + **`对照组均值归 1（推荐）` / `纯比值（目的 ÷ 内参）`** 切换、目的蛋白标签页、多块重复胶合并勾选（各胶各自归 1 后汇总）。
   - 右侧：0 延迟纯 SVG 柱状+散点实时预览图（L 形开放坐标轴、均值柱、SD 误差线、个体散点、`1.0` 参考虚线）。
   - 底部仅保留两个直白按钮：**`复制完整数据（贴进 Excel）`**（Source Data TSV）与 **`送到 Prism 精修与出图 →`**（自动落盘全部待同步胶块 → 自动创建/更新各目的蛋白 Prism 数据表、分析与柱状图 → 自动跳转至第 2 步 Prism 并打开新图表）。
5. **旧版与兼容隔离**：
   - 划痕 / Transwell / IF-IHC 保持原功能不受影响。
   - 旧版单框精测与历史原始测量记录折叠收纳于页面底部默认收起的 **`高级与兼容工具（单框精测 / 历史原始记录）▸`**；点击「打开旧版单图精测台（兼容）」可临时切回并一键「← 返回一页式记录本」。

## 二、后端多条带独立槽位（`runtime/mac_bridge.py` + `HostApp.swift`）
- 新增 `self.wb_slots` 内存缓存（在 `_close_sessions` 清空），各条带独立持有像素、角度、选框、通道与 `profile`，不再因切图互覆，也不触碰原图或额外启动多余 `ImageJHelper` 进程。
- 新增 4 条轻量白名单 RPC（15 条 `prism.*` 契约数量保持不变）：
  - `wb_slot.open`：载入条带图、缓存像素、生成 PNG 预览、跑 2D Net IntDen 检峰并返回文件名推断结果（含 `summary`/`previewRotation` 通过 `RPCClient` 严格 PNG + `sips` 校验）。
  - `wb_slot.update`：仅更新指定槽位（旋转/极性/基线/灵敏度/切点），不串扰其他槽位。
  - `wb_slot.sync_blot`：静默覆盖更新同胶同蛋白 `gray_records.xlsx` `A..AS` 行（复用 `measurement_delete` `A..AS` 修复，零重影残留）。
  - `wb_slot.send_to_prism`：刷新同步 → 为所有就绪目的蛋白（支持磷酸化 ÷ 总蛋白与无内参纯灰度）自动建/更新 `ColumnTable` + 统计分析（样本充足时）+ `bar_scatter` 图表，并返回首个 `graphId`/`tableId` 供前端一键跳转。

## 三、修改文件与备份
- 修改前只读备份：`/tmp/labarchive-backup-pre-2.12/`（`runtime/`、`hosts/mac/`、`tests/mac_app/`）。
- 修改：[mac_bridge.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/mac_bridge.py)、[HostApp.swift](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/HostApp.swift)、[build-app.sh](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/build-app.sh)、[app.html](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.html)、[app.css](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.css)、[app.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.js)、[prism.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/prism.js)、[run_tests.py](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/run_tests.py)、[node_ui_harness.js](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/node_ui_harness.js)
- 打包产物：[实验档案工作站.app](file:///Users/fengtong/Documents/实验档案项目开发/构建/mac-app/实验档案工作站.app)（`2.12.0`，构建号 `11`）
- 严守边界：未修改 `contracts/`、362 个受保护基线、真实 WB 原图及旧证据目录；未执行 git commit/push；未启动可见 `.app` 或浏览器。

## 四、五条核验命令结果（全部 exit 0）

| 命令 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<外部只读路径> python3 tests/mac_app/run_tests.py` | **PASS（exit 0）**：Python 断言 **4245** 项；Prism 打包桥 **105** Node / **45** 数值 / **38** XML；2.8.1 拖选防误选 **54** 项；步进器与命名 **58** 项；极速删除 **31** 项（5 连删 `22.75 ms`）；MAC-APP-07 **23** 项全绿；MAC-APP-08 **23** 项全绿；MAC-APP-09 新增 **19** 项 Node 记录本校验 + **5** 槽位后端全流程全绿；预览 PNG 校验 **59** 份；真实 WB 图 8 峰 / ±0.5° `[8, 8]` / 原图哈希一致 / 2D Net IntDen 与 ImageJ1 比值 `[0.9995, 0.9995, 1.0008, 0.9995, 1.0008, 0.9999, 0.9998, 1.0006]`；受保护基线 **362** 文件改动 0、缺失 0；`pythonExit=0`、`helperPidsAfterClose=[]`、无残留测试进程；测试通过 `LABARCHIVE_USER_PRESETS_PATH` 隔离（宿主机 `user_presets.json` 保持 `13:47` 主人旧文件未改动） |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | **exit 0** |
| `python3 tools/arch/check_deps.py` | **exit 0**（303 文件，788 import，`violations: 0 {}`） |
| `python3 docs/workstation/check.py` | **exit 0**（`OK 47 tasks, 104 cases, current WIN-01`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js` | **exit 0** |

原始机器证据：[01-run-tests.json](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-09/01-run-tests.json)、[01-run-tests.txt](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-09/01-run-tests.txt)。

## 五、未验证项与限制（如实声明）
1. **未开窗实机视觉与交互**：严守不开窗约束，未启动可见 `.app` / `WKWebView`，以下项目待主人双击 `构建/mac-app/实验档案工作站.app` 实机验收：
   - 一页式记录本在常见笔记本/显示器宽度下的视觉密度、气泡标号与条带图像实际对齐精度（不同长宽比图片 `object-fit: contain` 留白下的气泡水平位置需实机肉眼复核）；
   - 按住左键拖选 `L1..LN` 孔位卡片与 `elementFromPoint` 在 WKWebView 中的跟手度；
   - `微调条带` 抽屉内点击曲线补/删切点的交互手感与中文输入法（IME）双击改名体验；
   - `复制完整数据（贴进 Excel）` 在 WKWebView 下的真实剪贴板粘贴结果；
   - 浅色 / 深色双主题下 SVG 预览图与记录本卡片的实机观感。
2. **外部对拍限制**：二期内部统计/拟合算法仍未与外部 GraphPad Prism 桌面版逐值对拍。
