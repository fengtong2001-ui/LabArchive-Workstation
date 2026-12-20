# MAC-APP-12C（v2.15.3，构建号 20）验证与变更说明

## 1. 本轮范围与核心成果

严格保留 `runtime/wb_box_quant.py` 核心定量公式（字节级未变，与真 ImageJ1 1.54p 对拍维持 `diff = (0.0, 0.0)`），落实主人两条长期铁律：**极简界面（去掉冗余按钮，改右键拖动画布与右键二级菜单）** 与 **全操作硬性响应时限门禁（0ms 前端乐观更新 + 后端零 PNG 重编 + 1344×1096 全操作耗时红线）**。

### A. 极简界面：移除冗余按钮 + 右键拖动画布 + 自定义右键二级菜单
- **已彻底移除的冗余按钮与逻辑**：
  - `▢ 画框 / ✋ 拖动画布` 切换按钮
  - `一键照搬「xxx」的 N 个框` / `套用同胶框布局` 按钮
  - `整排平移` 按钮及框上 `Shift + 拖` 整排平移（拖框只移当前单个框）
  - 主卡片顶栏与精修栏的 `自动找条带`、`清空全部框` 按钮均已收入右键菜单；主卡片顶栏仅保留精简提示与 `－ / 100% / ＋` 缩放。
- **右键拖动 vs 短点右键二级菜单（零冲突状态机）**：
  - 在 `[data-nb-card-viewport]` 与 `[data-roi-viewport]` 监听右键 `pointerdown (button === 2)`：
    - 移动距离 **`≥ 4px`**：直接进入右键拖动画布模式（`grabbing` 光标），滚动 `viewport.scrollLeft / scrollTop`，松手后设置 `nbSuppressCtxMenuUntil` 拦截紧随的 `contextmenu` 事件（绝不误弹菜单）。
    - 移动距离 **`< 4px`（右键短点）**：抑制原生菜单，在光标处弹出视口边界钳位、支持浅/深色主题的 `#wb-nb-ctx-menu` 自定义菜单（Esc / 外部点击 / blur / resize 自动关闭）：
      - **框上右键**：`删除此框`、`标为 Marker（忽略）/ 取消 Marker`、分隔线、`清空全部框`、`自动找条带`、`切换测量方式 ▸`（悬停/点击展开二级子菜单：`等宽框逐道（推荐）` / `波峰切分（旧版）` 并勾选当前模式）、`复位缩放 100%`。
      - **空白处右键**：`清空全部框`（0 框时置灰）、`自动找条带`、`切换测量方式 ▸`、`复位缩放 100%`。
- 保留触控板双指原生滑动、`Space + 左键拖` 与中键拖静默平移，以及单框右上角 `×` 与选中按 `Delete`/`Backspace` 删框。

### B. 彻底根治删框/加框/移框/改框慢（前端 0ms 乐观更新 + 后端零重编快路径）
- **原瓶颈实测定位**：
  1. 后端 `detect_uniform_boxes()` 即使在 `custom_boxes` 已知时仍无条件对整幅 `1344×1096` 运行 `analyze_pixels()`（单次 `100.3 ms`）；
  2. 未改旋转/裁切时仍回传完整 base64 `previewDataURL` 与 `fullPreviewDataURL`（数百 KB JSON 序列化与管道传输）；
  3. 前端 `nbDeleteBox` / `nbClearBoxes` 等等待 RPC 返回后才更新 DOM；
  4. `wb_slot.open` 走纯 Python PNG 解码（占 `wb_slot.open` 耗时 `386 ms` 大头）。
- **本轮根治改动**：
  - **前端（`hosts/mac/web/app.js`）**：`nbApplyOptimisticBoxes()` 在发 RPC 前 **`0ms`** 同步更新本地 `bands`/`boxes`/`boxW`/`boxH` 并局部刷新条带卡与结果区（保留原 `<img>` 与滚动位置）；`nbUpdateStrip()` 增加递增 **`nbSlotReqSeq`** 丢弃过期乱序响应，连点快删无复活；收到 `previewUnchanged: true` 时原样保留已有预览与 `<img>`。
  - **后端（`runtime/mac_bridge.py`，零改动 `wb_box_quant.py`）**：
    - `_measure_custom_boxes_fast()` 直接复用 `wb_box_quant.measure_box_with_ring` / `_estimate_tilt_deg` / `_vertical_track_and_fwhm`（跳过 `analyze_pixels`，单次从 `100.3 ms` 压到 **`2.55 ms`**，与原函数最大 `netIntDen` 偏差 **`0.0`**）；
    - `_wb_slot_analyze(..., pixels_unchanged=...)` 在未改变旋转/通道/补边/裁切时返回 `previewUnchanged: true` 并省略 base64 图像字段；
    - `_fast_decode_gray_native()` 优先使用本机 `PIL 11.3.0` + `numpy 2.0.2` 解码 8-bit `L` 与 16-bit `I;16` PNG/TIFF（8-bit / 16-bit 逐像素比对均 `exact=True`，其他格式优雅回退原解码器），将 `1344×1096` `wb_slot.open` 从 `386.27 ms` 压至 **`213.75 ms`**。

