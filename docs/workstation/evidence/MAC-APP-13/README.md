# MAC-APP-13（v2.16.0，构建号 21）验证与变更说明

## 1. 本轮范围与核心成果

将 Prism 散落的工具栏导出按钮收拢为**唯一蓝色主按钮 `导出 ▾`**（减少 4 个页面按钮）并增加图表/拼版白纸右键菜单、`⌘⇧C` 快捷键及第 1 步 WB 实时预览图右键复制菜单；同时通过 macOS 原生 `NSPasteboard` 多格式写入（抽离至独立 `hosts/mac/ClipboardWriter.swift`），真正打通 **「贴 Adobe Illustrator / Keynote 可编辑真矢量（`com.adobe.pdf` + `public.svg-image` + `public.png`，无 `.tiff`）」** 与 **「贴 PowerPoint / Word 字体零偏位高清位图（`public.png` + `public.tiff` + 真实 `pHYs` DPI，无 `.pdf`）」** 双通道。

### A. 极简收拢 `导出 ▾` 菜单与多处右键菜单
- **Prism 单图 / 多图拼版工具栏（`hosts/mac/web/prism.js` + `app.css`）**：
  - 将原先分散的 `300/600 DPI`、`复制图`、`PNG`、`PDF`、`SVG` 收拢为**唯一蓝色主按钮 `导出 ▾`**（`id="p-export-trigger"`，每视图严格仅 1 个蓝色主按钮）；
  - 点击同步展开锚定菜单 `#p-export-menu`（绕过异步 RPC 队列，实测 `0.9 ms` 展开；支持浅/深色主题、视口边界钳位、`Esc`/点击外部关闭）：
    - 分组 1「复制到剪贴板（直接 ⌘V 粘贴）」：`复制矢量图到剪贴板（贴 AI / Keynote 可编辑）`（右侧提示 `⌘⇧C`）、`复制高清位图到剪贴板（贴 PPT / Word 字体稳固）`；
    - 分组 2「保存到项目 exports/ 文件」：`导出 SVG 矢量文件`、`导出 PDF 矢量文件`、`导出 PNG 高清文件`；
    - 底部紧凑切换：`清晰度：[300 DPI] [600 DPI]`（切换不关闭菜单）。
- **白纸右键菜单 & 快捷键**：
  - 在 Prism 单图/拼版 `.prism-paper-canvas` 右键短点（不干扰双击改标题）弹出 `#p-paper-ctx-menu`：`复制矢量图（贴 AI / PPT）`、`复制高清位图（贴 PPT / Word）`、`导出文件 ▸`（二级子菜单：`SVG 矢量` / `PDF 矢量` / `PNG 高清`）；
  - Prism 单图/拼版支持 `⌘⇧C`（输入框/可编辑区屏蔽）一键触发矢量复制；
  - 优先复用已渲染的 `ui.svg`（0 次多余 `prism.graph.render` RPC），大幅压低复制延迟。
- **WB 实时预览柱状图右键菜单（`hosts/mac/web/app.js`）**：
  - 零新增页面按钮；在 `.wb-nb-preview-svg` 上右键提供 `复制矢量图到剪贴板（贴 AI / PPT）` 与 `复制高清位图到剪贴板（贴 PPT / Word）`，自动解析 `currentColor` 并补纯白背景 `<rect>` 确保贴入 Adobe Illustrator / PPT 不黑底不隐身。
- **顺手修复的 2 处实测细节缺陷**：
  1. `prism.js` 点击 `exportMenu` 原先走 `enqueue()` 异步队列，改为直接同步调用 `openExportDropdown(el)`（`0.9 ms` 展开）；
  2. `app.js` 键盘监听 `el.dataset.nbRename` 补充可选链 `el?.dataset?.nbRename`（避免事件直接派发至 `document` 时抛出 `TypeError`）；
  3. `prism.js` `Esc` 守卫改用 `ui.exportMenuOpen` / `ui.paperCtxOpen` 状态位（兼容无头 DOM 桩）。

### B. 原生 macOS 多格式剪贴板（`hosts/mac/ClipboardWriter.swift` + `HostApp.swift`）
- 新增宿主 RPC `host.copyToClipboard`（兼容保留旧 `host.copyImageToClipboard` 转发至 `mode: "bitmap"`）；
- `LabArchiveClipboardWriter.ensurePngPhysDpi()` 纯 Swift 注入/替换 PNG `pHYs` 块（300 DPI = `11811` px/m，600 DPI = `23622` px/m）；
- `mode: "vector"`：通过已有 `OffscreenPdfExporter`（`WKWebView.createPDF`）生成**真矢量 PDF**，单 `NSPasteboardItem` 依次写入 `[com.adobe.pdf, public.svg-image, public.png]`，**刻意不写 `public.tiff`** 防止软件误选位图；
- `mode: "bitmap"`：单 `NSPasteboardItem` 写入 `[public.png, public.tiff]`（含真实 `pHYs` DPI），**刻意不写 `com.adobe.pdf`** 确保 PPT/Word 字体零偏移。

