# MAC-APP-12A（v2.15.1，构建号 18）验证与变更说明

## 1. 本轮范围与核心成果

严格保留 `v2.15.0` 已验证精准的 `runtime/wb_box_quant.py`（字节级未改动，与内置真 ImageJ1 1.54p 逐像素对拍维持 `diff = (0.0, 0.0)`），重造第 1 步 WB 主卡片框选交互状态机：**默认 0 框起手、一拉定全图大小、单击盖章加框、8 方向手柄全图同步缩放、单框移动与 Shift 整排刚体平移、3 种极简删框、一键清空与醒目照搬参考框、卡片内 1×–6× 缩放平移**，并彻底修复 0 框未定量目的蛋白条带在「送到 Prism 精修与出图」时误报错的边界问题。

### A. 默认 0 框起手与持久化（`runtime/mac_bridge.py` + `hosts/mac/web/app.js`）
- `wb_slot.open` 新增可选入参 `initialEmpty`（默认 `False`，保持既有 API/测试 100% 向后兼容）与 `autoDetectBoxes`（手动点击「自动找条带」时启用）：
  - 当 `initialEmpty=True` 且未传非空 `customBoxes` 时，跳过自动检测，直接返回 `boxes: []`、`bands: []`、`boxW: null`、`boxH: null`；
  - `wb_slot.update` 在 `customBoxes=[]` 时旋转仍保持 0 框状态，绝不擅自自动补框。
- 前端新建/新导入 WB 图片默认传 `initialEmpty: true`，干净进入 **0 框状态**；重开项目还原 `wbNotebook` 时严格保留已保存的 `customBoxes`（保存为 `[]` 仍保持 0 框，保存为 `null` 则兼容历史自动检测）；`自动找条带` 改为仅用户显式点击才触发。

### B. 主卡片画布直接交互（无需先开抽屉）
- **画布内缩放与平移**：主卡片内建独立 `.wb-nb-card-viewport` / `.wb-nb-card-world` / 紧贴像素盒 `.wb-nb-strip-img-stage`（`1×–6×` 滚轮 / `＋` / `－` / `适应`，空白处 `Shift+拖` 或中键平移），坐标映射统一取实时 `stage.getBoundingClientRect()` 归一化至 ROI，杜绝留白漂移。
- **0 框状态（一拉定大小）**：提示「按住左键在第 1 条带上直接拉出一个框（拉多大，后面所有道就统一多大）」；四向任意拉框时 0ms 实时显示蓝框、上下淡绿色虚线背景环与像素尺寸胶囊（`< 6px` 误点自动过滤），松手单次 RPC 提交并定下全图统一 `boxW × boxH`。
- **≥ 1 框状态（悬停虚影 + 单击/微拖盖章）**：空白处悬停跟随显示同尺寸半透明虚影框与背景环预览及下一序号；单击或微拖对准后松手即落下同大小新框，按中心 X 自动从左到右顺排编号（跳过已标 Marker）。

### C. 8 方向手柄全图同步缩放 + 移动与整排平移
- 任意框均提供 **8 个缩放手柄（4 角 + 4 边，`14×14px` 热区与对应 resize 光标）**：拖动任一手柄时 0ms 实时更新被拖框（对边/对角锚定），其余所有框围绕各自 `(cx, cy)` 同步缩放为严格一致的 `boxW × boxH`（最小 `8×8px`、ROI 边界钳位）；拖动期间零 RPC、零整页重建，仅在松手时单次提交。
- 按住框体拖动为单框移动；按住 `Shift` 拖动或启用工具栏「整排平移」开关时，全部框作为刚体同步平移。
- 所有 5 种画布拖拽模式（`drawFirst` / `stamp` / `moveOne` / `moveAll` / `resize`）与 `cardPan` 均统一收口到 `beginDrag(..., finish(completed))`，杜绝竞态吞 `pointerup`。

