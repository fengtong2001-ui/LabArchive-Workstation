# V0.5.2-BLIND-POLISH 验收证据（正式版 v0.5.2 · 构建 38）

## 5 处盲测细节打磨摘要

1. **第 2 步「分析汇总」表全面汉化 + 极小方差科学计数 + P 值统一 4 位小数**（`hosts/mac/web/prism.js`，纯前端展示层，零改后端 JSON 键名）：
   - `mean1`/`mean2`/`variance1`/`variance2`/`sd1`/`sd2`/`n1`/`n2` 映射为带真实组名的通俗中文（如 `组 1 均值（VehicleGrp）`、`组 1 方差（VehicleGrp）`），`difference` / `t` / `df` / `pValue` / `ciLow` / `ciHigh` / `tCritical` 等全部中文呈现。
   - `pValue` 行统一按 4 位小数（`< 0.0001`）显示，与顶部大卡片严格一致（实测同为 `0.5108`）。
   - 非零且绝对值 `< 0.001` 的数值不再四舍五入为 `0`（实测 `4.59e-5`、`1.06e-7`；Node 独立验证 `fmtStat(4.63e-5) === '4.63e-5'`、`fmtStat(0.00046) === '0.00046'`、`fmtStat(0) === '0'`）。
2. **第 3 步 & 第 4 步全面去掉工程黑话**（`hosts/mac/web/app.js`）：
   - 第 3 步按钮改为 `将锁定值更新为最新 P 值`（保留 `data-action="upgrade-frozen"`），副标题改为 `已锁定的旧稿数值，不点下方按钮不会自动改动原稿`；预览段落纯展示层自动在中文字与 `P =` 之间柔和补空格（不改原 `.docx`）。
   - 第 4 步三步归档去掉 `.labarchive_workstation` / `SHA-256` / `原子` 术语，改为 `仅保存到工作站草稿区，绝不改动原始图片与论文`、`锁定当前草稿版本，仍不改动原文件`、`3 备份并安全更新原件`（保留原 `data-action`）；顶部轻引导完成标志改为 `原件已安全更新`。
   - 系统云盘卡片及迁移成功提示补充：`复制后会完整保留本机原件作备份，下次请直接打开云盘里的新项目文件夹继续工作。`
3. **第 2 步「设为论文来源」可见按钮边框 + 明确计算按钮分工**（`hosts/mac/web/prism.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - `设为论文来源` 升级为带清晰圆角边框与悬停态的 `.ps5-bind-btn`（`min-height: 28px`）并附说明 `title`。
   - 顶部工具栏按钮与右侧参数栏按钮清晰区分：`刷新结果` vs `应用参数并重算`。
4. **第 1 步划痕工具双向联动 + 模式专属指标词 + Toast 移至右上非遮挡区**（`hosts/mac/web/app.js`、`hosts/mac/web/prism-studio-v4.css`）：
   - 左侧 `▭ 选框` / `⌁ 多边形` 与右侧 `识别方式` 下拉框双向同步，避免左右状态矛盾。
   - 实时指标按模式显示对应术语：划痕（`划痕空白面积 px²` / `当前愈合率` / `已测时间点` + 0h/24h 配对提示）、Transwell（`计数区域 px²` / `平均灰度` / `检出细胞数`）、IF-IHC（`分析面积 px²` / `阳性面积占比` / `阳性像素 / 均值`）；WB 传统兼容区保持不变。
   - `.toasts` 移至右上 `top: 88px; right: 18px; pointer-events: none;`，彻底避免遮挡顶部引导条与底部 WebDAV 按钮。
5. **顶栏项目名宽度优化与撤销/重做图标提深**（`hosts/mac/web/prism-studio-v4.css`）：
   - 提深 `#btn-undo` / `#btn-redo` 颜色（浅色 `#334155`、悬停 `#0f172a`、禁用 `#94a3b8` + `opacity: 0.45`）。
   - 收紧 `#env-tag` 内边距并放宽 `#project-path` `max-width: 240px`、`min-width: 0` 优雅省略（`paper`/`archive` 完整展示 10+ 字；`wb`/`data` 受既有测试固定 `#env-tag` 引擎文案长度所限，在 `1280px` 宽下自动省略并可在悬停与底栏查看完整项目名）。

