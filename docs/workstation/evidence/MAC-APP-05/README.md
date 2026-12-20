# MAC-APP-05 · 接续记录与兼容决定

改前 HEAD c0ee3e87，main 落后 2，mac 下两处修改与大量未跟踪目录保留。最初 2.7.2/5 备份 mac05-cyws_bjr 中没有 Prism 工作区与新路由。接手副本 mac05-astra.AofLVZ 已有 Swift 白名单、CSS、15 个 Python 路由和建表入口，但 update 导入的 prism_stats_ext 与 prism_svg 缺失，renderData 仍为旧工作簿。看板校验 47 项通过，当前 WIN-01，不覆盖此独立工单。

采用独立 JSON 草稿与显式论文绑定，保留原工作簿编辑与原文档字段链路，避免迁移 XLSX 或替换受保护引擎。先验证包内建表、计算、动态与冻结，再接入曲线、单图、拼版与前端事件。主要风险是错配、旧值残留、路径越界与近似分布误差，使用隔离项目、数值对照、错配拒绝、失效重开和无覆盖导出测试。回退时逐文件比对备份，只还原本工单差异并换回旧签名包，保留私有工作区，旧版不读取此文件。

## 最终复验 · 实验档案工作站 2.8.0 构建 6

产物为 `构建/mac-app/实验档案工作站.app`。机器记录见 [01-run-tests.json](01-run-tests.json)，短日志见 [01-run-tests.txt](01-run-tests.txt)。离线、无窗口，测试仅用仓库外临时项目。未提交或推送，未改设计源、旧证据、看板和保护清单。

| 命令 | 退出码 | 复核 |
|---|---:|---|
| `MAC_APP_03_REAL_IMAGE=… python3 tests/mac_app/run_tests.py` | 0 | Python 3476 次断言，含 RPC 信封与资源校验。Node 旧事件 58 项，Prism 40 项。Swift 管道通过 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | ad hoc 签名，打包后与执行 RPC 后均通过 |
| `python3 tools/arch/check_deps.py` | 0 | 0 违规，既有保护清单 362 项，修改 0、缺失 0 |
| `python3 docs/workstation/check.py` | 0 | 47 tasks、104 cases、WIN-01。独立文档校验 |
| `node --check hosts/mac/web/app.js` | 0 | 同时独立检查 prism.js、node_ui_harness.js，均为 0 |

### 实现与验收对应

- `hosts/mac/build-app.sh`、`HostApp.swift`、`runtime/mac_bridge.py` 以同一 15 个 Prism 方法对齐设计 JSON、Swift 的 Web 白名单、前端实际调用和 Python 分发。测试核对封包版本、资源原字节、真实子进程请求返回及退出。未启动 .app，未将静态白名单检查计为 WKWebView 实机联调。
- `runtime/prism_workspace.py` 复用 ColumnTable、GroupedTable、XYTable。表、分析、单图、拼版的 ID 与排除标记随项目私有 JSON 重开。目录内排他创建临时文件，fsync 后原子替换。拒绝工作区文件和 exports 目录软链，导出使用 O_EXCL，撤销重做保留本次会话最近 30 步。空值在底层稀疏表中用缺格表示。数字、文本与排除值分开统计。
- `hosts/mac/web/app.html`、`app.js`、`app.css`、`prism.js` 和与蓝图逐字节相同的 `prism-workbench.css` 接入三栏、四视图、抽屉、分隔条、检验参数、画布和拼版。旧实验组、对照组及定量工作簿保持可访问，浏览旧表和显式切换论文统计来源分开处理。
- `tests/mac_app/node_ui_harness.js` 的 replayPrism 装载包内生产 JS，模拟 DOM 事件，实际呼叫包内 Python JSONL。检查双侧折叠、建表、TSV、Y 系列和重复子列增删、键盘与组合态守卫、排除恢复、Welch 和非参数、徽章、绑定、失效与恢复、图型配色误差、括号、深色预览、放图交换、导出、旧表回访。保留原有模拟桥的 2.7.2 拖框扫选、反向收缩、取消、按键、旋转队列与回滚测试。
- `tests/mac_app/run_tests.py` 的真实 ImageJ 夹具覆盖 WB 8 条批量记录、同源重同步、排除 1 条后仍能追踪 ID，划痕 24h 单点 Column、全部有效时间点 Grouped 与 XY，Transwell 计数及 IF/IHC 指定通道。无有效愈合率的 0h 不填造数值。混通道、混单位均拒绝。旧 WB、图像、文献、DOCX、归档三步、外改冲突与安全副本流程通过。
- `tests/mac_app/prism_checks.py` 以真实包内 RPC 验证表格结构、文本和缺格、绑定前后改数、撤销、切项目、重开、排除至不足、显式重算和冻结升级。初始无绑定走旧来源。重开时从表重新计算有效结果，对失效结果清空值。注入错误缓存并删除 stale 与版本后，正常与失效两条路径都通过。图先于绑定创建也覆盖。另用隔离工作簿编辑 W、U、T 列，验证同步更新图和 P，失效重开与恢复后原件字节不变。
- 过程自审修正了先有图后绑定时表上下文未赋值、缺字段缓存、旧工作簿与绑定结果混用、分组图点大小缺失等问题。测试层初次导入 xml 被依赖检查拒绝，改用系统 xmllint，未放宽规则。

