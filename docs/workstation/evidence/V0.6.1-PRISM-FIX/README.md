# V0.6.1-PRISM-FIX（正式版 v0.6.1，构建号 40）

完成 Phase 2/2 前端全部 P0/P1 修复、对接 Phase 1 后端新能力、清理已退休论文/归档死代码、更新打包签名并产出 7 张纯合成无头 Edge 对比复验截图。

## 主要改动

1. **页脚彻底消灭幽灵旧 P 值**（[app.js](../../../hosts/mac/web/app.js)、[prism.js](../../../hosts/mac/web/prism.js)）
   - `prism.active()` 为真时严禁回退 `state.stats`；表格显示 `有效/排除`（多选时显示选区计数与均值），图表显示关联分析真实 P 值（无关联显示 `未关联统计分析`），拼版显示 `拼版 · X 个子图 · 宽×高 mm`；极小 P 值文案规范为 `P < 0.0001`。
   - `refreshActiveScene()` 内 `stats.view` 改用 `request()`，消除空/新表切入时误弹空 `操作失败` Toast。
2. **统计结果表对齐、效应量与去噪**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - `resultTable` 按数值列统一给 `<th>` 和 `<td>` 加 `class="num"` 右对齐。
   - 单因素 ANOVA `分析汇总` 的 `Between` 行正确显示 `η²` 效应量（不再为 `—`）；`多重比较` 方法列补齐 `Tukey 校正`、`Dunnett 校正`、`Šídák 校正`、`Holm-Šídák 校正`、`Dunn 校正` 等完整中文映射；行名补齐 `组间（Between）`、`因素 A/B/AB` 等中文映射。
   - 移除内部研发标签 `待外部对拍` 与左栏 `兼容旧视图` 折叠项。