## 校验结果（0.5.2 构建 38）

| 检查项 | 结果 |
| --- | --- |
| `tests/mac_app/run_tests.py`（`0.5.2` 构建 `38` + 无头 Edge 新截图） | `PARTIAL`（exit `2`，仅因 `MAC-APP-13: isolated NSPasteboard SKIPPED`；6,982 项 Python 断言、115 项真实无头 Edge 检查、362 项受保护基线零变动、42 项热中位全部低于上限、无残留 Edge 进程） |
| `tests/mac_app/cloud_sync_checks.py` | `PASS`（exit `0`） |
| `tests/mac_app/export_fix_checks.py` | `PASS`（exit `0`，5/5） |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`，`1.54p`，`jdkPackaged=false`） |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） |
| `codesign --verify --strict` | `PASS`（exit `0`） |
| `tools/arch/check_deps.py` | `PASS`（exit `0`，317 文件 / 0 违规） |
| `docs/workstation/check.py --sync` + `check.py` | `PASS`（exit `0`，53 tasks / 104 cases） |
| `node --check`（4 份 JS） | `PASS`（exit `0`） |
| 包体资产 | `AppIcon.icns`、`helper-v2`、`cloud_sync.py`、`webdav_sync.py` 均在包内，无 `jdk-21` |

详见 [01-run-tests.txt](01-run-tests.txt) 与 [01-run-tests.json](01-run-tests.json)。

## 肉眼审图截图（纯合成数据，相对路径）

- [ux-01-mode-isolation-sidebyside.png](screenshots/ux-01-mode-isolation-sidebyside.png)：划痕左图右参同屏、左右工具双向联动（`▭ 选框` ↔ `ImageJ 阈值识别空白区`）、0h/24h 提示与专属指标卡。
- [ux-02-prism-sidebar-search-cn.png](screenshots/ux-02-prism-sidebar-search-cn.png)：中文「分析汇总」带真实组名、极小方差 `4.59e-5` / `1.06e-7`、`P 值 0.5108` 与顶卡一致、清晰边框 `设为论文来源` 与 `刷新结果` / `应用参数并重算`。
- [ux-03-paper-p-binding-and-empty.png](screenshots/ux-03-paper-p-binding-and-empty.png)：`合成数据联动报告 P = 0.5108`、`将锁定值更新为最新 P 值`、顶引导条不被 Toast 遮挡。
- [ux-04-step4-archive-and-cloud.png](screenshots/ux-04-step4-archive-and-cloud.png)：三步归档纯人话说明、系统云盘迁移引导语、底部 WebDAV 按钮完全不被 Toast 压住。

## 诚实说明的未验证与已知边界

- 全程无头验证，未启动可见 `.app` 窗口，未在真实 WKWebView / Finder / Dock / 硬件中文 IME 中目视核验。
- 未执行隔离 `NSPasteboard` 剪贴板测试（`MAC-APP-13: isolated NSPasteboard SKIPPED`）。
- 因既有测试 `edge_headless_verify.js` 固定校验 `#env-tag` 含完整引擎名（`ImageJ1 1.54p + SciPy` / `Prism · SciPy / NumPy`），在 `1280px` 视口的 `wb`/`data` 页 `#project-path` 仍会缩略为 `实…`（`paper`/`archive` 可完整显示 10+ 字；底栏与悬停 `title` 均展示完整项目名）。
- `ux-03` 与 `ux-04` 中右上 Toast 在刚完成同步时短暂停留于卡片右上角边缘（`pointer-events: none` 不阻挡点击且不压顶部引导条与底部 WebDAV 按钮）。
