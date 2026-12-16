# MOD-D-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-D「ImageJ 与 Fiji」第一版内部可用图像测量/选区（M3，role 图像，depends DEMO-01；scope `editors/image、图像计算包`；accept `D01–D03 对两个配置分别验收，Q02 通过`；resume `导入合成灰阶图，分离显示与像素`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-D-build-01）
- 前置：按肥鱼复核把 FIX-DOCVER-01 置 DONE（reviewer 原文、13 项证据保留），current 改 MOD-D，置 ACTIVE（owner 我），记录 `00-pre-state.json`（1100 个受保护旧文件散列、REF-01 S2 6 文件散列、冻结 contracts 56 核对、existenceBefore 新目录 false）。
- 路线变更记录：最初按旧卡只做了少量纯 Python 骨架（`adapters/image_formats/`、`workers/image/`、`editors/image/envelope.py`+`profiles.py`），随后主人叫停；新 handoff 传达主人拍板：不做单独 spike/对账，**直接把 ImageJ1 核心 headless 接进 MOD-D**，下载批准的 Temurin 21 JRE + `ij-1.54p.jar`，删除/替换不再需要的纯 Python 测量实现，只保留 ImageJ1 helper 一条测量/处理实现。本 WORKLOG 记录的是最终交付状态。

## 1. 批准的隔离资产与校验

1. 读取 Adoptium API（`https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture=aarch64&image_type=jre&os=mac&vendor=eclipse`）得到最新 Temurin 21 JRE macOS aarch64 版本 `21.0.13.1+2-LTS`、官方下载 URL 与 checksum。下载到 `构建/imagej/OpenJDK21U-jre_aarch64_mac_hotspot_21.0.13.1_2.tar.gz`（47,946,379 字节），计算 SHA-256 `848feb1906c7de79de4f8391636042193fbd46eff86e26299506c4656f62c260`，与 Adoptium API checksum 一致；解压到 `构建/imagej/jre-21/`（262 文件、157,357,904 字节、150.068 MB）；`构建/imagej/jre-21/Contents/Home/bin/java -version` = Temurin `21.0.13.1` LTS。
2. 从 Maven Central 下载 `https://repo1.maven.org/maven2/net/imagej/ij/1.54p/ij-1.54p.jar` 到 `构建/imagej/ij-1.54p.jar`（2,586,953 字节）；获取 Maven 官方 `.sha1` `5a677e50910599433e65f4b5bb390e5cd1f794dd` 与本地计算一致；记录 SHA-256 `2e1a09961dfb41cee66ddc821b2577a41a072566ce45a49bae69267099741e20`。
3. 只下载这两项；未安装全局 Java、未下载 Fiji/其它依赖、未启动 ImageJ.app/Fiji/GUI。`构建/` 在 `.gitignore` 中，未提交。许可：ImageJ1 public domain；Temurin GPLv2+CE（隔离二进制 JRE，声明保留）；Fiji 未下载/未打包（外部可选）。
4. Helper 编译：本机已存在 JDK 21.0.12.1（`~/Library/Application Support/craft-anything/engines/jdk/Home/bin/javac`），未下载/安装 JDK；用它把 `adapters/imagej/helper/ImageJHelper.java` 编译到 `构建/imagej/helper/`（3 个 class，33,725 字节；源 SHA-256 `80391a3cffd8dbc0a59ba32023ab16a099999799e990cde8b075b05cd19fdf5b`）；运行时仅用 Temurin 21 JRE。

## 2. 最终实现

