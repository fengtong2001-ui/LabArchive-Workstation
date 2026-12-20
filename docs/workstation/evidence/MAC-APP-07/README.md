# MAC-APP-07（v2.10.0 · 构建号 9）交付与验收证据

## 一、8 项需求落地摘要

1. **WB 自定义分组 + 跨项目 MRU 记忆（前 5 个直显 + 「更多 ▾」）**：
   - 新增独立用户预设存储模块 [user_presets.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/user_presets.py)，默认落在 `~/Library/Application Support/LabArchiveWorkstation/user_presets.json`（原子 `O_EXCL|O_NOFOLLOW`、`0o600` 写入、拒绝符号链接），测试通过 `LABARCHIVE_USER_PRESETS_PATH` 完全隔离。
   - 在 WB「为纳入条带赋组」行新增 `＋ 新增分组` 就地输入（支持中文 IME、Enter 确认、Esc 取消、无原生 datalist/建议泡泡）；主行最多直显按 `lastUsedAt` 倒序的前 **5** 个常用分组，超出部分自动收纳至 `更多 (N) ▾` 弹层，点击即赋组并顶回前 5；非内置自定义组支持删除，内置组 `对照组` / `实验组` 禁止删除。
2. **WB 内参改为默认无内参、完全可选、可随时取消**：
   - [gel_profile.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/gel_profile.py)、[mac_bridge.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/mac_bridge.py) 与 [app.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.js) 均将 `referencePeak` 默认值改为 `null`。
   - 表头显示「内参（可选）· 比值」及提示「目的蛋白膜可不设」；点击某行「设内参」后可计算相对比值，再次点击该行或点击顶部「取消内参」即可回到无内参（比值显示 `—`）；无内参状态下批量写入第 2 步与同步 Prism 全通。
3. **科研图表自定义配色方案（可视化编辑 + 持久化 + 跨图复用）**：
   - 第 2 步「科研图表」右侧「外观与配色」保留 5 套内置期刊配色（Nature / Science / Cell / 黑白灰 / 色盲友好），新增 `＋ 自定义配色…` 弹层（命名、1–12 色、`<input type="color">` 与 `#RRGGBB` 同步输入、增删色值）。
   - 通过 `presets.palette` RPC 跨项目持久保存，在任意图表与重启后均可复用；删除自定义配色后，引用它的图表自动安全回退到 `nature`；纯矢量 SVG 导出 100% 写入自定义十六进制色值。
4. **根治柱透明度/点透明度失效并完成图表全控件体检**：见第二节完整排雷表。
5. **散点点型新增 `none`（「无 · 不显示散点」）**：
   - 选中 `none` 后实时画布与导出 SVG 均隐藏全部 `data-role="point"` 节点，同时右侧面板自动禁用/弱化「点大小」「点透明度」滑块。
6. **GraphPad Prism 10 风格发表级纯矢量 SVG 与直觉化分组**：
   - 开放 L 形坐标轴（仅左侧 Y 轴与底部 X 轴，朝外短刻度线 ticks，无外框）；
   - 柱填充透明度/描边粗细可调、经典 T 型误差线支持 `auto` / `up` / `both` 与自定义线宽/帽宽、确定性 Y 桶防重叠蜂群微抖动（beeswarm）散点；
   - 支持双击图表画布上的主标题、X 轴标题、Y 轴标题就地编辑（Enter 提交、Esc 取消，与右侧检查器双向同步）；
   - 右侧样式检查器重组为 5 组：`外观与配色` / `柱与误差线` / `散点` / `坐标轴与标题` / `显著性标注`。
7. **0 ms 实时同步预览（不丢焦点、中文 IME 友好）**：
   - 主标题、X/Y 轴标题与全部样式滑块在 `input` 事件上 0 ms 本地直接修补 SVG DOM（`data-role="chart-title|x-axis-title|y-axis-title|bar|box|point"`），后台通过 180 ms（拼版标题 220 ms）轻量防抖 RPC 落盘并仅替换 `.prism-paper-canvas` 内部 SVG，不销毁/重建当前聚焦输入框。
8. **查清并对齐 WB 波峰积分与真实 ImageJ1 `Net IntDen` 量级**：见第三节数学公式与实测对账表。

