# MAC-APP-10 交付证据（v2.13.0｜构建号 13）

## 9 项实机 + 代码 P0 根治清单

1. **P0-1：从第 1 步 WB 切到「4 文献与归档」主画面卡死不切换**
   - 真实根因：`hosts/mac/web/app.js` 的 `renderArchive()` 模板字符串内残留未转义反引号 `` `.labarchive_workstation` ``，被 JS 语法解析为合法的标签模板调用 `"...".labarchive_workstation("；...")`，`node --check` 静态检查无法发现，运行时必抛 `TypeError`，导致 `updateShell()` 已更新顶栏/底栏后主舞台停滞在上一页。
   - 修复：替换为 `<code>.labarchive_workstation</code>`，全仓扫描确认无其他同类标签模板陷阱；`renderArchive()`/`renderPaper()` 存储阶段文案中文化；`render()` 增加视图异常安全隔离边界。

2. **P0-2：冷启动无项目「欢迎启动页」+ 消灭 `null` 与假报错气泡**
   - `refreshProject()` 在无 `projectId`/`projectPath` 时进入清爽居中的欢迎启动页（提供「打开项目文件夹…」「新建示例项目…」与「最近打开」列表，零 `null`、零 `clean`/`draft`、零假报错提示）；
   - `refreshActiveScene()` 内背景探测（`document.view`/`stats.view`/`references.view`/`grid.view`）改走静默 `request()`，避免缺选文件时连弹黑气泡；
   - `HostApp.swift` 增加 `window.setFrameAutosaveName("LabArchiveWorkstationMainWindow")` 与 `UserDefaults` 最近打开项目（最多 6 个有效目录）。

3. **P0-3：1360px / 960px 顶栏右侧爆框截断修复**
   - `app.html` 默认给 `#btn-qa` 加 `hidden`（仅 `qa=1` 或 `__LABARCHIVE_SHOW_QA__ === true` 显示），精简顶栏按钮文案；
   - `app.css` 为 `.topbar` 设 `overflow: hidden`、`.tb-right`/`.save-pill` 设 `flex: 0 0 auto`、`.project-path` 限宽省略，并在 `1300px`/`1140px`/`1000px` 断点渐进折叠次要装饰标签。

4. **P0-4：双开黑屏保护 + 消除 `allowedFileTypes` 弃用告警**
   - `HostApp.swift` 启动早期检测同 `bundleId` 其他存活实例（支持 `LABARCHIVE_ALLOW_MULTI_INSTANCE=1` 测试旁路），命中时自动激活现有窗口、弹中文提示并安全退出第二实例；
   - 升级 `import UniformTypeIdentifiers`，改用 `panel.allowedContentTypes = [.png, .tiff, .jpeg]`。

5. **P0-5：WB 实验记录本完整持久化与重开自动还原**
   - `runtime/mac_bridge.py` 在 `.labarchive_workstation/state.json` 持久化脱敏精简后的 `wbNotebook`（新增 `wb_notebook.save` RPC 并登记 `HostApp.swift` 白名单，防御性剔除 `previewDataURL` 等大字段）；
   - `project.open`/`project.summary` 返回 `wbNotebook`；前端 `acceptProject` 调用 `nbHydrateFromSaved` 与 `nbRestoreStrips` 逐槽按保存参数（`cropRoi`/`rotationDeg`/`polarity`/`baseline`/`sensitivity`/`boundaries`/`keepEmptySegments`/`laneOffset`）无感还原，并对缺失图片给予温和中文提示不阻塞打开。

6. **P0-6：Mac 原生「文件 / 编辑 / 显示 / 窗口」菜单 + 输入框 `⌘Z` 守卫**
   - `HostApp.swift` 补齐 `文件 → 保存工作站草稿 (⌘S)` / `关闭窗口 (⌘W)`、`编辑`（`undo:`/`redo:`/`NSText.cut(_:)`/`copy(_:)`/`paste(_:)`/`selectAll(_:)`）、`显示`（`⌘=`/`⌘-`/`⌘0` 绑定 `webView.pageZoom`）、`窗口`（最小化/缩放/前置全部窗口）；
   - `app.js` 全局 `keydown` 仅在非 `INPUT`/`TEXTAREA`/`isContentEditable` 焦点时接管 `⌘Z`/`⇧⌘Z`，把文字撤销还给系统输入框。