- **`adapters/imagej/helper/ImageJHelper.java`**（极薄常驻 Java helper，默认包 `ImageJHelper`）：
  - 自带轻量 JSON 解析/序列化（`MiniJson`），stdlib/无第三方依赖；按行 JSON-RPC over stdio；`System.setOut(System.err)` 把 ImageJ 控制台输出转到 stderr，stdout 仅输出 `{"id":..,"ok":true,"result":..}` 或 `{"id":..,"ok":false,"error":{code,message,reason,details,recoverable,actions}}`。
  - 显式 Java API：`Opener`/`ImagePlus`/`ByteProcessor`/`ShortProcessor`、`Calibration`、`Roi`/`OvalRoi`/`PolygonRoi`、`ImageStatistics.getStatistics`、`Analyzer`/`ResultsTable`、`ParticleAnalyzer`、`FileSaver`、`ImageProcessor`（`getPixelValue`/`set`/`rotateRight`/`rotateLeft`/`setThreshold`/`createMask`）。无 `IJ.run` 宏、`RoiManager`、`WindowManager`、`GenericDialog`、Swing/Robot 等。
  - 操作：`ping`（helper 版本、`IJ.getVersion()`/`getFullVersion()`、Java 版本、`headless`/`apple.awt.UIElement`、已加载 imageId）；`open_image`（`Opener` silent、doNotUseBioFormats；仅接受 8/16 位灰阶 ByteProcessor/ShortProcessor，否则显式 `unsupported_capability`）、`close_image`、`image_info`、`pixel_hash`、`set_pixel`（改原始像素，供分离验证）；`set_calibration`（`Calibration.pixelWidth/pixelHeight/setUnit`）；`measure_roi`（矩形/椭圆/多边形，`ImageStatistics` + `Analyzer.saveResults` 得到真实 ImageJ `ResultsTable`，返回真实列 `Area/Mean/StdDev/Min/Max/X/Y/XM/YM/IntDen/RawIntDen` 与归一化 `values`/`centroid`/`roiCenter`/`rawPixelHash`/`calibration`）；`render_display`（窗口 low/high + brightness/contrast + 输出 8/16 位 + 视图旋转 0/90/180/270，经 `ImageProcessor` 像素读取与 `rotateRight/rotateLeft` 只生成显示预览二进制写到给定预览路径，返回 `displayHash/previewSha256/rawPixelHash/changedRawPixels=false`，不改原图）；`threshold`（`setThreshold`+`createMask` 统计内外像素数/均值）；`particle_analysis`（阈值二值 mask + `ParticleAnalyzer`/`ResultsTable`）；`save_image`（`FileSaver` 写临时 TIFF/PNG）。
  - 原始像素散列算法与 `adapters/image_formats.raw_pixel_hash` 一致（`labarchive.image.raw.v1\n{width}x{height}x{bitDepth}\n` + 8 位字节/16 位大端样本），在 Java 中用 `MessageDigest` 计算。
- **`adapters/imagej/engine.py`（`ImageJEngine`）**：
  - 懒启动常驻进程：`java -Djava.awt.headless=true -Dapple.awt.UIElement=true -Duser.home=<tmp>/home -Djava.util.prefs.userRoot=<tmp>/prefs -Djava.io.tmpdir=<tmp>/tmp -Xmx256m -cp 构建/imagej/helper:构建/imagej/ij-1.54p.jar ImageJHelper`；`subprocess.Popen` 文本管道，stderr 写入临时日志（错误时读尾部），`tempfile.mkdtemp(prefix="labarchive-imagej-")` 隔离；`close()` 关闭 stdin 等待退出/必要时 terminate/kill、清理临时目录；`stats()` 返回 pid、alive、startupMs、callCount、callTimesMs、meanHotMs、maxMs、rssKb（`ps -o rss= -p`）、helper 信息。
  - 端口方法：`start()`、`open_image_file`/`open_image_bytes`（PNG 或 TIFF 字节写临时输入文件，不把像素塞 JSON）、`close_image`、`image_info`、`pixel_hash`、`set_pixel`、`set_calibration`、`measure_roi`（封装为 PACT `RunResult` 兼容 envelope：sessionId/runId/status=succeeded/inputVersions/currentVersions/paramsDigest/engine/outputs/diagnostics/applied/values/resultsTable/calibration/rawPixelHash...；失败返回冻结 PACT `ErrorResponse`）、`render_display`（自动在临时 `previews/` 生成预览文件并校验文件 SHA-256 与 helper 返回一致）、`threshold`、`particle_analysis`、`save_image`。
  - `构建/imagej/` 缺失/启动失败返回 `internal_error`（`imagej_helper_unavailable`/`imagej_helper_launch_failed`）而不崩溃；所有 helper 错误码映射冻结码 `not_found/validation_failed/unsupported_capability/unsupported_operation/invalid_request/internal_error`。
