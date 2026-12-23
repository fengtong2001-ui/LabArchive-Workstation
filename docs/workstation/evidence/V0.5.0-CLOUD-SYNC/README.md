# V0.5.0-CLOUD-SYNC · macOS 0.5.0 (36)

2026-12-23，主仓 main，起点 c0ee3e8。Orca worker-show 的 requested、effective 和 runtime.admitted 均为 gpt-6.3-astra / medium。派单与补充消息提供了功能和禁区清单，未收到独立原始 handoff 全文。下列 RPC 命名、专属目录策略和两张截图场景按可见要求实现，原文逐字一致性未验。无提交、推送或发布。

## 使用与边界

- 打开项目，点顶栏项目状态进入第 4 步。系统云盘卡检测 iCloud Drive、CloudStorage、Dropbox、OneDrive、Google Drive、坚果云等位置，按名称提示冲突副本，识别 .icloud 及 dataless 文件。下载通过 brctl 发起，需要稍后重新检测。复制要求目标为已检测根目录，无同名项目、占位或软链接，保留原项目并核对源与目标快照的 SHA-256。迁移复制整个目录，包含草稿和隐藏文件。复制完成后自行打开目标副本。
- WebDAV 使用现有项目专属集合 URL，每个设备各自配置。HTTP Basic 仅允许 HTTPS 或本机、私网 IP 的 HTTP，HTTP 明文传输。使用系统 TLS 验证，不跟随重定向。标准库 http.client、XML、hashlib 和 ctypes，无新增依赖。实现 RFC 4918 的 PROPFIND Depth 1、MKCOL 和 HTTP GET、条件 PUT，未实现远端删除、LOCK 或 MOVE。远端覆盖要求强 ETag。预览会读取远端内容计算散列，较大项目会增加时间和内存开销。
- 密码通过 Security.framework 存取，服务名 LabArchive.WebDAV.v1，账号按项目路径、端点、用户名隔离。密码不写入 JSON、项目、命令行或回执。用户名、端点、清单及上次同步时间保存在本机 ~/Library/Application Support/LabArchive/CloudSync 下按项目路径散列命名的文件中。移除配置同时删除对应凭据。项目换路径需重新配置。使用前应确认项目可分享，WebDAV 包含项目工作站状态，跳过符号链接、常见临时文件、缓存、版本控制目录及 .remote- 副本。
- 先选择 both、push 或 pull 预览，再显式执行。执行前复算预览摘要。以最后共同 SHA-256 为基线，单边变更按方向处理，缺失侧可补回，不传播删除。双方不同且都变更时保留本地原件和远端原件，下载为同目录 .remote-时间戳 副本，需人工合并，未解决时再次同步可能再次产生副本。下载后重开项目。逐文件更新，非整批原子事务。
- 入口在 runtime/cloud_sync.py、runtime/webdav_sync.py、runtime/mac_bridge.py 与 hosts/mac/HostApp.swift 白名单。8 个 RPC 为 cloud.detect、cloud.status、cloud.hydrate、cloud.migrate、cloud.webdav.test、cloud.webdav.configure、cloud.webdav.preview、cloud.webdav.sync。前端使用 hosts/mac/web/app.html、app.js。打包脚本保留原图标和旧包识别，更新版本与 provenance。

## 复验

从仓库根运行，设置 PYTHONPATH=.、PYTHONDONTWRITEBYTECODE=1，取消 MAC_APP_03_REAL_IMAGE、MAC_APP_05A_PREVIOUS_APP 和 LABARCHIVE_TEST_ISOLATED_PASTEBOARD。使用隔离合成项目，无可见窗口。

| 命令或范围 | 退出码与证据 |
|---|---|
| python3 tests/mac_app/cloud_sync_checks.py | 0，[cloud.json](cloud.json)。独立 tools/cloud/localhost_dav.py 子进程在回环随机端口处理真实 HTTP。两个临时项目模拟 A/B 设备，A 推送、B 拉取、B 改动回传、双方修改双份留存、过期预览、方向跳过、401、非法 URL、中文路径、忽略项、符号链接、占位、迁移校验失败及成功、配置隔离与清除。 |
| python3 tests/mac_app/export_fix_checks.py | 0，[5 项导出检查](export_fix_checks.log) |
| python3 tests/mac_app/imagej_v2_checks.py | 0，[ImageJ 1.54p](imagej_v2_checks.log) |
| python3 tests/mac_app/authoritative_checks.py | 0，[权威计算](authoritative_checks.log) |
| python3 tools/arch/check_deps.py | 0，[依赖检查](deps.log)，未修改架构规则 |
| codesign --verify --strict --deep --verbose=2 构建/mac-app/实验档案工作站.app | 0，[本地签名](signature.log) |
| node --check | hosts/mac/web/app.js、prism.js 和 tests/mac_app/node_ui_harness.js、edge_headless_verify.js 各 0 |
| CLOUD_SHOTS=1 EDGE_SHOT_DIR=docs/workstation/evidence/V0.5.0-CLOUD-SYNC/screenshots node tests/mac_app/edge_headless_verify.js | 0，[Edge](edge.log)，[欢迎页](screenshots/01-welcome.png)、[徽标进入第 4 步](screenshots/02-step4-cloud.png)。打包资源与实际 Python bridge，模拟 WK 消息通道。 |

最终运行 python3 tests/mac_app/run_tests.py 为 **PARTIAL，退出 2**。重建退出 0，6,728 项 Python 断言完成，42 项热中位均在限制内，15 条 Prism 契约一致，362 项基线无缺失或改动。总测保留禁用 NSPasteboard 和仅合成图的部分验收结果。外部 Prism 对照、硬件输入法、印刷审阅、极端尾部数值未验。见[完整结果](01-run-tests.json)与[摘要](01-run-tests.txt)。

同一云专项将 PYTHONPATH 改为打包内 Contents/Resources/AppRuntime 复测退出 0，[包内结果](cloud-packaged.json)和源码结果一致。新旧包图标、三份 Prism CSS、prism.js、权威统计模块、ImageJ helper 源码和 jar 的逐字节比较及 362 文件 SHA-256 核对退出 0，[保护记录](protected.log)。开工前 python3 docs/workstation/check.py 退出 0，收尾 python3 docs/workstation/check.py --sync 和无参数检查均退出 0，53 项任务、104 条用例，当前 WIN-01。

前期失败记录：总测两次退出 1，新增的三个输入框缺少防建议属性，首次替换未生效，随后补全。第三次退出 1，静态扫描把动态拼接的 WebDAV 名称当成未注册方法，改为完整 RPC 名。第四次及独立 deps 退出 1，测试层不允许直接导入 http、urllib，改用独立回环测试工具。云专项首次退出 1，原子重命名后重复清理临时文件，修正后通过。截图重拍以消除临时提示遮挡。

## 未测与撤回

未使用私图、系统剪贴板、真实钥匙串、真实云盘传输、真实 brctl、外部 WebDAV、真实双机或可见 WKWebView。钥匙串和 hydrate 使用替身。下一步在单独授权的隔离环境复核系统权限、真实服务兼容性及大文件表现。

施工前将原文件、旧 app 和 helper-v2 逐项复制到 /tmp/labarchive-backup-pre-0.5.0/ 并比对，新增文件原先不存在。回退时先保留后续修改，按相对路径只恢复本轮变动，移出新增的两个 runtime 模块、云测试及回环工具，按需恢复旧 app 与文档。无需回滚实验项目、其他工作区或 Git 索引。