3. **分组表行标题编辑与双层粘性表头对齐**（[prism.js](../../../hosts/mac/web/prism.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 分组重复表左列支持双击或右键 `重命名行标题` 调用 `prism.table.structure` `op="rename_row"`，即时同步表格行名与分组图图例（`0h / 6h / 12h / 24h`）。
   - 使用精确 `height: 32px; box-sizing: border-box` 与 `top: 32px` 消除双层粘性表头 1.6px 错缝（未改动不可变 `prism-workbench.css`）。
4. **严禁 PDF 导出静默吞错**（[prism.js](../../../hosts/mac/web/prism.js)）
   - 移除 `catch(_){pdfBase64=""}`，在 `host.exportPdfFromSvg` 失败或返回空数据时直接弹出中文错误并终止导出；向 `export.save_asset` 同时传 `pdfBase64` / `dataBase64`。
5. **对接 Phase 1 后端新能力**（[prism.js](../../../hosts/mac/web/prism.js)、[app.js](../../../hosts/mac/web/app.js)）
   - 柱顶直标模式下新增 `sigAboveBarScope` 开关（默认 `control_only` 仅相对对照组 / 可选 `all`）。
   - 双因素方差分析新增 `comparisonScope`（行内 / 主效应 / 全部）与多重校正选择器，多重比较组对显示行标签。
   - `.ps4-notice-bar` 移至画布正上方整宽无截断展示断轴/对数/降级等 `notices`。
   - 顶栏撤销/重做按钮与全局 `⌘Z`/`⌘⇧Z` 统一走 `prism.runHistory`，按后端 `undoneAction`/`redoneAction` 显示中文动作名并跟随 `focus` 刷新视图与 `ui.svg`。
   - 右栏选中单组时提供 `显示该组（sr.visible）` 及配对/XY 线色、线宽、线型控件。
6. **高频前端细节修复与死代码清理**（[prism.js](../../../hosts/mac/web/prism.js)、[app.js](../../../hosts/mac/web/app.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 新增 `resolveSeriesColors`，右栏色块直接展示调色板实际渲染色（如未覆写红柱显示 `#B84231` 而非 `#FFFFFF`）。
   - 右键柱子不再静默篡改 `ui.inspectorTarget` / `ui.selectedGroupId`，新增菜单项 `展开完整样式`。
   - `.toasts` 移至左下角底栏上方（`bottom: 42px; left: 16px`），彻底避开顶栏与 Prism 工具栏按钮。
   - 单元格 `Esc` 取消编辑改为 `delete el.dataset.editing` 并恢复 `fmtCell` 格式化显示。
   - 移除 `app.js` 中已退休的 `renderPaper()`、`renderArchive()` 及相关死事件与样式（保留 `window.__menuAction('save-draft')` 菜单保护与 `cleanPaperDisplay` 既有单测工具），并清理 `prism.js` 残留 `兼容旧视图` 文案。
7. **测试与 `xmlns` 校验同步**（[prism_checks.py](../../../tests/mac_app/prism_checks.py)、[node_ui_harness.js](../../../tests/mac_app/node_ui_harness.js)、[edge_headless_verify.js](../../../tests/mac_app/edge_headless_verify.js)、[run_tests.py](../../../tests/mac_app/run_tests.py)）
   - 修正 `prism_checks.py`：剥离标准 `xmlns="http://www.w3.org/2000/svg"` 后继续严格拦截外部 `http://`/`https://`/`href=`/`src=`/非 `#` `url(...)` 与 `<script>`/`<image>`/`base64`。
   - 在 `run_tests.py` 串联 `prism_p0_checks.py`，同步旧 PDF / `renderArchive` / `is-solo` / `待外部对拍` / `兼容旧视图` 断言。

## 7 张纯合成无头 Edge 对比复验截图

- 统计表对齐、效应量与全汉化：![统计对齐与效应量](screenshots/v061-01-analysis-aligned.png)
- 配对图 Before / After 可见：![配对图可见](screenshots/v061-02a-beforeafter-visible.png)
- XY 对数轴整数幂与告警：![XY 对数可见](screenshots/v061-02b-xy-log-visible.png)
- 断轴区间告警与 `//` 裁切：![断轴告警与裁切](screenshots/v061-03-broken-axis-notice.png)
- SCI 黑白柱顶仅对照星号：![SCI 柱顶仅对照](screenshots/v061-04-sci-above-bar-clean.png)
- 分组表 `0h–24h` 行标题与双因素括号（兼左下 Toast 避让）：![分组图与双因素括号](screenshots/v061-05-grouped-row-titles-brackets.png)
- 选中红柱右栏真色 `#B84231`、右键不劫持与页脚真实 P 值：![右栏真色与右键不劫持](screenshots/v061-06-inspector-color-footer.png)

## 验证结果

- `node --check`（4 个 JS 文件）：`0`
- `hosts/mac/build-app.sh`：`0`（`0.6.1` / 构建号 `40`，`AppIcon.icns` 与 `helper-v2` 在包内，`jdk-21` 不在包内）
- `tests/mac_app/run_tests.py`：退出码 `2`（`PARTIAL`，按红线跳过真实 WB 原图与隔离 `NSPasteboard`）
  - Python 断言：`6,846` 项通过
  - `prism_p0_checks.py`：`0`（10/10，8×50 Tukey 中位 `15.13 ms`，max diff `4.44e-16`）
  - `export_fix_checks.py`：`0`
  - `imagej_v2_checks.py`：`0`（1.54p，无 `jdk-21`）
  - `node_ui_harness.js`：全部通过（含 `MAC-APP-11` 25 项及空 PDF 严格拒绝）
  - 无头 Edge：`124` 项通过（零未捕获异常、零 console 错误、零 RPC 错误）
  - 42 项温热中位耗时红线全部达标；受保护基线 `362` 项 `changed=0`、`missing=0`
  - 详情见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)
- `cloud_sync_checks.py` / `authoritative_checks.py` / `codesign --verify --deep --strict` / `tools/arch/check_deps.py`：全部退出码 `0`
- 进程清理：无残留无头 Edge / ImageJ Java 进程

## 未验证项与说明

- 未触碰真实用户 WB 原图（`Private image check NOT_TESTED`）。
- 未运行 `MAC-APP-13` 隔离 `NSPasteboard` 剪贴板测试（`SKIPPED`，避免碰系统剪贴板）。
- 未在可见 `.app` 窗口 / 真实 macOS `WKWebView` 人工点按或硬件中文输入法（IME）组合态实测。
- 未连接真实 iCloud Drive / 远端 WebDAV 服务器联调。
- 未执行 `git commit` / `git push`。
