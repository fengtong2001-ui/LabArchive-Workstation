# V0.1-RELEASE-FIX · 0.1.0 (22)

本地构建位于 `构建/mac-app/实验档案工作站.app`。未发布、未提交。当前为部分验收，原图访问受限，尚未验证真实图片扫描、旋转或原件散列。项目内测试使用隔离合成夹具。

## 改动与兼容性

- WB 明确提供 bands 时按名单同步，空数组删除该膜组和蛋白的旧行。省略该字段时兼容旧调用。无内参导入过滤排除孔。每批在独立工作簿中删除和追加，写新草稿，最后原子替换工作区状态。
- 16 位波峰与等宽框基于原生强度值，预览仍为 8 位。旋转变换手裁 ROI 的四角，取轴对齐包围框。预览版本不匹配时重新发送图像。前端丢弃迟到响应，乐观操作失败恢复快照并提示。
- Prism 保存 PNG、PDF 时必须携带发起项目 ID。导出和复制会等待防抖编辑完成。PNG 必须有可见内容，PDF 做文件结构检查。临时文件通过独占硬链接发布，保留重名文件。
- Swift 逐请求持有 PDF 导出器，按矢量 PDF 或位图 PNG 确认写入。关闭 Python 时限时等待并在必要时强制结束。
- 成功和失败的测试产物均在落盘前脱敏。历史 MAC-APP-07 至 13 及 09A、11A/B、12A/B/C 共 13 个目录已扫描。版本、构建号及重复打包的来源校验同步更新。
- 原有两处已跟踪改动均保留。主仓目标文件原本未跟踪。[逐文件变更和摘要](changes.json) 以施工前只读备份为准，含 12 个源码和测试文件、23 个历史证据文件及 3 个交接文件。[源码差异](source.diff) 已替换机器路径，仅用于审阅。撤回时按清单比对修改后摘要，逐项恢复备份及旧应用，单独保留新证据。

## 验证范围

|命令|退出码|说明|
|---|---|---|
|`env -u MAC_APP_03_REAL_IMAGE python3 -B tests/mac_app/run_tests.py`|2|PARTIAL，真实图片输入未提供，指定带原图命令未运行|
|`codesign --verify --strict 构建/mac-app/实验档案工作站.app`|0|本地签名|
|`python3 tools/arch/check_deps.py`|0|依赖方向|
|`python3 docs/workstation/check.py --sync` 和 `python3 docs/workstation/check.py`|0|交接与看板|
|`node --check hosts/mac/web/app.js hosts/mac/web/prism.js tests/mac_app/node_ui_harness.js tests/mac_app/edge_headless_verify.js`|0|另对四个文件逐个检查，均为 0|

本轮共 5097 项 Python 断言，Edge 通过 30 项。中位耗时（毫秒）为开条带 214.64、删除 2.17、添加 2.81、移动 3.01、改尺寸 2.69、清空 0.08、8 位旋转 42.98、16 位旋转 46.87。ImageJ1 暗带和亮带差值为 0.0 和 0.0，16 位波峰低位测试差值 38.4。

[机器记录](01-run-tests.json) 和 [测试摘要](01-run-tests.txt) 包含构建、打包 RPC、ImageJ1、Edge、独立 NSPasteboard 和受保护基线结果。新增专项覆盖错项目、空 PNG、纯白 PNG、残缺 PDF、12 个并发同名文件、白名单、失败批次、无内参排除、清空后重开、手裁旋转和旧预览版本。Node 使用模拟宿主和 PNG 夹具，Edge 使用真实无头浏览器和模拟宿主复制接口。

补充隔离探针均退出 0。分别注入追加行、写草稿和写工作区状态异常，内存行与全部夹具文件散列保持一致。提取 PythonBridge 和 JSONLineReader 单独编译，日志重定向至临时目录，模拟 Python 忽略 SIGTERM，约 1.94 秒后进程已不存在。未运行可见窗口、实际系统剪贴板、可见 WKWebView 的 PDF 并发导出、第三方粘贴或外部 Prism。

迭代中发现并修复 Prism 同步变量初始化顺序、重复打包的来源白名单和并发测试依赖检查问题。依赖规则未改动。

## 独立全量复核补充（PASS）

协调者随后在宿主机挂载只读外部 WB 样本副本完成全量复核（原件 SHA-256 前后逐字节一致，未在公开仓库保留任何原图或本机路径），五条核验命令全部退出码 `0`：

- `MAC_APP_03_REAL_IMAGE=<PRIVATE_READONLY_IMAGE> python3 tests/mac_app/run_tests.py`：退出码 `0`（**5,273** 项 Python 断言全绿、30 项无头 Edge 校验全绿、隔离 `NSPasteboard` 矢量/位图双通道 PASS、ImageJ1 对账 `diff=(0.0, 0.0)`、362 项受保护基线零改动；中位耗时：开条带 `214.6ms`、删框 `2.3ms`、加框 `2.9ms`、移改框 `3.0ms`、清空 `0.1ms`、8 位旋转 `42.7ms`、16 位旋转 `46.5ms`）；
- `codesign --verify --strict`（`0.1.0` / 构建 `22`）、`tools/arch/check_deps.py`（0 违规）、`docs/workstation/check.py`（48 tasks / 104 cases）、`node --check` 全部退出码 `0`；
- 全仓脱敏复扫：个人本机绝对路径、用户名、真实样本名与常见密钥模式全部归零。未在无头环境验证的真实可见窗口/第三方应用粘贴效果维持如实登记。