## 2. 隔离剪贴板 + 全操作硬性响应时限实测表

### 原生隔离 `NSPasteboard.withUniqueName()` 校验（`tests/mac_app/clipboard_harness.swift`，零污染系统剪贴板）
| 模式 | 写入类型（实测顺序） | 禁止项核验 | PNG `pHYs` | 结果 |
| --- | --- | --- | --- | --- |
| `vector` (300 DPI) | `["com.adobe.pdf", "public.svg-image", "public.png"]` | `vectorHasTiff = false` | `11811` px/m | PASS |
| `bitmap` (600 DPI) | `["public.png", "public.tiff"]` | `bitmapHasPdf = false` | `23622` px/m | PASS |

### 真实无头 Microsoft Edge 159（`--headless=new`，30/30 PASS）新增导出与剪贴板时限
| 操作 | 硬性时限红线 | 本轮实测 | 结果 |
| --- | ---: | ---: | --- |
| 打开「导出 ▾」菜单 | `< 30 ms` | **`0.90 ms`** | PASS |
| 点击「复制矢量图到剪贴板」（300 DPI，SVG+PNG） | `< 250 ms` | **`7.00 ms`** | PASS |
| 点击「复制高清位图到剪贴板」（300 DPI，PNG） | `< 250 ms` | **`4.40 ms`** | PASS |
| 右键 Prism 白纸弹出菜单 | `< 30 ms` | **`0.40 ms`** | PASS |
| 连删 2 框（`×` 按钮）DOM / RPC | `< 50 ms` / `< 100 ms` | `0.80 / 1.00 ms` · `1.92 / 2.12 ms` | PASS |
| 右键清空全部框 DOM / RPC | `< 50 ms` / `< 100 ms` | `2.40 ms` · `0.81 ms` | PASS |

### 既有 7 项后端速度红线（`1344×1096`，5 次热态中位）
- 打开条带：`213.50 ms`（`< 250 ms`）｜ 删 1 框：`2.21 ms`（`< 30 ms`）｜ 加 1 框：`2.86 ms`（`< 30 ms`）｜ 移/改大小：`3.08 ms`（`< 30 ms`）｜ 清空全部：`0.08 ms`（`< 30 ms`）｜ 8-bit 旋转：`43.50 ms`（`< 200 ms`）｜ 16-bit 旋转：`46.81 ms`（`< 350 ms`）｜ fast vs orig `diff = 0.0`｜ 真 ImageJ1 1.54p `diff = (0.0, 0.0)`。

## 3. 五条核验命令结果

| 命令 | 退出码 | 结果摘要 |
| --- | --- | --- |
| `MAC_APP_03_REAL_IMAGE=<只读外部WB图> python3 tests/mac_app/run_tests.py` | `0` | `PASS`（`2.16.0` / 构建号 `21`，**5,114** 条 Python 断言，**30** 项真实无头 Edge 校验，隔离 `NSPasteboard` PASS，全部时限门禁 PASS，362 项受保护基线零改动，15 条 `prism.*` 契约零破坏） |
| `codesign --verify --strict '构建/mac-app/实验档案工作站.app'` | `0` | 严格签名校验通过（`CFBundleShortVersionString=2.16.0`，`CFBundleVersion=21`） |
| `python3 tools/arch/check_deps.py` | `0` | `RESULT: ARCH CHECK PASS`（`violations: 0`） |
| `python3 docs/workstation/check.py` | `0` | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js` | `0` | 全部脚本语法通过 |
| `cmp -s runtime/wb_box_quant.py <备份>`（含两份 Prism CSS） | `0` | 三份核心文件逐字节未变 |

详见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)。

## 4. 未在无头环境中验证的项目（待主人实机确认）

1. 在真机双击打开 `v2.16.0` 后，执行「复制矢量图到剪贴板」并 `⌘V` 粘贴到 **Adobe Illustrator** 解散编组编辑文字/坐标轴/柱子的真实效果，以及粘贴到 **Keynote / PowerPoint** 的效果；
2. 执行「复制高清位图到剪贴板」（300 / 600 DPI）并 `⌘V` 粘贴到 **PowerPoint / Word** 确认字体与清晰度零偏位；
3. 真机 `WKWebView` 原生 `OffscreenPdfExporter.createPDF` 生成矢量 PDF 写入剪贴板的端到端实机耗时（无头 Edge 已实测前端 `7.0 ms`）。

## 5. 备份、进程与隐私说明

- 施工前备份位于 `<local>`。
- 隐私扫描 `PRIVACY_CLEAN`；`NO_RESIDUAL_PROCESSES`；测试全程使用 `NSPasteboard.withUniqueName()` 零触碰宿主机剪贴板；未启动可见 `.app` 或可见浏览器窗口，未执行 `git commit` / `git push`。