- **`editors/image/`**：
  - `profiles.py`：内部配置档 `imagej-classic`（displayBitDepth 8、显示 max 255、supportsFrameChannel false）与 `fiji`（displayBitDepth 16、显示 max 65535、supportsFrameChannel true），均 `referenceKind="internal-profile"`、`referenceStatus` 写明引擎 ImageJ1 1.54p helper、本机 ImageJ.app 1.53 未启动、Fiji 未安装、非实机验收；两者共享同一 ImageJ1 helper 测量语义，支持 bitDepth 8/16、矩形 ROI、全部指标；`profile_by_id`/`list_profiles` 校验。
  - `session.py`（`ImageSession`）：纯状态编排，不导入文件系统/Java/adapters/workers/core；`open_image_file`/`open_image_bytes` 经注入的 `image_engine` 打开并保存元数据（width/height/bitDepth/rawPixelHash/imageVersion r1/初始标定/显示状态）；`display` 只存 `windowLow/windowHigh/brightness/contrast/rotation`，`set_display_window`/`set_brightness_contrast`/`adjust_brightness`/`adjust_contrast`/`rotate_display`/`reset_display` 仅改显示状态并记录 `displaySteps`/`history`，永不改原始像素散列或 `imageVersion`；`render_display()` 调 helper 渲染临时预览并校验 `rawPixelHash` 未变；`set_pixel()` 经 helper 改原始像素，更新 `pixelHash` 与 `imageVersion`（r1→r2…），保持 `initial_pixel_hash`，不改显示状态；`set_calibration`/`reset_calibration` 经 helper `Calibration`；`select_roi`/`get_roi`/`list_rois`/`clear_roi` 支持矩形/椭圆/多边形，坐标 `origin=top-left,x-right,y-down` 0 基整数格，记录 `coordinateSystem`；`set_stack_position` classic 非 0 拒绝 `unsupported_capability`、fiji 记录 frame/channel；`measure(roi_id,label)` 调 helper 得到真实 ImageJ 结果，校验原始散列一致后构造结果行：`rowId/sequence/label/imageId/imageFile/imageVersion/profile/roiId/roiKind/roi/rect/x/y/width/height/coordinateSystem/frame/channel/calibration/unitLabel/areaUnit/method/runId/requestId/engine/inputDigest/paramsDigest/rawPixelHash/imagejVersion/values/resultsTable/resultsTableColumns/resultsTableRowString/areaPx/areaUm2/mean/stdDev/min/max/intDen/rawIntDen/integratedDensity/sum/centroid/roiCenter`；`result_table()` schema `image.results.v1` 列齐；`locate_result(rowId)` 返回原图/版本/ROI/坐标系/frame/channel/标定/values 与 `available/stale`；`threshold`/`particle_analysis` 经 helper 并记录历史；`close_image()` 释放 helper 中图像。
  - `envelope.py`/`__init__.py`/`README.md`。
- **`adapters/image_formats/`**：保留纯标准库 PNG 灰阶 8/16 位 codec（过滤器 0–4 读、确定性写、CRC/尺寸/解压长度校验、RGB/隔行/1-2-4 位显式拒绝）与 `raw_pixel_hash`；仅用于合成测试图生成/格式往返/显式拒绝，不承担最终测量。README 明确说明最终测量/处理由 `adapters/imagej` 执行。
- **删除 `workers/image/` 草稿**：此前未评审的 `envelope.py/pixels.py/measure.py/display.py/engine.py/__init__.py/README.md` 全部删除，避免与 ImageJ helper 两套测量实现矛盾。
- **`tests/image/run_tests.py`** 薄入口（仅标准库）；**`tools/image/run_image_tests.py`** 30 断言套件；**`tools/image/measure_imagej.py`** ADR-03 实测脚本；**`tests/image/README.md`** 覆盖与边界。

## 3. 测试与证据

