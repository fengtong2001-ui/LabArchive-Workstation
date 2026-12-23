# V0.4.4-APP-ICON 验收证据（正式版 v0.4.4 · 构建 35）

## 变更范围

- 新增正式应用图标资产：
  - `hosts/mac/assets/app-icon-source.png`（原始图标素材副本，`81,225` 字节，512×512 RGB）
  - `hosts/mac/assets/app-icon-macos-1024.png`（macOS HIG 规范母版，`199,144` 字节，1024×1024 RGBA 透明底，主体 824×824 居中留白 100px，连续超椭圆蒙版 `n=5.3` + 柔和底部微阴影）
  - `hosts/mac/assets/AppIcon.icns`（由完整 10 档 `.iconset` 经系统原生 `iconutil -c icns` 生成，`601,720` 字节，`icns` 文件头）
  - `hosts/mac/web/app-icon.png`（界面品牌图标，`14,002` 字节，128×128 RGBA 圆角主体）
- 打包与版本接入（`hosts/mac/build-app.sh`）：
  - 版本更新为 `CFBundleShortVersionString = 0.4.4`、`CFBundleVersion = 35`、`task = V0.4.4-APP-ICON`、`ui = V0.4.4`（`build-provenance.json` 正则已加入 `V0[.]4[.]4-APP-ICON`）。
  - `Info.plist` 新增 `CFBundleIconFile = AppIcon` 与 `CFBundleIconName = AppIcon`。
  - 拷贝 `hosts/mac/assets/AppIcon.icns` 至 `Contents/Resources/AppIcon.icns`（`Contents/Resources/Web/app-icon.png` 随 `web/` 同步拷贝）。
  - 打包末尾 `touch` 更新 `.app` 时间戳并执行 `codesign --verify --strict --deep`。
  - 确认保留 `helper-v2`，未打入 `jdk-21`。
- 应用内左上角与欢迎页品牌徽标替换：
  - `hosts/mac/web/app.html`：标题更新为 `实验档案工作站 · V0.4.4`，顶栏左上角 `档` 方块替换为 `<img src="app-icon.png" alt="实验档案" class="brand-icon-img" width="26" height="26">`。
  - `hosts/mac/web/app.js`：欢迎页 `brand-sq` 替换为 `<img src="app-icon.png" alt="实验档案" class="brand-icon-img is-welcome" width="48" height="48">`。
  - `hosts/mac/web/prism-studio-v4.css`：新增 `.brand-icon-img` 与 `.brand-icon-img.is-welcome`（未触碰两份不可变 CSS）。
- 测试与打包校验（`tests/mac_app/run_tests.py`）：
  - 同步版本/构建/任务预期至 `0.4.4` / `35` / `V0.4.4-APP-ICON`。
  - 在 `check_packaged_resources()` 新增 `AppIcon.icns`（存在、`>50KB`、`b"icns"` 文件头）、`Info.plist`（`CFBundleIconFile == "AppIcon"`、`CFBundleIconName == "AppIcon"`）及 `Web/app-icon.png`（SHA 一致、PNG 签名与 IHDR `128×128`、`sips` 解码校验）。

## 校验结果

| 检查项 | 结果 |
| --- | --- |
| `tests/mac_app/run_tests.py`（含 `build-app.sh` 重建与无头 Edge 截图） | `PARTIAL`（exit `2`，原因见未验证项：`MAC-APP-13: isolated NSPasteboard SKIPPED`；6,901 项 Python 断言全过；362 项受保护基线零改动；42 项 RPC 热中位均低于上限；无残留 Edge 进程） |
| `tests/mac_app/export_fix_checks.py` | `PASS`（exit `0`，5/5） |
| `tests/mac_app/imagej_v2_checks.py` | `PASS`（exit `0`，`version=1.54p`，`jdkPackaged=false`） |
| `tests/mac_app/authoritative_checks.py` | `PASS`（exit `0`） |
| `codesign --verify --strict` | `PASS`（exit `0`） |
| `tools/arch/check_deps.py` | `PASS`（exit `0`，316 文件 / 0 违规） |
| `docs/workstation/check.py --sync` + `check.py` | `PASS`（exit `0`，52 tasks / 104 cases） |
| `node --check`（4 份 JS） | `PASS`（exit `0`） |
| 包体资产检查 | `helper-v2` 存在、`jdk-21` 不存在、`AppIcon.icns` 601,720 B、`Web/app-icon.png` 14,002 B |

详见 [01-run-tests.txt](01-run-tests.txt) 与 [01-run-tests.json](01-run-tests.json)。

## 肉眼核验截图（合成数据，仅相对路径）

- [00-macos-app-icon-preview.png](screenshots/00-macos-app-icon-preview.png)：1024×1024 透明底母版，四周留白均匀，连续圆角平滑，底部微阴影无裁切，档案烧瓶居中清晰。
- [05-top-status-clean.png](screenshots/05-top-status-clean.png)：WB 阶段顶栏左上角 26×26 图标清晰锐利，顶栏高度未撑高，右侧无挤压裁切。
- [prism9-06-sci-bw-replica.png](screenshots/prism9-06-sci-bw-replica.png)：Prism 阶段顶栏左上角图标与标题协调，无回归。

## 诚实说明的未验证项

- 本次全程无头验证，未实际启动可见 `.app` 窗口，未在真实 macOS Finder / Dock 中目视核验图标显示及系统图标缓存刷新效果。
- 欢迎页 `is-welcome`（48×48）未单独输出无头浏览器截图（仅源码替换、`node --check` 及 `MAC-APP-10` 欢迎页逻辑校验通过）。
- 未执行隔离 `NSPasteboard` Swift 剪贴板测试（`MAC-APP-13: isolated NSPasteboard SKIPPED`）。
- 无硬件中文 IME 与真打印排版核验。
