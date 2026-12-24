# V0.6.0-PURE-MEASUREMENT-STUDIO（正式版 v0.6.0，构建号 39）

将桌面端界面与交互流程精简为纯粹的「**1 图像定量 ⇄ 2 数据与作图**」双核科研测量与处理工具，云同步收进顶栏滑出抽屉；**不删除、不修改任何受保护基线与后端路由契约**。

## 核心改动

1. **纯粹双核顶栏与欢迎页**（[app.html](../../../hosts/mac/web/app.html)、[app.js](../../../hosts/mac/web/app.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 顶栏工作流仅保留 **`1 图像定量`** ⇄ **`2 数据与作图`**，移除 `3 论文对照`、`4 文献与归档`、`双栏` 及橙色 `● 工作站草稿` 警示胶囊。
   - 新增低调绿点 `#auto-save-hint`（`● 已自动保存`）与顶栏 **`☁️ 云同步`** 按钮，项目名宽度提升至充足显示空间（`max-width: 300px`），960 / 1280 / 1440px 零溢出。
   - 欢迎页精简为纯双核介绍与 `打开项目文件夹…` / `新建示例项目…`；无项目时不高亮步骤标签、不显示引导条、底栏仅留禁用 `← 已是首步`。
   - 底栏第 1 步按状态显示 `生成表和图并进入作图 →` / `进入数据与作图 →` / `更新已有表图并进入 →` / `直接进入数据与作图 →`；第 2 步仅保留 `← 返回图像定量`。
   - `⌘K` 命令面板精简为 6 项核心操作（图像定量、数据与作图、云同步与备份、打开项目文件夹…、新建示例项目…、切换浅色 / 深色主题）。
2. **第 2 步 Prism 去论文绑定噪音**（[prism.js](../../../hosts/mac/web/prism.js)）
   - 移除目录树 `论文` 标签与底部 `论文：尚未绑定` 状态行、分析工具栏 `设为论文来源` 按钮、结果卡 `已设为第 3 步论文来源` 徽章及旧来源绑定按钮；完整保留后端 `prism.analysis.select_for_paper` 路由与 JS 导出兼容性。
3. **云同步滑出抽屉**（[app.html](../../../hosts/mac/web/app.html)、[app.js](../../../hosts/mac/web/app.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 点击顶栏 `☁️ 云同步`（或 `⌘K`）从右侧滑出毛玻璃抽屉，集中呈现「系统云盘」与「WebDAV 手动同步」双卡片；支持遮罩点击、`×` 按钮与 `Escape` 关闭。
   - 补齐 `.ps6-drawer-body pre:empty { display: none; }`，避免空状态区出现多余边框条。
4. **并发引用守卫**（[app.js](../../../hosts/mac/web/app.js)）
   - 默认视图从 `paper` 切至 `wb` 后，`refreshActiveScene()` 增加 `pRef` 项目与场景守卫，防止异步旧请求在新项目或手动切页后回写状态并误清 `profile`。
5. **版本与测试同步**（[build-app.sh](../../../hosts/mac/build-app.sh)、[run_tests.py](../../../tests/mac_app/run_tests.py)、[node_ui_harness.js](../../../tests/mac_app/node_ui_harness.js)、[edge_headless_verify.js](../../../tests/mac_app/edge_headless_verify.js)）
   - 版本 `0.6.0` / 构建号 `39`。
   - 后端 `document.*`、`references.*`、`files.commit`、15 条 `prism.*` 契约与 8 条 `cloud.*` 路由全部保留零变更。

## 关键验收截图

- 欢迎页：![纯双核欢迎页](screenshots/v06-01-welcome-pure.png)
- 第 1 步图像定量：![清爽顶栏图像定量](screenshots/v06-02-step1-wb-clean-topbar.png)
- 第 2 步数据与作图：![去论文噪音 Prism 工作区](screenshots/v06-03-step2-prism-clean.png)
- 云同步滑出抽屉：![右侧云同步与备份抽屉](screenshots/v06-04-cloud-sync-drawer.png)

## 验证结果

- `node --check`（4 个 JS 文件）：`0`
- `hosts/mac/build-app.sh`：`0`（`CFBundleShortVersionString = 0.6.0`，`CFBundleVersion = 39`）
- `tests/mac_app/run_tests.py`：退出码 `2`（`PARTIAL`，**唯一跳过项**为 `MAC-APP-13` 隔离 `NSPasteboard`；其余全部通过）
  - Python 断言：`6,982` 项通过
  - 无头 Edge 检查：`112` 项通过（含 V0.6.0 顶栏 2 步 / 960·1280·1440px 零溢出 / 划痕空态隔离 / Prism 零论文噪音与中文分析汇总 / 云同步抽屉开关 / 纯双核欢迎页）
  - 42 项温热中位耗时红线：全部达标（详情见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)）
  - 受保护基线：`362` 项，`changed = 0`，`missing = 0`
  - 进程清理：无残留无头 Edge / ImageJ Java 进程
- `tests/mac_app/cloud_sync_checks.py`：`0`（本轮后端未改，复用首轮通过记录）
- `tests/mac_app/export_fix_checks.py`：`0`（5/5）
- `tests/mac_app/imagej_v2_checks.py`：`0`（1.54p，无 `jdk-21` 打入）
- `tests/mac_app/authoritative_checks.py`：`0`
- `codesign --verify --strict`：`0`
- `tools/arch/check_deps.py`：`0`（`violations: 0`）
- `docs/workstation/check.py --sync` & `check.py`：`0`（`53 tasks, 104 cases`）
- 包体校验：`AppIcon.icns`、`helper-v2`、`cloud_sync.py`、`webdav_sync.py` 存在，`jdk-21` 不存在

## 诚实说明（未验证项）

- 未在可见 `.app` 窗口 / 真实 macOS `WKWebView` 中人工点按验证。
- 未验证 Finder / Dock 图标缓存刷新表现。
- 未在真实硬件中文输入法（IME）组合态下实机按键测试。
- `MAC-APP-13` 隔离 `NSPasteboard` 剪贴板测试本轮未运行（`SKIPPED`），避免触碰系统剪贴板。
- 未连接真实 iCloud Drive / 远端 WebDAV 服务器做联调。
