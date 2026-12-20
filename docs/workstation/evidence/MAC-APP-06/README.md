# MAC-APP-06 · 实验档案工作站 v2.9.0（构建号 8） · 2026-12-20

本轮完整落地 `UI-V2.9-PRISM-UX` 直觉化交互重构与 WB 同步去重收敛，保留 `MAC-APP-06-PRE` 极速删除优化及全部 31 项删除回归用例，并重打主仓测试包 `构建/mac-app/实验档案工作站.app`（`CFBundleShortVersionString=2.9.0`，`CFBundleVersion=8`，`build-provenance.json` 为 `MAC-APP-06 / V2.9.0`）。

## 关键改动清单

- **保留前置成果**：`runtime/mac_bridge.py` 与 `hosts/mac/web/app.js` 中 `MAC-APP-06-PRE` 的单事务批量范围删除、异步 ID 锁与局部刷新逻辑 0 回退（31 项删除回归全部通过，五连删 `23.01 ms`）。
- **后端（`runtime/prism_workspace.py`、`runtime/prism_svg.py`）**：
  - WB 同步优先级改为 `peakAUC > normRatio > ratio > netIntDen`；`image_meta()` 输出按优先级排序的 `metricsByMode` 以及 `recommendedMetricByMode` / `metricCountsByMode` / `latestMetricByMode` / `metricLabels`；
  - 新同步表使用科研中文名（如 `WB 波峰定量`、`划痕愈合率`），绝不自动覆盖、重命名或删除旧项目已有的历史表、图、分析或论文绑定；
  - 在既有 15 个 `prism.*` RPC 路由内补齐就地操作语义：`insert_row`、`duplicate_table`、引用依赖中文报错（`delete_table`）、分析与图表的 `rename`/`duplicate`/`delete` 引用保护、以及 `duplicate_figure`。
- **前端（`hosts/mac/web/app.html`、`app.js`、`prism.js`、`prism-ux-v2.9.css`）**：
  - `prism-ux-v2.9.css` 自 `docs/workstation/ui/v2.9-prism-ux/prism-ux-v2.9.css` 原字节拷入（SHA-256 `a3f6b2af780235fc1c13e3468e29f73d7476d2a2a1fb303448f649ed22518d7f`），按 `unified-theme.css → app.css → prism-workbench.css → prism-ux-v2.9.css` 加载；
  - **按视图显隐右栏**：`table` 与 `legacy` 默认彻底隐藏右栏与开关按钮；`analysis` / `graph` / `figure` 按需展开 264px 参数/样式/布局栏；异常值改为表上方单行胶囊条（支持查看清单逐条或全部恢复）；
  - **就地直接操作**：目录项双击/悬停 `⋯` 菜单（重命名/复制/删除，含 IME 守卫、Esc 取消、引用保护）；列头双击改名/`⋯` 菜单（左移/右移/新增重复子列/删列含末列禁用）+ 表右 `+ 新增组`；表尾 `+ 新增一行` + 行号悬停删行/右键插删行；单元格右键光标锚定菜单排除/恢复；
  - **工具栏主次分层**：每视图严格最多 1 个蓝色主按钮（数据表态为「运行分析」，`+表` 归位目录，`+组/+行` 归位表格边缘）；
  - **中文人话化与旧入口收敛**：目录去除英文枚举标签与 `wb · netIntDen` 拼接名；旧版入口收进默认折叠的「兼容旧视图 ▸」；底脚去除「私有草稿 · 撤销/重做」；`app.js` 底栏 `foot-metric` 改走中文方法映射（消除 `one_way_anova_fixed_samples`），撤销/重做步数移至顶栏按钮悬停 `title`；
  - **WB 同步弹窗去重**：混合指标时默认仅勾选 1 张主推荐表（如 `WB 波峰定量 · 推荐`），单框 `netIntDen` 默认不勾选，允许用户按需显式勾选；
  - **友好科学数值精度**：失焦精简右对齐等宽显示（如 `1210.3590313812701` 显示 `1210.36`，整数无 `.00`，P 值 `< 0.0001` 或 4 位小数，废除全局 `toPrecision(9)`），聚焦编辑与悬停提示保留完整原始浮点值，未改动失焦 0 RPC 写入、零精度漂移。
- **构建脚本与测试（`hosts/mac/build-app.sh`、`tests/mac_app/node_ui_harness.js`、`tests/mac_app/run_tests.py`）**：
  - 版本升至 `2.9.0`（构建号 `8`），打包纳入 `prism-ux-v2.9.css`；
  - 更新样式层叠、资源哈希与输入防建议正则检查（全部 `<input>`/`<textarea>` 保留字面四属性，`user-select` 规则通过审计）；
  - 新增并执行上述 6 大项自动化回归与混合 WB 同步后端用例。

## 验证结果

- `MAC_APP_03_REAL_IMAGE=<外部私有只读路径> python3 tests/mac_app/run_tests.py`：**退出 0（PASS）**
  - Python 断言：**3661** 条通过（较 PRE `3585` 增加 76 条）
  - Prism 打包桥 Node 事件：**105** 项通过（含 V2.9 全量 UX 回归）
  - 极速删除回归：**31** 项通过（稀疏五连删 `23.01 ms`）
  - Node 2.8.1 拖选防蓝选/输入检查：**54** 项通过；步进器与命名：**58** 项通过
  - Prism 数值：**45** 项；矢量 SVG XML：**38** 项
  - 混合 WB 同步测试：`mixedDefaultPeakAUC=True`、`legacyPreserved=True`
  - 真实 WB 图像只读副本复测：8 峰、8 个正 AUC、`±0.5°` 扫描 `[8, 8]`、原图哈希一致（证据文件已做隐私检查，不含真实路径、文件名、哈希或像素）
  - 受保护基线：**362** 个文件，变更 `0`、缺失 `0`
- `codesign --verify --strict 构建/mac-app/实验档案工作站.app`：**退出 0**
- `python3 tools/arch/check_deps.py`：**退出 0**（303 文件、0 违规）
- `python3 docs/workstation/check.py`：**退出 0**（47 任务、104 案例）
- `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js`：**退出 0**
- 进程检查：本轮无 `mac_bridge.py` / `ImageJHelper` / 构建测试进程残留（检测到主人 12:19 启动的既有 `LabArchive-Workstation/实验档案工作站-v2.8.1.app` 在运行，未触碰）。

## 证据文件与未验证项

- [01-run-tests.json](01-run-tests.json)
- [01-run-tests.txt](01-run-tests.txt)
- **未验证项**：未启动可视化 `.app` 窗口或浏览器；WKWebView 下双击改名与系统硬件中文 IME 组合交互、右键菜单视口边缘钳位、悬停显隐 `⋯` 按钮手感、聚焦/失焦浮点切换光标位置及真实外部统计软件（GraphPad Prism）对拍均待实机目视验收。