### 修改与新增文件
- 新增：[user_presets.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/user_presets.py)
- 修改：[gel_profile.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/gel_profile.py)、[prism_workspace.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/prism_workspace.py)、[prism_svg.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/prism_svg.py)、[mac_bridge.py](file:///Users/fengtong/Documents/实验档案项目开发/runtime/mac_bridge.py)
- 修改：[HostApp.swift](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/HostApp.swift)、[build-app.sh](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/build-app.sh)、[app.html](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.html)、[app.css](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.css)、[app.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/app.js)、[prism.js](file:///Users/fengtong/Documents/实验档案项目开发/hosts/mac/web/prism.js)
- 修改：[run_tests.py](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/run_tests.py)、[node_ui_harness.js](file:///Users/fengtong/Documents/实验档案项目开发/tests/mac_app/node_ui_harness.js)
- 打包产物：[实验档案工作站.app](file:///Users/fengtong/Documents/实验档案项目开发/构建/mac-app/实验档案工作站.app)（`2.10.0`，构建号 `9`）
- 保留：`MAC-APP-06-PRE` 极速删除优化与 31 项删除回归用例完整保留（5 连删 `22.66 ms`）；既有 15 条 `prism.*` 路由契约保持不变，仅新增 `presets.get`、`presets.wb_group`、`presets.palette` 3 条白名单路由。

---

## 二、科研图表全控件体检与隐藏 Bug 修复清单

| 编号 | 控件 / 模块 | 排查发现的隐藏 Bug | 修复方式 | 端到端验证 |
| --- | --- | --- | --- | --- |
| 1 | `barFillOpacity`（柱透明度） | `prism_svg.py` `validate()` 下限硬卡 `>= 0.15`，拒绝 `0`（空心柱）；前端仅 `change` 提交、无滑块且无 0 ms 预览 | 放宽至 `0.0–1.0`；前端改用 `range` 滑块 + `input` 0 ms 更新 `fill-opacity` + 180 ms 防抖 RPC | `0.0`、`0.45` 均写入 SVG 与实时预览 |
| 2 | `pointOpacity`（散点透明度） | `validate()` 下限硬卡 `>= 0.2`，且 `mark()` 使用 `opacity` 而非独立 `fill-opacity`/`stroke-opacity` | 放宽至 `0.0–1.0`；`mark()` 在 `<= 0` 时直接跳过绘制，并用 `fill_opacity`/`stroke_opacity` | `0.0` 隐藏点，`0.35` 写入 SVG |
| 3 | `pointShape`（点型） | 缺少 `none` 与 `hollow_circle`；`cross` 硬编码线宽 `2` | 新增 `none`（隐藏全部点并禁用点大小/透明度）与 `hollow_circle`；`cross` 尊重 `lineWidth` | `none` 0 个 `data-role="point"`；`hollow_circle` 输出白底彩边圆 |
| 4 | `box_whisker`（箱线图） | 硬编码白底填充忽略 `barFillOpacity`，且循环末尾直接 `continue` 跳过全部散点绘制 | 箱体使用 `barFillOpacity` 与 `barStrokeWidth`，非 `none` 时叠加蜂群散点 | `data-role="box"` 含 `fill-opacity="0.5"` 且含 `data-role="point"` |
| 5 | `grouped_bar_scatter` 黑白灰 | 忽略 `palette.pointShapes`，灰度打印时无法用点形区分系列 | 启用 `palette.get("pointShapes")` 自动分配点形 | 灰度分组图同时含 `<rect>` 与 `<circle>` |
| 6 | `legendOn`（图例开关） | 仅在 `grouped` 或 `xy` 下渲染图例，Column 图切换开关毫无反应 | `show_legend = bool(st["legendOn"])` 对所有图型生效 | Column 图 `legendOn=True` 显示图例，`False` 改变 SVG |
| 7 | 散点横向分布 | 模 7 机械偏移导致同 Y 值多个点叠在一条竖线上 | 新增 `_beeswarm_offsets` 按 Y 像素分桶对称微抖动 | 多点同值自动错开 |
| 8 | 柱边框 / 误差线 / 字号 / `ns` / 手动 X 轴 | 缺少 `barStrokeWidth`、`errorBarDirection`、`errorBarWidth`、`errorBarCapWidth`、`titleFontSize`、`axisLabelFontSize`、`showNs` 控件，X 轴无分类刻度线 | 全部补入 `STYLE`、`validate()`、`draw()`、前端 5 组面板与 L 形轴刻度 | 全部通过自动化 SVG 与哈希断言 |
| 9 | 主/轴标题输入与画布交互 | 仅失焦/回车才发 RPC，无 `data-role` 钩子，不支持双击画布标题改字；整块重绘易丢焦点 | 增加 `data-role` 与 `cursor:text`，`input` 0 ms 直接改 DOM + 防抖仅替 `.prism-paper-canvas`；支持双击就地编辑 | 焦点保持 + 0 ms 改 DOM + 防抖落盘 + Enter 提交 |

---

## 三、WB 波峰定量与真实 ImageJ1 1.54p 量级对账（已脱敏）

- **根因定位**：旧版 `runtime/gel_profile.py` 沿泳道纵向对选框像素取平均值（`/ len(vals)`）得到 1D 平均灰度曲线后再做梯形积分，**漏乘选框有效纵向像素高度（`crossSectionPx`）**。因此窄选框下仅显示 4 位数（如 1,000–2,000），而 ImageJ1 `IntDen = Area × Mean` 对整块二维选框像素积分，量级为选框高度倍（本测试图 `heightPx = 149`）。
- **对齐方案**：正式将 WB 波峰主定量对齐为 **2D 扣基线净积分光密度（Net IntDen = 1D 平均曲线净 AUC × `crossSectionPx`）**，单位标记为 `intensity·px²`，同时在结构中保留 `meanProfileArea` 与 `crossSectionPx` 供核对；所有泳道之间的相对比值 100% 精确不变。
- **实测对账表**（通过环境变量只读复制临时副本，使用打包内真实 `ImageJ1 ij-1.54p.jar` 测得；不记录原图路径、文件名、哈希或像素）：

| 波峰 | 宽 px | 高 px | 旧 1D 平均曲线 AUC | 新 2D Net IntDen | ImageJ1 扣同区基线 | ImageJ / 新 2D | ImageJ / 旧 1D |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 243 | 149 | 21,501.53 | 3,203,728.00 | 3,202,273.00 | 0.9995 | 148.93 |
| 2 | 241 | 149 | 19,545.64 | 2,912,300.67 | 2,910,890.17 | 0.9995 | 148.93 |
| 3 | 218 | 149 | 16,162.06 | 2,408,146.34 | 2,410,146.33 | 1.0008 | 149.12 |
| 4 | 237 | 149 | 17,351.63 | 2,585,392.49 | 2,584,148.00 | 0.9995 | 148.93 |
| 5 | 245 | 149 | 16,005.42 | 2,384,807.68 | 2,386,699.17 | 1.0008 | 149.12 |
| 6 | 225 | 149 | 17,128.14 | 2,552,093.00 | 2,551,732.50 | 0.9999 | 148.98 |
| 7 | 240 | 149 | 17,900.61 | 2,667,190.68 | 2,666,629.00 | 0.9998 | 148.97 |
| 8 | 267 | 149 | 18,540.54 | 2,762,539.97 | 2,764,248.00 | 1.0006 | 149.09 |

- **偏差说明**：0.01%–0.08% 的微小尾差来自梯形积分端点权重（`0.5×left + … + 0.5×right`）与 ImageJ 矩形 ROI 整像素计数（`left .. right-1`）的边界离散差异；8 个波峰全部落在 `[0.9995, 1.0008]`（误差 `< 0.1%`）内。
- **合成基准核验**：`7×3` 已知三角峰断言 `meanProfileArea == 10.0`、`crossSectionPx == 3`、`netArea == 30.0`。

---

## 四、五条核验命令结果（全部 exit 0）

| 命令 | 结果 |
| --- | --- |
| `MAC_APP_03_REAL_IMAGE=<外部只读路径> python3 tests/mac_app/run_tests.py` | **PASS（exit 0）**：Python 断言 **3926** 项；Prism 打包桥 **105** Node / **45** 数值 / **38** XML；2.8.1 防误选拖选 **54** 项；步进器与命名 **58** 项；极速删除 **31** 项（5 连删 `22.66 ms`）；MAC-APP-07 新增 **23** 项 Node UI 校验；预览 PNG 校验 **44** 份；真实 WB 图 8 峰 / ±0.5° `[8, 8]` / 原图哈希一致；受保护基线 **362** 文件改动 0、缺失 0；宿主机 `~/Library/Application Support/LabArchiveWorkstation/user_presets.json` 未被创建/污染；无残留测试子进程 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | **exit 0** |
| `python3 tools/arch/check_deps.py` | **exit 0**（扫描 303 文件，检查 787 import，`violations: 0 {}`） |
| `python3 docs/workstation/check.py` | **exit 0**（`OK 47 tasks, 104 cases, current WIN-01`） |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js` | **exit 0** |

原始机器证据：[01-run-tests.json](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-07/01-run-tests.json)、[01-run-tests.txt](file:///Users/fengtong/Documents/实验档案项目开发/docs/workstation/evidence/MAC-APP-07/01-run-tests.txt)。

---

## 五、未验证项与已知限制（如实声明）

1. **未开窗实机视觉与交互**：本轮严守不开窗约束，未启动可见 `.app` / `WKWebView`，因此以下项目待主人双击 `构建/mac-app/实验档案工作站.app` 实机验收：
   - 真实 macOS 中文输入法（IME）候选窗与 0 ms 实时更新的联动手感；
   - `＋ 新增分组`、`更多 ▾`、自定义配色 `<input type="color">` 原生取色器弹窗在 WKWebView 内的视觉层级与遮挡表现；
   - 双击画布标题时就地输入框的屏幕坐标对齐（尤其在缩放/滚动状态下）；
   - Prism 10 风格发表图（L 形轴、蜂群散点、误差线帽宽、图例排版）在浅/深双主题下的实机观感与投稿排版审查。
2. **外部对拍限制**：二期内部统计/拟合算法（配对 t、Mann-Whitney、Kruskal-Wallis、Tukey、Dunnett、线性回归、4PL）仍标记为未与外部 GraphPad Prism 桌面版逐值对拍。
3. **测试桩说明**：`node_ui_harness.js` 中 0 ms SVG DOM 实时修补使用轻量节点桩验证属性写入与焦点保持，防抖后的真实 SVG 写入则通过打包 `mac_bridge.py` 返回的真实 SVG 核验。