### D. 3 种删框、清空全部、醒目照搬与精修抽屉收敛
- 单框删除支持：**右上角 `×` 按钮（阻止冒泡） / 右键点击框体（拦截默认菜单） / 选中框后按 `Delete` 或 `Backspace`（已对 `INPUT`/`TEXTAREA`/`SELECT`/`contentEditable` 做守卫）**；
- 工具栏提供 **`清空全部框`**（一键回到 0 框状态并清空 Marker 标记）；
- 当当前条带为 0 框或框数与参考条带不同时，主卡片顶栏显著展示 **`一键照搬「<蛋白名>」的 N 个框`**（优先选同胶内参条带）；
- 旋转、裁切、背景环厚度/方法、亮度/对比度及 `波峰切分` 切换保留在默认折叠的 **`更多精修（旋转/裁切/亮度）`** 抽屉内，主卡片局部刷新（`nbPatchStripCard` / `nbPatchResults`）复用原 `<img>` DOM，维持零闪回顶部。

### E. 回归测试中同步修复的边界问题
- **`nbSendToPrism()` 跳过 0 框未定量目的蛋白**：在构建 `targetSpecs` 时跳过 `nbStripBands(s).length === 0` 的条带，避免主胶已定量完成、又拖入了一张尚未拉框的新目的蛋白图时点击「送到 Prism 精修与出图」误触发 `未找到可配对的 WB 泳道` 错误（在 `replayMac10` Finder 拖拽回归中暴露并已修复）。

### F. 保持不变的核心文件
- `runtime/wb_box_quant.py`：与 `<local>` 逐字节一致（`cmp -s` 退出码 `0`）。
- `hosts/mac/web/prism-workbench.css` 与 `hosts/mac/web/prism-ux-v2.9.css`：与备份逐字节一致。
- `contracts/`、15 条 `prism.*` 路由及 362 项受保护基线文件零变动。

## 2. 自动化验证结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（版本 `2.15.1` / 构建号 `18`，**4,834** 条 Python 断言，**28** 项 MAC-APP-12A Node UI 校验，**29** 项 MAC-APP-12 校验，既有 07/08/09/09A/10/11/11A/11B 零回归，ImageJ1 对账 `diff=(0.0,0.0)`，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过（`CFBundleShortVersionString=2.15.1`，`CFBundleVersion=18`） |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js && node --check hosts/mac/web/prism.js && node --check tests/mac_app/node_ui_harness.js` | `0` | 全部脚本语法通过 |
| `cmp -s runtime/wb_box_quant.py <备份>`（含两份 Prism CSS） | `0` | 三份核心文件逐字节未变 |

详细测试 JSON 输出见 [01-run-tests.json](01-run-tests.json)。

## 3. 未在无头环境中验证的项目（待主人实机确认）

1. 真实 macOS `WKWebView` 下 0 框一拉定大小（四向拖框 + `<6px` 误点过滤）的跟手手感与尺寸浮显清晰度；
2. ≥1 框时悬停虚影盖章加框、以及 8 方向手柄拖动同步缩放全部框时的流畅度与边缘命中舒适度；
3. 按住 `Shift` 整排刚体平移、主卡片 `1×–6×` 滚轮缩放平移以及 `Delete`/`Backspace`/右键删框在真实桌面窗口下的表现；
4. 长页面滚到中下部连续操作多张条带卡时的零闪回体感。

## 4. 备份与隐私说明

- 施工前备份位于 `<local>`（含 `runtime/`、`hosts_mac/`、`tests_mac_app/`）。
- 仓库代码、测试脚本与本目录证据文件通过隐私扫描（`PRIVACY_CLEAN`，无真实图片路径/文件名/蛋白名/哈希/像素）。
- 未执行可见 `.app` 弹窗启动，未执行 `git commit` / `git push`；进程检查中仅见主人正在运行的 `实验档案工作站-v2.15.app` 外部进程（PID `32986`），测试自身的 Python / ImageJ Java 子进程已完全清理。