- **D01**（`D01_classic_01/02`、`D01_fiji_01/02`）：16 位灰阶显示窗口/亮度/对比度改变预览哈希（classic 8 位 / fiji 16 位），原始像素散列与 `imageVersion` 不变、`changedRawPixels=false`、`reset_display` 恢复初始预览哈希；`set_pixel` 改原始散列与版本 r2、显示状态不变、原始散列历史保留。两配置档均 PASS。
- **D02**（`D02_classic_01/02`、`D02_fiji_01/02`）：2×2 8 位图全图/子顶行测量手算一致（面积 4/2 px、物理 24/12 µm²、均值 3/1、ImageJ 样本标准差 √(20/3)/√2、min/max/IntDen/RawIntDen），ImageJ ResultsTable 原始列齐全；结果表列含 imageVersion/roi/x/y/width/height/area/mean/calibration/frame/channel；`locate_result` 返回原图/`r1`/ROI、available/stale；椭圆 ROI 全图 areaPx4/mean3；越界 ROI 与缺失结果 ErrorResponse 合法。两配置档均 PASS。
- **D03**（`D03_classic_01/02`、`D03_fiji_01/02`）：2×3 µm 标定下 3×2 图全图 areaPx6/area36/mean3.5/RawIntDen21；`rotate_display(90)` 预览 3×2→2×3、显示窗口/亮度/对比度变，复测全部指标不变；改标定 4×5 µm 复测 area120/mean3.5/RawIntDen21、旧行保留旧标定与 area36；子区左列 areaPx2/area40/mean2.5；`reset_calibration` 回 1×1；classic 8 位显示/不支持非 0 frame（显式 `unsupported_capability/frame_channel_not_supported`），fiji 16 位显示/支持 frame/channel 并随结果行与 locate 记录 frame2/channel1；两配置档均为内部配置档。均 PASS。
- **Q02**（`Q02_classic_01`、`Q02_fiji_01`、`Q02_03`）：16 位 2×2 `[[0,2],[4,6]]` 经适配器生成 → helper 读为 ShortProcessor；标定 2×3 µm；全图 mean3.0、areaUm2 24.0、areaPx4、min0/max6、IntDen72、RawIntDen12、imageVersion r1；调亮度/对比度/窗口后显示预览哈希变、原始散列不变、复测 mean/area/rawIntDen 逐值相等；两配置档数值完全一致、显示预览字节 4 vs 8；`locate_result` 返回 r1 与 ROI [0,0,2,2]。均 PASS。
- **helper/格式/REF-01 对照**：`P01` ping 实测 `ij-helper/1.0.0`、ImageJ `1.54p`/`1.54p99`、Temurin `21.0.13.1`、`headless=true`/`javaAwtHeadless=true`/`appleUiElement=true`；`P02` 缺失文件返回 `not_found` ErrorResponse；`P03` TIFF 8 位保存/重开散列一致、阈值 in8/out24/inMean200/outMean10、颗粒 1 个/8px、椭圆/多边形 ROI 成功；`P04` 16 位 TIFF 往返散列/位深/测量一致；`A01` PNG 8/16 适配器往返/错误拒绝；`A02` 真实 helper 读 REF-01 S2 夹具：band-01 全图 mean57.5/area192/32px、ROI mean200/area48/8px/IntDen9600/RawIntDen1600；band-02 全图 38.75、ROI mean120/area36/6px；同名干扰同 ROI mean50（非200）/面积48/全图25、散列不同；全部与 REF-01 S2 独立基准一致，夹具散列不变。`Z01` 关闭 engine 后 `pgrep -f ImageJHelper` 无残留、`alive=false`。
- **ADR-03 实测**（`tools/image/measure_imagej.py` → `08-adr03-measurements.json`，单机单次，不是性能门槛）：冷启动 3 次 wall 293.584/60.269/56.900 ms（中位 60.269 ms；首次含 OS/JVM 冷缓存）；30 次热 `measure_roi` RPC mean0.3303/median0.3127/P95 0.5095/max0.5583 ms（含会话层 wall P95 0.7916/max0.962 ms）；RSS ping 后 51,840 KB、预热后 58,240 KB、热调用后 67,264 KB（`-Xmx256m`）；Temurin JRE 解压 150.068 MB/262 文件（tar.gz 47,946,379 B）、ij jar 2,586,953 B、helper classes 33,725 B；`residualHelperProcesses=[]`；ImageJ 实际 ResultsTable 输出对照记录在 ADR-03。

## 4. 自测失败与修正

1. 初版 `ImageJHelper.java` 调用 `ResultsTable.getValueAsDouble(String,int)` 编译失败（该重载只接受 int 列索引；String 列名重载为 `getValue(String,int)`）→ 改用 `rt.getValue(name,row)` 后编译通过，运行得到真实 ResultsTable 列 `Area,Mean,StdDev,Min,Max,X,Y,XM,YM,IntDen,RawIntDen`。
2. 初版 `Probe2` 测试掩膜循环把 `y<8` 写到 4 行高图导致越界（探针脚本错误，非 helper 问题）→ 用 helper 自身 `threshold`/`particle_analysis` 测试通过（in8/out24、颗粒 1 个总 8 px），确认 `ParticleAnalyzer` headless 可用。
3. 测试 `D02_*_01` 初稿按总体标准差断言 √5/1.0 假失败；实测 ImageJ `StdDev` 为样本标准差（n−1）：全图 √(20/3)=2.581988897471611、顶行 √2=1.4142135623730951 → 修正断言为 ImageJ 实际口径并在 README/ADR-03 明确记录（未放宽：仍按容差精确校验，并保留 ImageJ ResultsTable 实际值核对）。
4. 测试 `D02_*_01` 初稿 `result_table` 列清单缺少 `roi` 导致假失败 → 在 `RESULT_COLUMNS` 增加 `roi`（结果行确实包含 roi/rect/coordinateSystem），重跑通过。
5. 测试 `A02` 初稿误留一段永远为真的旧断言与 `or True`，清理为单一干净断言（同时核对 ImageJ ResultsTable Mean/IntDen/RawIntDen），未放宽。
6. ADR 测量脚本初稿 Q02 只调 brightness/contrast 未改窗口（满量程 0..65535 下 0,2,4,6 的 8 位显示值均为 0）导致 `q02DisplayChanged=false` → 增加 `set_display_window(0,4)` 后重测 `q02DisplayChanged=true` 且亮度后均值/面积仍 3.0/24.0；证据 `08-adr03-measurements.json` 已用最终重测结果。
7. 早期 `adapters/imagej/README.md` 写 jar 大小约数、profiles 状态仍写旧 ImageJ 1.53 引擎 → 更新为实际 2,586,953 字节与 ImageJ1 1.54p helper 引擎说明；`adapters/image_formats/README.md` 补充仅格式 codec、不承担最终测量。
8. 证据脱敏：对测试 stdout/json 及 ADR 测量 json 递归把仓库根/临时目录替换为 `<REPO>`/`<TMP>`/`<HOME>`，最终扫描干净。