### 统计与拟合

`runtime/prism_stats_ext.py` 在包内调用 StatsEngine、PrismSession、one_way_anova、compare_means、two_way_anova、Grouped/XY 配对校验。独立参考和每一项实际值、绝对误差及阈值在 JSON 的 `backendE2E.prism.numeric`。共 13 种方法、45 项数值核对。下表每种方法列一个代表值。

| 方法 | 量 | 参考 | 实测 | 绝对容差 |
|---|---|---:|---:|---:|
| four_pl | IC50 | 5 | 5 | 1e-06 |
| kruskal_wallis | pValue | 0.027323722447 | 0.027323722447 | 1e-08 |
| linear_regression | pValue | 0.0011722164445 | 0.0011722164447 | 1e-08 |
| mann_whitney | exact P | 0.1 | 0.1 | 1e-08 |
| multiple_comparisons_bonferroni | adjustedPValue | 0.031205162786 | 0.031205162806 | 2e-06 |
| multiple_comparisons_dunnett | adjustedPValue | 0.018423785558 | 0.018423786016 | 2e-06 |
| multiple_comparisons_holm | adjustedPValue | 0.020803441858 | 0.020803441871 | 2e-06 |
| multiple_comparisons_tukey | adjustedPValue | 0.024229053421 | 0.024229053871 | 2e-06 |
| one_way_anova | pValue | 0.001 | 0.001 | 1e-08 |
| ttest_independent | pValue | 0.0808001372 | 0.080800137219 | 1e-08 |
| ttest_paired | pValue | 0.035098718646 | 0.035098718646 | 1e-08 |
| ttest_welch | pValue | 0.10447888667 | 0.10447888668 | 1e-08 |
| two_way_anova | pValueAB | 0.37390096625 | 0.3739009663 | 1e-08 |

- 两组 X 为 1、2、3，Y 为 3、5、7。样本方差分别 1、4，配对差 SD 为 1。参考 P 通过 t 密度独立作正切代换积分，df 2 的置信区间用解析分位数。Mann–Whitney 无并列 3 对 3 时枚举 20 种分组，两极端合计 0.1。有并列例核对平均秩与连续性校正。
- 三组取 1–3、4–6、7–9，组内均方 1，F(2,6)=27。Holm 和 Bonferroni 用独立积分乘校正系数。Tukey–Kramer 用 Studentized range 最小值条件积分，Dunnett 用共享对照的相关多元 t 条件积分，两者在正态变量和 χ 尺度上用 Simpson 法。参考推导独立消去径向变量，对三组等样本两两对比的三条轴或指定对照的两条轴作方向积分，相邻轴夹角 π/3。Kruskal–Wallis 用平均秩 2、5、8 得 H=7.2，χ²(2) 尾概率 exp(−3.6)，另验并列校正与两种 Dunn 校正。
- 平衡双因素 SS 为 50、18、2、8，F 分别为 25、9、1。论文绑定采用交互作用 P，汇总另列两个主效应。OLS 精确直线 R²=1，带噪例 Sxx=10、SSE=0.8、F=150，95% 均值置信带 101 点。4PL 合成式为 2+8/(1+(x/5)^1.3)，LM 迭代 5 次，恢复 Bottom 2、Top 10、HillSlope −1.3 和 IC50 5。平直输入或迭代不足拒绝，未返回伪造 IC50。多 Y 独立拟合，首个所选系列用于结论。
- 二期结果和界面明确标记 `unverifiedExternal: true`。没有外部 Prism、R 或其他软件对拍。小样本秩检验近似、极端尾概率、严重不平衡多重比较与剂量覆盖不足均需独立复核。4PL 不外推未被剂量覆盖的中点。精确直线斜率检验按残差趋零的极限显示，非有限 F/t 不作为 JSON 数字发布。

