# MAC-APP-11 交付证据（v2.14.0｜构建号 14）

## 5 项核心落地清单

1. **Prism 科研图表 & 多图拼版：300 / 600 DPI 高清 PNG 与矢量 PDF 导出**
   - 新增离线纯标准库模块 `runtime/export_assets.py`：
     - 支持 `pHYs` DPI 元数据块注入（300 DPI = `11811 px/m`，600 DPI = `23622 px/m`），保证 600 DPI 真实像素宽高为 300 DPI 精确 2 倍；
     - 纯白底防发黑，所有导出写入项目 `exports/` 目录并做路径防穿越校验与非覆盖递增后缀（如 `*-300dpi.png`、`*-300dpi-2.png`、`*.pdf`、`*-2.pdf`）；
     - 无头兜底路径可由 SVG 原语生成合法 `%PDF-1.4` 矢量文件与精确尺寸白底 PNG。
   - 新增 RPC `export.save_asset`（登记 `mac_bridge.py` 与 `HostApp.swift` 白名单，保持 `prism.*` 15 条既有契约零改动）。
   - `HostApp.swift` 新增 `OffscreenPdfExporter`：macOS 端使用离屏 `WKWebView.createPDF(configuration:)` 输出带系统 PingFang SC 中文字体的**真矢量 PDF**；同时支持 `host.revealExport`（严格校验 `exports/` 内路径）在访达中显示导出文件。
   - `hosts/mac/web/prism.js` 在单图与多图拼版工具栏新增 `300/600 DPI` 选择器、`导出 PNG`、`导出 PDF`、`复制高清图`，保留原 `导出 SVG` 并严格维持每视图**唯一 1 个** `pux-btn-primary` 主按钮；导出后显示结果栏与「在访达中显示」按钮。

2. **Prism 一键复制高清图（贴 PPT / Word）**
   - 前端将 SVG 按所选 DPI（默认 300 DPI）离屏光栅化为白底 PNG，经 `host.copyImageToClipboard` 交由 Swift `NSPasteboard.general` 同时写入 `.png` 与 `.tiff` 双格式，保证 `⌘V` 粘贴进 PowerPoint、Keynote、WPS、Word 清晰锐利。
   - 复制成功提示：`已复制 300/600 DPI 高清图，可直接 ⌘V 粘贴到 PPT / Word`。

3. **WB 实验记录本：一键标记蛋白 Marker（跳过不编号不参与计算）**
   - 每条带卡气泡、数值卡片与微调抽屉提供「标为 Marker / 取消 Marker」按钮；
   - 被标为 Marker 的条带在气泡与卡片上显示灰色 **`M`（已忽略）**，不再占用 `L1` 编号，不参与内参比值、对照组归 1、TSV 导出或 Prism 同步；
   - `nbAllStripBands` / `nbStripBands` 自动将非 Marker 样本条带从 `L1, L2, ...` 顺排重编号，与顶部共享上样栏及同胶另一条带 1 对 1 精准对齐；
   - `markerBandNumbers` 随 `wbNotebook` 持久化入 `.labarchive_workstation/state.json`（去重排序校验），重开项目自动还原。

4. **WB 微调抽屉双子标签瘦身**
   - 展开「重新框选 / 微调条带」后顶部提供紧凑双子标签：
     - **`① 调分割线与波峰`（默认）**：旋转、极性/基线/灵敏度、一键 Marker 忽略、一键均分/恢复自动、放大分割条带与波峰曲线紧凑排在一屏内；
     - **`② 重新框选原图区域`**：切过来才展示 `≥420px` 的 `1×–6×` 滚轮缩放与蓝框微调画布，底部提供「完成框选，返回调分割线 →」。
   - 完整保留 v2.12.1 全部缩放、Shift 拖平移、单击加线、宽热区拖线及三种删线能力。

5. **修复第 3 步论文重复 `P = P = ` 前缀与 11 位超长小数**
   - `runtime/mac_bridge.py` 新建示例报告将段落前缀从 `"统计结果：P = "` 改为 `"统计结果："`，消除与受保护文档引擎 `label = formatted` 拼接产生的 `P = P =`；
   - `hosts/mac/web/app.js` 新增展示层 `cleanPaperDisplay()`（去重 `P = P =`、长小数收敛为 4 位或 `P < 0.0001`），并将论文侧栏与旧版统计卡的 `P 值` 统一改为 `humanP()`，底层 `.docx` / 绑定 / 冻结快照零修改。

## 五条核验结果

- `构建/mac-app/实验档案工作站.app`：版本 **`2.14.0`**，构建号 **`14`**，`build-provenance.json` 为 `MAC-APP-11 / V2.14.0`；
- `tests/mac_app/run_tests.py`：exit 0，**4,527** 条 Python 断言通过，**71** 个 `previewDataURL` 校验通过；
  - **MAC-APP-11**：23 项 Node UI 校验 + 后端 DPI/pHYs/PDF/防穿越/Marker 持久化/示例报告去重 `P = P =`/Swift 源码审计全过；
  - **MAC-APP-09A**：26 项；**MAC-APP-10**：16 项；**MAC-APP-09**：19 项；**MAC-APP-08**：23 项；**MAC-APP-07**：23 项；
  - Prism：105 Node / 45 数值 / 38 XML；2.8.1：54 项；2.7.1：58 项；
  - 只读实图回归：8 峰、8 正 AUC、±0.5° `[8, 8]`、ImageJ1 2D 净积分比值 `[0.9995, 0.9995, 1.0008, 0.9995, 1.0008, 0.9999, 0.9998, 1.0006]`、原图哈希一致；
- `codesign --verify --strict`：exit 0；
- `python3 tools/arch/check_deps.py`：exit 0（0 违规）；
- `python3 docs/workstation/check.py`：exit 0；
- `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js`：exit 0；
- 受保护基线：362 个文件 `changed=0, missing=0`；无残留后台测试进程；隐私扫描 clean。

## 未验证项（待开窗实机验收）

- 未启动可见 `.app` 窗口或浏览器：真实 WKWebView 中的 Canvas SVG 光栅化中文字体清晰度、`OffscreenPdfExporter` 真矢量 PDF 导出外观、`NSPasteboard` 粘贴进 PowerPoint/Keynote/Word 实际效果、「在访达中显示」触发、Marker `M` 按钮视觉间距及抽屉双子标签单屏高度需主人/肥鱼在 Mac 上开窗复核。
- 未做出版级打印预览与外部商业 Prism 交叉比对。