## 5. 最终验证结果（以 09-final-check.txt 为准）

- `python3 tests/image/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-D pass=30 fail=0 contractVersion=1.0.0`；A/B 新目录两次复跑一致（去 ranAt），证据 02–07 与最终复跑一致；无残留 Java 进程。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`。
- `python3 tools/arch/check_deps.py`：exit 0、`ARCH CHECK PASS`、0 违规（165 文件/84 py/1 JS-TS、382 imports、102 解析边、无环；layers adapters=19, contracts=51, core=11, editors=26, hosts=10, shell=7, tests=35, workers=6）。
- `check.py --sync`/无参/`--baseline`：均 exit 0（`OK 34 tasks, 104 cases, current MOD-D`、`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；MOD-D prestate 1100 个受保护既有文件散列 0 变化；REF-01 S2 六个参考文件 0 变化；git index 空；未提交/推送；无 `__pycache__`/仓库内状态或备份目录残留；`构建/imagej/` 仅含批准的 JRE/ij jar/helper class（README 记录，不提交）。

## 6. 未验与边界

- **Fiji 真实程序未安装/未下载/未打包**；`fiji` 只是内部配置档（16 位显示输出 + frame/channel 元数据），不是实机 Fiji 验收；真实 ImageJ.app 1.53/Fiji 桌面程序未启动，未做真实桌面程序/插件/宏/外部打开对照（helper 的 ImageJ1 1.54p Java API 实际输出已与手算/REF-01 S2 基准对照）。
- 未实现：GUI/窗口/菜单/输入法/剪贴板/录制；彩色/RGB/多页/压缩 TIFF；通道/堆栈真实像素切换；阈值掩膜提交派生图层/撤销；批处理；宏/插件；复合图版/标尺导出（PLAN 18 D04–D08 后续卡）；STORE-01 草稿 hooks；PACT 1.0.0 `Selector` 无图像 ROI 专用类型（未改 contracts，结果行以纯 JSON 元数据供后续结果表/文档消费）。
- 未做 Windows/Linux sidecar、跨进程并发调用、多用户、磁盘满/断电/大图性能/PLAN 第 27 节正式性能门槛；ADR-03 性能为单机单次观测，不是发布门槛结论。
- `构建/imagej/` 资产不在 git 中，复建需按证据中官方 URL/校验和重新下载并用 JDK 21 编译 helper；Temurin GPLv2+CE 声明需随分发保留；ImageJ1 public domain。
- 未修改既有 `contracts/`、core/shell/hosts/editors 其余/adapters/workers 既有文件、既有各套 tests、tools/arch、旧证据、正式应用源码、分支/索引；未提交/推送。

## 7. 交接与回退

- `tasks.json`：MOD-D 置 REVIEW（owner 我，工单 MOD-D-build-01，evidence 14 项，reviewer 空，current 保持 MOD-D），不置 DONE；FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE；HANDOFF 顶部已加 MOD-D 交付条目，STATUS 已 `--sync`。
- 复核：全新临时目录运行 `tests/image/run_tests.py`（预期 30/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 03–09、ADR-03 与 08 实测；确认 `pgrep -f ImageJHelper` 为空；缺少 `构建/imagej/` 时按文档校验下载并编译 helper；通过后置 DONE。
- 回退：删除新增 `adapters/imagej/`、`adapters/image_formats/`、`editors/image/`、`tests/image/`、`tools/image/`、`docs/workstation/evidence/MOD-D/` 与 `构建/imagej/`；恢复 `tasks.json` MOD-D 为 TODO（owner=""、evidence=[]、blocker=""、原 resume），删除 HANDOFF 顶部 MOD-D 条目并运行 `check.py --sync`；既有契约/模块/旧证据/正式应用未改，回退不影响 M1。被删除的 `workers/image/` 草稿无任何旧证据/其它模块依赖，无需恢复。
