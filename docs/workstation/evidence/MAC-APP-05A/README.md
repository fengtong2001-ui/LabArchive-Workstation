# MAC-APP-05A · 工作站 2.8.1 构建 7

## 改前证据和实施决定

主仓 HEAD c0ee3e87，main 落后 2，保留 mac/ArchiveApp.swift、mac/SpecialistFormats.swift 原有改动及全部未跟踪工作。接手时文档校验通过。2.8.0 构建 6 的签名和 Web 文件逐字节核对通过。改动前已在仓库外 0700 临时目录 `mac05a.0KTolVf6` 按相对路径备份构建脚本、app.html、app.js、app.css、prism.js、两个测试脚本和旧包，旧包备份另验签。回退前逐文件核对后续修改，仅还原本次差异和原签名包，保留工作区及用户数据。

[00-before.json](00-before.json) 来自旧包 JS 的 Node 无头事件回放和源码样式检查。合成 8 峰全选，按在第 3 行 checkbox 或纳入单元格，从 3 拖至 7，预期只剩 1、2、8。实测按下剩 7 条，一移动即恢复 8 条，松开并模拟 click 前翻转、取消后还原，模型和 DOM 仍为 8 条。paintSweep 在 moved 为真时强制写 true。旧回归也把从已勾行反向拖动设为全勾。此次回放未证明 WebKit 在实机上另有二次翻转。

app.css 对 table tbody td 全部放开文本选择，覆盖了分组和名称的单元格外框及纯数值列。旧模板第 7 行含 list 绑定，页面有 datalist，编辑分组时还会重建候选项。上述为代码与合成 DOM 证据，未观察系统浮层。

方案为固定起点的反向目标，按快照恢复区间外行，用共用指针锁保护纳入、ROI 和 Prism 分隔条，区分键盘激活与指针点击。全局禁止选字，仅在编辑器与正文、引用、结果文字上放开。移除候选列表并关闭输入建议。重点风险为误吞下一击、取消残留、影响组合输入与复制，使用真实生产 JS 回放和样式级联检查，随后重打包复跑旧版统计、图像及归档链路。无后端、协议或原件写入策略变更。

## 修复内容

- `hosts/mac/web/app.js` 在按下时记录原始勾选数组、起点、Shift 锚点和目标值。移动及松开时按实际行边界计算连续区间，拖回时复原区间外的每一行。表头三态与写入计数随区间更新。无效指针不干扰当前手势。正常松手提交，失焦、取消、捕获丢失、失去按钮状态和重绘时回滚。
- 行内 checkbox 的鼠标命中交给整个纳入格，保留原生键盘焦点和 Space 激活。防御性拦截带指针来源的 click，不在 click 中再写 checked，避免和原生取消激活的还原动作冲突。键盘激活走 change。没有使用延时吞掉下一次点击。表头与其他独立复选框仍走普通 change。排查中未发现第二处拖选复选框列表。
- `app.js` 与 `prism.js` 为三种拖拽共用单指针捕获、清除 Selection、阻止默认动作和 body 拖拽锁。锁定期拦截 selectstart，结束时释放捕获和样式。画布取消还原原选框，分隔条失焦后不再跟随。
- `app.css` 从 html、body 到全部后代默认禁止选择，含表格所有行、单元格、数值、画布、按钮、芯片、工具栏和目录树。两种 user-select 声明同时设置。普通文字输入、数字、搜索、textarea、可编辑正文、论文正文、文献及显式结果文字放开。拖拽锁以 !important 压过白名单。包内加载顺序为 unified-theme.css、app.css、prism-workbench.css。Prism 原设计层的 `.prism-result-table td` 特异性 (0,1,1)，由宿主 `.prism-workbench .prism-result-table td` 的 (0,2,1) 覆盖，复制仅开放内部文字 span。两份设计样式保持原字节。
- `app.html`、`app.js`、`prism.js` 共 33 处 input/textarea 模板均含 autocomplete、autocorrect、autocapitalize 关闭与 spellcheck=false。删除分组 list、datalist 和动态更新候选项的函数。保留组别芯片以及输入法组合保护。分组与条带名支持回车和上下跳行，普通 Tab 仍由原生焦点顺序处理。
- `hosts/mac/build-app.sh` 更新版本、构建号和本地包来源标记，保留旧包身份检查。没有改动 Swift、runtime、协议、设计源或旧证据。

