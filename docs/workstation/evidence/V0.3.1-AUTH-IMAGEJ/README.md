# V0.3.1-AUTH-IMAGEJ

## 引擎决定与兼容
保留 ImageSession 的官方 ImageJ 测量及 ParticleAnalyzer。新增内部 JSONL 进程复用原 helper 的协议解析和 ROI 构造，ImagePlus 缓存按内容区分。替换手写图像算法，SciPy 负责一维统计。旧工作簿、state、Prism RPC 不迁移，不重写旧测量。旋转从原通道重新派生。回退时按备份清单恢复本轮文件，移出新增 helper 与测试，重建 29。

## 范围与结果

2026-12-21，主仓 main，起点 c0ee3e8。Orca worker-show 的 admitted runtime 为 gpt-6.3-astra / medium。应用版本 0.3.1，构建 30。仅使用合成输入、隔离项目、无头 Java 和无头 Edge。无可见窗口、剪贴板、私图、邻仓、提交、推送或发布操作。

- runtime/imagej_v2/ImageJHelperV2.java 和 client.py 实现常驻 JSONL、按内容和通道索引的 12 项 ImagePlus LRU、重启、项目切换和进程退出清理。保留受保护的旧 helper 作为协议依赖，ImageSession 继续使用其官方测量及 ParticleAnalyzer。工作时可同时存在两个 JVM，关闭后检查两者。
- runtime/image_channels.py 和 mac_bridge.py 使用 Opener 与 ChannelSplitter 读取通道。旋转用原通道扩边后调用 ImageProcessor.rotate(double)，直角用 rotateRight，裁剪和缩略图由 ImageJ 副本生成。8 位和无符号 16 位单通道参与定量。16 位灰度预览使用高字节，16 位数值 49152 显示为 192，旋转后测量仍为 49152。旧测试的 191 来自先量化为 8 位的路径，本轮已更新并加验位深。JPEG 有损解码。
- runtime/wb_box_quant.py 把本次全部框和上下环带合并为单次测量请求，使用 ImageStatistics 求均值、极值、中位数和饱和像素数。runtime/gel_profile.py 使用 ImageJ 掩膜和 ProfilePlot 做膜定位及剖面，SciPy 负责检峰、峰宽、积分和倾斜拟合。修复初测中黑底旋转后黑角干扰边缘泳道的问题，保持原有误差上限。image.measure_batch 另返回 ImageJ 原始矩形统计，旧 peakAUC 仍表示按横截面积缩放的扣基线剖面积分，两者数值定义不同。
- 划痕与 IF/IHC 用当前选区的 LIMIT 统计，支持手动范围与可选 autoThreshold。rollingBallRadius 对剖面副本启用 BackgroundSubtracter，默认 0 保留旧参数语义。Transwell 沿用官方 ParticleAnalyzer 和人工增删。保留 15 条 prism.*、prism.selection_stats、wb.notebook.compute、旧 state.json 和 gray_records.xlsx 的读写路径。
- hosts/mac/web/app.js、app.html 与 hosts/mac/build-app.sh 更新来源提示及版本。tests/mac_app/edge_headless_verify.js 验证 WB 与 Prism 标记。截图见 [WB](screenshots/engine-wb.png)、[Prism](screenshots/engine-prism.png) 和 [完整目录](screenshots/)。tests/mac_app/run_tests.py 调用 imagej_v2_checks.py，剪贴板夹具默认跳过。

## 复验命令和证据

从仓库根运行。清除 MAC_APP_03_REAL_IMAGE、MAC_APP_05A_PREVIOUS_APP 和 LABARCHIVE_TEST_ISOLATED_PASTEBOARD，设置 PYTHONDONTWRITEBYTECODE=1 与 PYTHONPATH=.。以下命令最后一列为退出码。

| 命令 | 退出码 |
|---|---|
| `构建/imagej/jdk-21/Contents/Home/bin/javac --release 21 -cp 构建/imagej/ij-1.54p.jar:构建/imagej/helper -d 构建/imagej/helper-v2 runtime/imagej_v2/ImageJHelperV2.java` | 0 |
| `EDGE_SHOT_DIR="$PWD/docs/workstation/evidence/V0.3.1-AUTH-IMAGEJ/screenshots" python3 tests/mac_app/run_tests.py` | 2 PARTIAL |
| `PYTHONPATH=. python3 tests/mac_app/imagej_v2_checks.py` | 0 |
| `PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py` | 0 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 |
| `python3 tools/arch/check_deps.py` | 0 |
| `node --check hosts/mac/web/app.js` | 0 |
| `node --check hosts/mac/web/prism.js` | 0 |
| `node --check tests/mac_app/node_ui_harness.js` | 0 |
| `node --check tests/mac_app/edge_headless_verify.js` | 0 |
| `python3 docs/workstation/check.py --sync` | 0 |
| `python3 docs/workstation/check.py` | 0 |

[总测文本](01-run-tests.txt) · [原始统计](01-run-tests.json) · [独立 Java 对拍](02-imagej.json) · [科学库验证](03-library.json) · [签名及静态检查](04-verification.txt)

测试使用独立编译的 Java 类直接调用官方 JAR。ImageJ1 1.54p 的合成原始积分为 640064，剖面值 10001，0.5° 插值采样 13107。验证正负小数角、同角复现、回零原值、强制结束后的重启、原图不变和关闭后无残留 helper。包内包含 helper、helper-v2、ij-1.54p.jar 及 jre-21，不含 javac 或 jdk-21。架构初测中的测试导入问题已经修正，未放宽规则。

## 实测结果

总测退出 2，6443 项 Python 断言、87 项 Edge 检查，8 张合成截图。WB 和 Prism 两张引擎截图均已目视核对。Prism 截图中的复制提示由 Edge 模拟宿主返回，导出位置为合成项目临时目录。原生剪贴板未执行。保护基线 362 个文件无变化。Prism 数值 53 项、XML 38 项。

42 项响应时限全部通过。下表单位为毫秒，预热 1 次后取 5 次中位数。另测 1344×1096 手动框旋转，8 位 59.23 ms，16 位 61.88 ms，均低于 250 ms。

| 操作 | 中位数 | 上限 |
|---|---:|---:|
| open8 | 36.479 | 100 |
| open16 | 42.661 | 150 |
| detect16 | 67.465 | 150 |
| peak16 | 5.951 | 50 |
| peakRotate | 48.585 | 150 |
| image.rotate | 41.043 | 180 |
| image.profile | 2.989 | 150 |
| image.measure_batch | 32.457 | 80 |
| measure.wb | 13.754 | 180 |
| measure.wound | 13.555 | 180 |
| measure.transwell | 6.599 | 180 |
| measure.if_ihc | 16.338 | 180 |

## 未测及回退

未读真实图片，未做可见 WKWebView、实体输入设备、系统或隔离剪贴板、外部 Prism/Fiji、其他机器验证。滚动球仅做接口及返回长度检查，自动 Otsu 使用合成双峰数据，真实样本参数仍需复核。需本机 Python 科学库。下一步在单独授权下用隔离真实 WB 副本复核扫描、旋转和原件一致性。

修改前 12 个既有源码、测试和文档文件的只读副本按原相对路径存于 /tmp/labarchive-backup-pre-0.3.1/。回退前先比对并保留后续变动，恢复相应内容和写权限，移出新增 runtime/imagej_v2、构建/imagej/helper-v2、tests/mac_app/imagej_v2_checks.py 和本证据目录。旧应用二进制未单独快照，回退时用恢复后的脚本另建空目标，核对构建 29 和签名后再替换。