### SVG 与拼版

`runtime/prism_svg.py` 使用 GraphModel 样式与版本同步，C06 的 build_figure、update_figure_title、export_figure_svg 负责布局及画幅，富图按槽位等比嵌套矢量组。五图型 × 五配色，另对五种配色各测 4PL 曲线。五种网格及三个实际文件共计 38 份 SVG，逐个 xmllint 退出 0，验证 SVG 命名空间、标签白名单、文本转义、无位图、脚本、base64 和外链。标准 SVG 命名空间以 XML 字符引用表达。逐项字节数、尺寸、层级、摘要见 `backendE2E.prism.xml`。单图重复渲染及拼版重复输出摘要一致，三组交叠括号分至 0、1、2 层。手动范围覆盖和越界拒绝均测。已有 plot.svg 保持原字节，三次另存依次生成 plot-2、-3、-4.svg。

| 导出 | 宽 | 高 | 字节 |
|---|---:|---:|---:|
| export graph | 85mm | 68.5483871mm | 4889 |
| export figure | 175mm | 190mm | 21237 |
| export graph | 930px | 696px | 4575 |

### 旋转及数据边界

真实 WB 只用环境变量指向授权文件，复制到仓库外临时项目设只读。8 峰，8 个净 AUC 为正，正负 0.5° 复扫均 8 峰。原件摘要一致，临时副本、预览与派生物已清理。Node 同一事件轮次设置 CSS 预览，发送旋转 RPC 数为 0，模拟事件调用耗时 0.139 ms。没有测量屏幕呈现延迟。

与 04A 同条件，在各自包内桥预热一次后按 +0.5、−0.5、+1、−1、+0.5、−0.5 度调用，灰度通道、白色补边。下表取后五次各列中位数，单位 ms，从写请求到读完 JSON，不含界面 220 ms 合并等待。六次逐一在内存比对峰数、AUC 与解码预览，两个版本相同，helper 复用。数据见 `rotationCheck`。复跑对照时另将 `MAC_APP_05_PREVIOUS_APP` 指向最初备份内的构建 5 包，未提供则只测当前包。

| 输入 | 构建 | 旋转 | 扫峰 | 合计 |
|---|---|---:|---:|---:|
| 合成 | 5 | 73.36 | 26.68 | 100.04 |
| 合成 | 6 | 72.95 | 26.67 | 99.72 |
| 真实 WB | 5 | 108.15 | 26.15 | 133.38 |
| 真实 WB | 6 | 106.41 | 25.53 | 131.62 |

### 限制与回退

未打开窗口、浏览器或面板。未验 WKWebView 实体鼠标、拖拽与抽屉手感、中文输入法候选、系统剪贴板、两套主题实际显示、超长标题或密集数据的印刷排版、打印机及外部投稿软件。同步表是显式同步时的快照，原始定量更改后应再次同步。超大表、多个进程同时编辑同一工作区、断电与磁盘耗尽未压测。

两份备份均位于本机临时目录，权限 0700。最初备份 `mac05-cyws_bjr` 内的 2.7.2 构建 5 已另验签名，`mac05-astra.AofLVZ` 为接手续作前现场。需要回退时在本机临时目录按上述目录名定位，先和当前文件比对，保留后续他人修改。还原原有 runtime/mac_bridge.py、hosts/mac 的宿主、构建脚本、网页和两份原测试，移出本工单新增的三个 Python 模块、prism.js、prism-workbench.css 及 prism_checks.py，再换回备份内旧包并复验签名。无需删除任何项目数据或重置基线。