## 复验

[01-run-tests.json](01-run-tests.json) 为本轮机器记录。Node 在无头模拟 DOM 中执行包内生产脚本。WB 用合成 8 峰配合事件回放，Prism 事件连接包内真实 Python JSONL 子进程。没有启动可见 .app 或浏览器。

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `MAC_APP_03_REAL_IMAGE=… python3 tests/mac_app/run_tests.py` | 0 | 3,674 次 Python 断言，含 RPC 信封与资源断言。Node 154 项事件检查。Swift 分帧通过 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | 本地 ad hoc 签名，桥接执行后复验通过，Info.plist 2.8.1 / 7 |
| `python3 tools/arch/check_deps.py` | 0 | 0 违规 |
| `python3 docs/workstation/check.py` | 0 | 47 tasks、104 cases、WIN-01，独立文档检查 |
| `node --check hosts/mac/web/app.js` | 0 | 对 prism.js 和 tests/mac_app/node_ui_harness.js 也分别执行，均为 0 |

- `tests/mac_app/node_ui_harness.js` 新增 54 项手势与输入检查。机器记录的 `frontendAndArchitecture.nodeBridgeSimulation.events281` 含 31 组模型位图、DOM checked 位图、表头与写入按钮快照。模拟 checkbox 在 click 前切换、取消时恢复 checked 和 indeterminate、允许激活时才触发 input/change。按在 checkbox 或空白处，上下跳行、回缩、混合勾选、起止行尾随点击、下一次单击、Shift、表头、键盘激活、跨界松开、失焦和取消均通过。改后第 3 至 7 行取消，最终模型和 DOM 均为 11000001，写入请求只纳入 1、2、8 行且分组与芯片一致。
- 保留旧 58 项事件，按新交互更正反向取消、对应 Shift 和拖出区间期望，删除对原生建议列表的旧期望，保留芯片转义检查。Prism 原 40 项通过，另增分隔条拖动锁和失焦清理 2 项。13 种方法共 45 个数值核对与 38 份 SVG 检查通过。Prism 整块粘贴和旧版图像、文档与归档回归通过。
- `tests/mac_app/run_tests.py` 校验包内样式顺序、选择器、显式复制块、33 处模板及静态资源。WB 回放生成的 37 个输入框全部含四项输入属性。设计 CSS 和打包资源与各自源文件逐字节一致。362 个受保护文件无变化或缺失。另对改前清单中的 1,027 个旧证据文件、6 个设计文件和 8 个 runtime 文件复核，1,041 项均无差异。
- 真实 WB 仅通过环境变量读取，使用仓库外临时只读副本，原件摘要一致，检测 8 峰且净 AUC 均为正，正负 0.5° 复扫均 8 峰。以 `MAC_APP_05A_PREVIOUS_APP` 指向原包备份，按上版六轮流程对照，后五轮旋转加扫峰中位数为构建 6 的 136.61 ms 和构建 7 的 136.54 ms，逐轮结果一致。临时副本与派生物已清理。测试 Python 退出 0，无本轮遗留的桥接、Node 或 ImageJ 进程，其他正在使用的应用进程未操作。

## 未测范围

没有实机打开 WKWebView，未测真实鼠标和触控板的命中与捕获、跨窗松开、渲染后的蓝选外观、系统建议浮层、中文输入法候选窗、系统剪贴板和实体键盘焦点顺序。事件模型、DOM 属性与静态层叠检查不能替代这些实测。Prism 二期算法仍为内部实现，未做外部统计软件对拍。未提交、推送或替换主仓以外的分发包。
