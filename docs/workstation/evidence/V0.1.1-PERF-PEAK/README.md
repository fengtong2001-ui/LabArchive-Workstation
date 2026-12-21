# V0.1.1-PERF-PEAK　0.1.1（23）

**PARTIAL**。仅主仓本地构建，未提交、推送或发布。无头合成样本完成 6148 项 Python 断言和 42 项 Edge 检查。未提供获准使用的隔离真实 WB 图，真实扫描、旋转、原件散列未测。未开可见窗口，未测实体输入、可见 WKWebView 或外部 Prism。剪贴板仅测独立 NSPasteboard 和宿主模拟消息。

[完整结果](01-run-tests.json) · [命令摘要](01-run-tests.txt)

## 变更与兼容

- 波峰分割拖拽忽略中途丢失捕获。单击选线保留节点，主卡片和展开的曲线可编辑，零内线可重新添加。自动区间转手动时以 ROI 两端包围内线，参数修改复用内线，旋转按新 ROI 限制范围。显式 resetSplits 或 autoSplits 恢复自动检测。
- 默认开启条带定位，在精修抽屉中可关闭。新图由前端请求 initialEmpty，旧 RPC 省略该参数仍兼容。宽高比至少 2.6 的条带导入时保留全图，防止仅留下部分泳道，仍可手动定位。
- 新增 BatchGridSession，按条带将旧行压缩、缺失表头和新行一次提交。多条带仍在独立暂存工作簿中完成后再写状态。受保护的 editor.py 在施工中曾改动，已用开工备份逐字节恢复，362 项原始基线检查零差异，两份指定 CSS 与备份相同，15 项 Prism 路由检查通过。
- 原生位深投影先求和再取反除以截面宽度，旋转重新载入像素并丢弃缓存。灰度 TIFF/PNG 和单图旋转使用可选 Pillow/NumPy，保留旧降级分支。ImageJ1 1.54p 暗带和亮带差值均为 0.0。另用合成 8/16 位、双方向双极性和矩形、椭圆、多边形阈值逐像素对比快慢分支，一致。整机缺包环境未测。
- Edge 右键切换至波峰耗时 31.27 ms，鼠标加线 34.47 ms。主图与 SVG 均实拖 +40px，双击、右键、顶部删除、Delete、Backspace、清零再加和参数保留通过，未捕获异常、控制台错误和 RPC 错误均为零。参数用 DOM change 事件，鼠标与键盘用 CDP 输入。

## 响应时间（毫秒）

构建 22 取自施工前只读备份，构建 23 为当前包。两包同用 tests/mac_app/perf_peak.py，合成 1344×1096 图，JSON Lines 往返计时，预热一次后五次取中位。send6 含同步。表末等宽框取两版 MAC-APP-12B/C 证据，五次中位。阈值为严格小于。

|动作|22|23|门限|
|---|---:|---:|---:|
|open8|22.644|7.031|100|
|peak8|97.807|3.625|50|
|open16|23.469|7.539|150|
|detect16|268.374|21.997|150|
|peak16|174.858|3.565|50|
|add|168.065|3.033|25|
|move|165.363|3.028|25|
|delete|161.434|3.027|25|
|equal|161.296|3.076|25|
|reset|158.805|3.002|25|
|baseline|159.93|3.109|25|
|sensitivity|163.516|3.11|25|
|peakRotate|190.134|21.043|150|
|sync6|633.463|16.27|60|
|send6|1279.045|29.153|120|
|image.open|237.621|25.093|180|
|image.rotate|292.647|26.68|180|
|image.profile|104.35|4.669|150|
|image.recompute|103.44|4.643|25|
|paste500|10.921|10.976|30|
|project.open|10.421|10.608|100|
|document.open|1.208|1.24|50|
|document.insert_text|0.538|0.569|50|
|history.undo|0.478|0.492|30|
|history.redo|0.483|0.479|30|
|document.upgrade_frozen|1.687|1.683|50|
|references.open|0.861|0.877|50|
|references.merge|0.358|0.368|50|
|files.commit|2.772|2.971|80|
|table.edit|0.543|0.564|30|
|table.exclude|0.551|0.581|30|
|table.structure|0.531|0.542|30|
|analysis.run|2.359|2.404|80|
|graph.render|1.919|1.933|60|
|graph.update_style|1.995|1.989|60|
|graph.export_svg|1.587|1.582|60|
|export.save_asset|7.808|7.769|80|
|measure.wb|36.153|13.232|180|
|measure.wound|34.297|13.208|180|
|measure.transwell|21.238|6.151|180|
|measure.if_ihc|517.934|24.356|180|
|image.measure_batch|1331.155|29.909|80|
|rot8bitMedianMs|42.72|24.12|150|
|rot16bitMedianMs|46.49|27.53|250|
|deleteBoxMedianMs|2.28|2.15|30|
|addBoxMedianMs|2.89|2.77|30|
|moveMs|3.0|2.96|30|
|resizeMs|2.7|2.66|30|
|clearAllMedianMs|0.09|0.08|30|

另测 detect_wb_crop_roi 在同一组合成像素上的纯 Python 和 NumPy 分支，预热后六次中位 16.667 和 1.014 ms，ROI 相同。

## 核验与撤回

|命令|退出码|
|---|---:|
|env -u MAC_APP_03_REAL_IMAGE python3 -B tests/mac_app/run_tests.py|2（仅真实图待补）|
|codesign --verify --strict 构建/mac-app/实验档案工作站.app|0|
|python3 tools/arch/check_deps.py|0|
|python3 docs/workstation/check.py --sync 和无参数检查|均 0|
|node --check 逐个检查 hosts/mac/web/app.js、prism.js 和 tests/mac_app/node_ui_harness.js、edge_headless_verify.js|均 0|

撤回时先核对后续改动，按开工备份恢复 hosts/mac 下的 build-app.sh、web/app.html、web/app.js，runtime 下的 gel_profile、image_channels、mac_bridge、user_presets、wb_box_quant 五个 Python 文件，三份修改过的 mac_app 测试以及旧应用和交接三文件。新增 editors/grid/batch.py、tests/mac_app/perf_peak.py 与本证据目录单独保留。不要整仓回滚。