7. **P0-7：Finder 原生拖图 + `WKUIDelegate` + 未保存草稿关窗提醒**
   - `WorkstationWebView: WKWebView` 注册 `.fileURL` 拖拽，接收 `.png/.tif/.tiff/.jpg/.jpeg` 导入当前项目；未开项目时弹中文提示；在 WB 实验记录本中通过 `window.__imagesDropped` 按文件名自动入槽并扫峰；
   - 实现 `WKUIDelegate` 原生中文 Alert/Confirm/Prompt；
   - 实现 `NSWindowDelegate.windowShouldClose`：处于 `draft` 阶段时弹中文确认（测试旁路下放行）。

8. **P0-8：底栏「下一步」与「送到 Prism」统一 + 清理空态旧卡片泄漏**
   - 第 1 步 WB 记录本有有效数据时，点击底栏 `btn-step-next` 直接走 `nbSendToPrism()` 同步并跳转 Prism 图表视图；
   - `prism.js` 空态分支移除 `+(state.grid?legacy():'')`，未主动打开兼容旧视图时不再泄漏旧版 t 检验卡。

9. **P0-9：Python 桥接崩溃自愈 + 中文报错映射 + `state.json` 损坏备份 + 深色预览图小修**
   - `PythonBridge` 增加 `python3` 可用性探测、`terminationHandler` 自动重启与重开当前项目（`window.__runtimeRecovered`）、以及 45 秒请求超时保护；
   - `_error_for` 将未预期内部异常统一映射为友好中文提示，原始信息收入 `details.detail`；
   - `_load_workspace_state` 遇到损坏 `state.json` 自动复制保留 `state.json.corrupt.<timestamp>.bak`（`0600`）并在 `project.open` 返回 `warnings` 告警条；
   - `nbPreviewSvg` 误差线与散点描边改用 `currentColor` / `var(--panel,#ffffff)`，消除深色模式对比度问题。

## 五条核验结果

- `构建/mac-app/实验档案工作站.app`：版本 **`2.13.0`**，构建号 **`13`**，`build-provenance.json` 为 `MAC-APP-10 / V2.13.0`；
- `tests/mac_app/run_tests.py`：exit 0，**4,470** 条 Python 断言通过，**71** 个 `previewDataURL` 校验通过；
  - **MAC-APP-10**：16 项 Node UI 校验 + 后端持久化/损坏备份/中文报错/Swift 与 CSS 静态审计全过；
  - **MAC-APP-09A**：24 项通过；**MAC-APP-09**：19 项通过；**MAC-APP-08**：23 项通过；**MAC-APP-07**：23 项通过；
  - Prism：105 Node / 45 数值 / 38 XML 通过；2.8.1：54 项通过；2.7.1：58 项通过；
  - 只读实图回归：8 峰、8 正 AUC、±0.5° `[8, 8]`、ImageJ1 2D 净积分比值 `[0.9995, 0.9995, 1.0008, 0.9995, 1.0008, 0.9999, 0.9998, 1.0006]`、原图哈希一致；
- `codesign --verify --strict`：exit 0；
- `python3 tools/arch/check_deps.py`：exit 0（0 违规）；
- `python3 docs/workstation/check.py`：exit 0；
- `node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js`：exit 0；
- 受保护基线：362 个文件 `changed=0, missing=0`；无残留后台测试进程；隐私扫描 clean。

## 未验证项（待肥鱼在 Mac 上实机开窗逐项验收）

- 未启动可见 `.app` 窗口或浏览器：单实例切回弹窗、原生菜单栏快捷键（`⌘C/⌘V/⌘Z/⌘S/⌘W/⌘±`）、Finder 实际拖图入槽、关窗草稿提醒弹窗、窗口位置尺寸记忆、960px/1360px 实机顶栏渲染、深色模式预览图对比度、及模拟杀子进程崩溃自愈均待开窗实测确认。
- 未做出版级打印预览与外部商业 Prism 交叉比对。
