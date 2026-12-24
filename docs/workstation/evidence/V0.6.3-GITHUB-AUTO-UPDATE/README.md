# V0.6.3-GITHUB-AUTO-UPDATE（正式版 v0.6.3，构建号 42）

完成 Phase 2/2 极简顶栏更新入口、启动静默检查、毛玻璃「软件更新」右侧滑出抽屉（防 XSS 纯 `textContent` 更新日志、三段式实时进度条、取消与离线温和兜底、`⌘K` 入口）、升版重打包严格深度签名 `0.6.3`（构建号 `42`），并产出 3 张纯合成无头 Edge 复验截图。

## 主要改动

1. **极简顶栏「更新」入口与启动静默检查**（[app.html](../../../hosts/mac/web/app.html)、[app.js](../../../hosts/mac/web/app.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 在顶栏 `☁️ 云同步` 右侧新增紧凑 `更新` 按钮；`1180×760` 与 `1280×800` 窄屏实测顶栏零溢出，项目名保持可读。
   - 发现未跳过的新版本时亮起柔和红点与版本号标识（如 `● v0.7.0`）；`⌘K` 命令面板新增 `检查软件更新…`。
   - 非测试环境下启动后延迟 2.5 秒且仅当 `prefs.autoCheckOnLaunch` 为 `true` 时后台静默查一次 `host.updaterCheck`；断网/超时/宿主不可用时静默吞错，零红 Toast、零弹窗打扰。
2. **毛玻璃「软件更新」滑出抽屉**（[app.html](../../../hosts/mac/web/app.html)、[app.js](../../../hosts/mac/web/app.js)、[prism-studio-v4.css](../../../hosts/mac/web/prism-studio-v4.css)）
   - 外层复用 `.ps6-drawer-backdrop` 毛玻璃遮罩（移除内层重复 `backdrop-filter`，避免 Edge 159 `headless=new` 嵌套合成器崩溃），支持点击遮罩 / `×` / `Escape` 关闭，并与云同步抽屉互斥。
   - 顶部版本卡展示当前版本（`v0.6.3 · 构建 42`）、上次检查时间与 `立即检查` 按钮；发现新版本态显示版本号、安装包 MB 大小、按行拆解并用纯 `textContent` 渲染的更新说明（严禁 `innerHTML`，零 XSS）、唯一主按钮 `立即下载并更新` 与 `跳过此版本`。
   - 监听 `window.__labUpdaterProgress` 实现三段式进度条（`1 下载安装包` → `2 指纹与签名` → `3 备份并重启`），下载中支持 `取消下载`（`host.updaterCancel`）；校验失败、目录只读、离线等错误均映射为清晰中文提示。
   - 静态抽屉底栏放置 `启动时自动在后台检查更新` 开关（带齐 4 项输入防联想属性，实时持久化至 `updater.prefs`）与 `前往 GitHub 发布页` 兜底按钮（`host.openReleasePage`）。
3. **升版打包与测试接入**（[build-app.sh](../../../hosts/mac/build-app.sh)、[run_tests.py](../../../tests/mac_app/run_tests.py)、[edge_headless_verify.js](../../../tests/mac_app/edge_headless_verify.js)、[edge_v063_updater_verify.js](../../../tests/mac_app/edge_v063_updater_verify.js)）
   - 升版至 `0.6.3` / 构建号 `42` / `V0.6.3-GITHUB-AUTO-UPDATE`，校验包内 `runtime/app_updater.py`（SHA-256 前缀 `272cf5bab6b9`）与源码一致。
   - `run_tests.py` 串联 `updater_checks.py` 与独立干净标签页运行的 `edge_v063_updater_verify.js`，并同步识别 `mac_bridge.py` 中 `updater.*` 路由集合。
   - 为 `edge_headless_verify.js` `CDPClient` 补上 `ws close` 即时报错与 20 秒超时保护，避免无头 Edge 异常断开时静默死等。

## 3 张纯合成无头 Edge 复验截图

- 1280×800 顶栏红点 `● v0.7.0` 零溢出：![顶栏更新红点](screenshots/v063-01-topbar-update-badge-1280.png)
- 毛玻璃「软件更新」抽屉（新版本详情、防 XSS 安全说明、主按钮与底栏开关）：![更新抽屉可用态](screenshots/v063-02-updater-drawer-available.png)
- 下载中三段式进度条 `65%`（`83.2 / 128.0 MB`）与取消按钮：![更新下载进度态](screenshots/v063-03-updater-progress-state.png)

## 验证结果

- `node --check`（JS 文件）：`0`
- `hosts/mac/build-app.sh`：`0`（`0.6.3` / 构建号 `42`，`AppIcon.icns` `601720` 字节、`helper-v2` 在包内、无 `jdk-21`）
- `tests/mac_app/run_tests.py`：退出码 `2`（`PARTIAL`，按红线跳过真实 WB 原图与隔离 `NSPasteboard`）
  - `updater_checks.py`：`0`（`OK`，纯本地回环，零外网）
  - `edge_v063_updater_verify.js`：`0`（13/13 全绿，零异常 / console / RPC 错误）
  - Python 断言：`6,868` 项通过
  - `prism_v062_checks.py`：`0`（`OK`）；`prism_p0_checks.py`：`0`（`643 SF probes, max diff 1.17e-13`）
  - `export_fix_checks.py`：`0`；`imagej_v2_checks.py`：`0`
  - `node_ui_harness.js`：全部通过；`edge_headless_verify.js`：`131` 项通过
  - 42 项温热中位耗时红线全部达标；受保护基线 `362` 项 `changed=0`、`missing=0`
  - 详情见 [01-run-tests.json](01-run-tests.json) 与 [01-run-tests.txt](01-run-tests.txt)
- `cloud_sync_checks.py`、`authoritative_checks.py`、`tools/arch/check_deps.py`（`0` 违规）、`codesign --verify --deep --strict`：全部退出码 `0`
- 进程清理：无残留无头 Edge 进程

## 未验证项与说明

- 未访问真实 GitHub 外网接口下载安装包（`updater_checks.py` 与 `edge_v063_updater_verify.js` 均为 100% 本地回环与模拟宿主响应）。
- 未触碰真实用户 WB 原图（`Private image check NOT_TESTED`）。
- 未运行 `MAC-APP-13` 隔离 `NSPasteboard` 剪贴板测试（`SKIPPED`）。
- 未在可见 `.app` 窗口 / 真实 macOS `WKWebView` 实测原生重启替换与硬件 IME。
- 未执行 `git commit` / `git push` / `gh release create`。
