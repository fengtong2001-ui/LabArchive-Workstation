# V0.1.2-PEAK-ALIGN　0.1.2（24）

**PARTIAL**。主仓 main 本地重建，未提交、推送或发布。无授权真实 WB 图片，待宿主用隔离副本补做扫描、旋转及原件散列核对。未验可见 WKWebView、实体输入、外部 Prism 或系统剪贴板。复制只用独立 NSPasteboard 与模拟宿主消息。

[完整记录](01-run-tests.json) · [命令输出](01-run-tests.txt)

## 修复与复验

- app.js 和 app.css 让图片决定主卡片内层尺寸，虚线居中于拖拽热区，主图、抽屉和 SVG 使用首末采样点之差。波峰气泡相对自身父层定位，加载和窗口缩放重新计算。等宽框气泡和图片共用缩放容器。
- 新增真实 Edge --headless=new 门禁。合成图旋转 −3° 后 ROI 为 513×202，主卡片 1118 CSS px，图片 497.719 px，叠加层左、顶、高误差为 0，宽差 0.03125 px。两种模式气泡层左边和宽度误差均为 0。CDP 鼠标点击图片 35% 处，后端返回 34.96094%，虚线中心误差 0.202 px。加线前后和窗口缩放后，各气泡均在对应两线之间。
- mac_bridge.py 以手动边界首尾为旧 ROI 端点，内线按比例映射至新范围，排序、去重、排除端点，原分析器补齐新端点。Edge 实测 0° 到 −3° 边界由 [128,256,384,513,641] 变为 [139,267,395,523,651]。四道净灰度由各 446400 变为 [446499,446498,446502,446499]。打包 RPC 另测 0° 到 −3°、−6° 再回 0°，四道均通过逐道偏差小于 10% 门禁。未更改定量公式。旧项目已保存的错误切线无法自动推断原意，需复核。
- 保存状态只改顶栏 textContent，忽略过期回包。真实同步成功及模拟 sync_blot 失败均在 500 ms 检查原节点和文案，均通过。未模拟磁盘损坏。
- 首次重复构建被旧来源白名单拒绝，加入当前任务标识并保留旧版规则后重建通过。6205 项 Python 断言、51 项 Edge 检查、42 项 RPC 响应时限均通过。Edge 切换 30.87 ms、加线 35.35 ms。ImageJ1 1.54p 明暗两组 diff=(0.0,0.0)，362 项受保护基线零变化，15 条 Prism 路由一致。未修改 contracts 与两份指定 Prism CSS。

## 核验

|命令|退出码|
|---|---|
|env -u MAC_APP_03_REAL_IMAGE python3 -B tests/mac_app/run_tests.py|2，真实图待补|
|codesign --verify --strict 构建/mac-app/实验档案工作站.app|0|
|python3 tools/arch/check_deps.py|0|
|python3 docs/workstation/check.py --sync 及无参数检查|均 0|
|node --check 逐个检查 hosts/mac/web 下 app.js、prism.js 和 tests/mac_app 下 node_ui_harness.js、edge_headless_verify.js|均 0|

## 撤回

先比对开工只读备份 labarchive-backup-pre-0.1.2 和后续工作，仅恢复 hosts/mac/build-app.sh、web 下 app.html、app.js、app.css，runtime/mac_bridge.py，两份改动测试 run_tests.py、edge_headless_verify.js，旧应用包与交接三文件。单独保留本证据，避免整仓回滚。