## 2. 全操作硬性响应时限门禁实测表（`1344×1096`，热态 5 次中位）

| 操作 | 硬性时限红线 | 本轮实测中位 | 5 次明细 (ms) | 结果 |
| --- | ---: | ---: | --- | --- |
| 打开条带（`wb_slot.open` `initialEmpty=True`） | `< 250 ms` | **`213.75 ms`** | `[214.19, 213.83, 213.62, 212.75, 213.75]` | PASS |
| 删 1 个框（`wb_slot.update`，`previewUnchanged`） | `< 30 ms` | **`2.25 ms`** | `[2.45, 2.54, 2.25, 2.22, 2.2]` | PASS |
| 加 / 盖章 1 个框（`wb_slot.update`，`previewUnchanged`） | `< 30 ms` | **`2.86 ms`** | `[2.86, 2.83, 3.09, 2.86, 2.82]` | PASS |
| 移动 / 改大小框（`wb_slot.update`，`previewUnchanged`） | `< 30 ms` | **`2.99 ms`** | `[3.15, 3.01, 2.98, 2.99, 2.97]` | PASS |
| 清空全部框（`wb_slot.update` `[]`，`previewUnchanged`） | `< 30 ms` | **`0.09 ms`** | `[0.1, 0.1, 0.09, 0.08, 0.09]` | PASS |
| 8-bit 旋转 `2.5°`（`1344×1096`） | `< 200 ms` | **`44.78 ms`** | `[47.2, 43.58, 44.78, 42.85, 45.05]` | PASS |
| 16-bit 旋转 `2.5°`（`1344×1096`） | `< 350 ms` | **`47.88 ms`** | `[49.86, 47.01, 48.22, 47.88, 47.63]` | PASS |

### 真实无头 Microsoft Edge 159（`--headless=new`）端到端实测（17/17 PASS）
- 无冗余按钮断言：`✋ 拖动画布` / `一键照搬` / `套用同胶框布局` / `整排平移` / `[data-nb-clear-boxes]` 全部不存在。
- `3×` 放大右键按下拖动 `120px`：`scrollLeft` 实际滚动增加且**未弹出**右键菜单。
- 框上右键短点（`< 4px`）：弹出自定义菜单（`删除此框` / `标为 Marker` / `清空全部框` / `自动找条带` / `切换测量方式 ▸`）。
- 悬停 `切换测量方式 ▸` 展开二级菜单并真实点击切换 `波峰切分（旧版）` 再切回 `等宽框逐道（推荐）`。
- **点右上角 `×` 连删 2 框端到端耗时**：
  - 第 1 框：DOM **`0.80 ms`**（红线 `< 50 ms`）、RPC **`1.91 ms`**（红线 `< 100 ms`，`previewUnchanged: true`）；
  - 第 2 框：DOM **`1.00 ms`**（红线 `< 50 ms`）、RPC **`1.93 ms`**（红线 `< 100 ms`，`previewUnchanged: true`）；零复活。
- **右键菜单点「清空全部框」端到端耗时**：DOM 归 0 **`2.40 ms`**（红线 `< 50 ms`）、RPC **`0.83 ms`**（红线 `< 100 ms`，`previewUnchanged: true`）。
- 保留 12B 全部真 Edge 断言：`4×` 放大 `worldTransform: "none"`、`borderTopPx: 2`、`tagH: 14`、`delW: 16`、`delH: 16`、`delOpacity: 1`、`baseline` 隐藏、`+0.5°` 0ms 旋转预览及防抖后保持 0 框、0 未捕获异常 / 0 console error / 0 RPC error。

## 3. 五条核验命令结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（`2.15.3` / 构建号 `20`，**5,108** 条 Python 断言，**22** 项 MAC-APP-12B Node 校验，**17** 项真实无头 Edge 校验，7 项硬性时限门禁全过，ImageJ1 对账 `diff=(0.0,0.0)`，fast vs orig `diff=0.0`，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过（`CFBundleShortVersionString=2.15.3`，`CFBundleVersion=20`） |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | `0` | 全部脚本语法通过 |
| `cmp -s runtime/wb_box_quant.py <备份>`（含两份 Prism CSS） | `0` | 三份核心文件逐字节未变 |

详见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)。

## 4. 未在无头环境中验证的项目（待主人实机确认）

1. macOS `WKWebView` 下真实鼠标/触控板**右键拖动画布 vs 短点右键弹出二级菜单**手感（及 macOS 双指点按触控板触发 `button === 2` 的菜单定位体验）；
2. macOS `WKWebView` 原生双指捏合与惯性滚动手感；
3. 主人在真实大尺寸 WB TIFF 图上连点 `×` 删框与右键菜单切测量方式的体感流畅度（注：若为 16-bit TIFF 首次打开，`sips` 解码耗时仍取决于系统工具）。

## 5. 备份、进程与隐私说明

- 施工前备份位于 `<local>`。
- 隐私扫描 `PRIVACY_CLEAN`；无残留测试/Edge 进程（外部运行中的 `实验档案工作站-v2.15.2.app` PID `46444` 未触碰）；未启动可见 `.app` 或可见浏览器窗口，未执行 `git commit` / `git push`。
