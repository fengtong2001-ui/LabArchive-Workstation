# ADR-03　图像引擎：ImageJ1 核心 headless + 自研 UI

- 日期：2026-12-16
- 状态：已采纳（MOD-D 第一版实现）
- 任务：MOD-D「ImageJ 与 Fiji」（负责人 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-D-build-01）
- 关联证据：`00-pre-state.json`、`01-env-and-files.txt`、`02-image-tests.txt/.json`、`03-d01-display-vs-pixels.json`、`04-d02-roi-measurements.json`、`05-d03-calibration-profiles.json`、`06-q02-baseline.json`、`07-adapter-ref01-check.json`、`08-adr03-measurements.json`

## 1. 决策

采用 **ImageJ1 1.54p 核心（`net.imagej:ij:1.54p` Maven jar，public domain）作为无头计算引擎**，经一个极薄、常驻的 Java helper 进程（`ij-helper`，`-Djava.awt.headless=true -Dapple.awt.UIElement=true`）以按行 JSON-RPC over stdio 直接调用显式 Java API；**自研的 viewer/ROI/标定/结果表/会话层**（`editors/image`）通过注入端口调用 helper；不嵌入 Java Swing UI，不使用宏、`RoiManager`、`WindowManager`、`GenericDialog`，不启动 ImageJ.app/Fiji/任何 GUI 窗口。像素数据经文件/临时二进制传递（读图用文件路径、显示预览写临时二进制文件），不在 JSON 中塞 base64 像素。

- 运行时与核心放入项目隔离目录 `构建/imagej/`（`.gitignore` 忽略 `构建/`，未提交、不全局安装）：Temurin 21 JRE macOS aarch64 + `ij-1.54p.jar` + 编译后的 `helper/ImageJHelper.class`（源 `adapters/imagej/helper/ImageJHelper.java`）。
- 本机无系统 Java 运行时；helper class 用本机已有 JDK 21.0.12.1 的 `javac` 编译到 `构建/imagej/helper/`，运行时只用下载的 Temurin 21.0.13.1 JRE（未额外下载/安装依赖）。
- `workers/image/` 此前未评审的纯 Python 测量草稿已删除；最终测量/显示/阈值/颗粒分析只保留 ImageJ1 helper 一条实现，避免两套互相矛盾的数值逻辑。`adapters/image_formats/` 仅保留 PNG 灰阶格式 codec/合成图生成/显式拒绝，不承担最终测量。

## 2. 背景与选项对比

| 选项 | 结论 | 理由 |
|---|---|---|
| 纯 Python 重写像素/ROI/统计 | 否决（删除草稿） | 主人明确要求“直接把 ImageJ 操作接进 MOD-D”；重写会形成第二套与真实 ImageJ 可能分歧的测量实现，且无法直接调用 ImageJ ROI/标定/颗粒分析。 |
| 嵌入 ImageJ GUI / 启动 ImageJ.app | 否决 | 边界禁止启动任何 GUI/Java Swing 窗口；CI/无头环境不可靠，也无法保证无弹窗/无残留进程；只允许 headless 显式 API。 |
| 外部 ImageJ 桌面程序脚本/宏 | 否决 | 未授权启动外部 GUI/宏；`IJ.run` 宏/插件解析面大且不可控；Fiji 未安装且 GPL 不随仓库分发。 |
| 其他第三方图像库（OpenCV/scikit-image 等） | 否决 | 新增大型依赖/安装未批准；非输入明确指定路线；许可/打包成本高。 |
| **ImageJ1 核心 jar + 极薄常驻 Java helper + 自研会话/ROI/结果表** | **采纳** | 直接使用真实 ImageJ1 1.54p `Opener`/`ImagePlus`/`ImageProcessor`/`Roi`/`Calibration`/`ImageStatistics`/`Analyzer`/`ResultsTable`/`ParticleAnalyzer`/`FileSaver`；headless 可运行；许可简单（ImageJ1 public domain）；仅 2.6MB jar + 隔离 JRE；ROI/标定/测量输出直接来自 ImageJ 实际结果表，可与手算/REF-01 S2 基准对照。 |

## 3. 许可、来源与校验

| 资产 | 版本/来源 | 校验 | 许可/分发 |
|---|---|---|---|
| ImageJ1 核心 jar | `net.imagej:ij:1.54p`，`https://repo1.maven.org/maven2/net/imagej/ij/1.54p/ij-1.54p.jar`，2,586,953 字节 | Maven 官方 `.sha1` `5a677e50910599433e65f4b5bb390e5cd1f794dd` 与本地计算一致；SHA-256 `2e1a09961dfb41cee66ddc821b2577a41a072566ce45a49bae69267099741e20`；`IJ.getVersion()=1.54p`、`getFullVersion()=1.54p99` | ImageJ1 public domain；放 `构建/imagej/ij-1.54p.jar`，不提交 |
| Temurin 21 JRE（macOS aarch64） | Adoptium 官方 `https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_aarch64_mac_hotspot_21.0.13.1_2.tar.gz`，47,946,379 字节 | ZIP/TAR SHA-256 `848feb1906c7de79de4f8391636042193fbd46eff86e26299506c4656f62c260`（与 Adoptium API checksum 一致）；解压 262 文件 / 157,357,904 字节（150.068 MB）；`java -version` = Temurin 21.0.13.1+2-LTS | GPLv2 with Classpath Exception；未修改二进制，放 `构建/imagej/jre-21/`，不全局安装、不提交；声明保留在 `01-env-and-files.txt` 与测量 JSON |
| helper | `adapters/imagej/helper/ImageJHelper.java`（源，SHA-256 `80391a3cffd8dbc0a59ba32023ab16a099999799e990cde8b075b05cd19fdf5b`）；编译产物 `构建/imagej/helper/*.class`（3 文件 33,725 字节） | 本地已有 JDK 21.0.12.1 `javac -cp 构建/imagej/ij-1.54p.jar -d 构建/imagej/helper ...` | 项目自写薄胶水；运行时只用 Temurin JRE |
| Fiji | 未下载、未安装、未打包 | — | GPL；仅作为未来外部可选，不随仓库分发；本卡仅内部 `fiji` 配置档（`referenceKind=internal-profile`），不冒充实机 Fiji |

## 4. Sidecar 架构与接口

```
tests/image / 未来宿主
   └─ editors/image.ImageSession（纯状态编排：显示状态/ROI/标定/结果表/历史；不 import 文件系统/Java）
        └─ image_engine 端口（注入）
             └─ adapters.imagej.ImageJEngine（Python stdlib：子进程生命周期、临时目录、协议打包）
                  └─ java -Djava.awt.headless=true -Dapple.awt.UIElement=true
                          -Duser.home=<tmp>/home -Djava.util.prefs.userRoot=<tmp>/prefs
                          -Djava.io.tmpdir=<tmp>/tmp -Xmx256m
                          -cp 构建/imagej/helper:构建/imagej/ij-1.54p.jar ImageJHelper
                       └─ ImageJHelper（JSON-RPC over stdio，stdout 仅协议，控制台转 stderr）
                            ├─ ij.io.Opener / ImagePlus / ByteProcessor / ShortProcessor
                            ├─ ij.measure.Calibration
                            ├─ ij.gui.Roi / OvalRoi / PolygonRoi
                            ├─ ij.process.ImageStatistics + ij.plugin.filter.Analyzer + ij.measure.ResultsTable
                            ├─ ij.plugin.filter.ParticleAnalyzer（阈值颗粒分析）
                            └─ ij.io.FileSaver（临时 TIFF/PNG 往返验证）
```

- 每个 `ImageJEngine` 懒启动一个常驻 JVM；请求/响应按行 JSON，`id` 回显；`close()` 关闭 stdin 等进程退出并删除临时目录（含隔离 `user.home`/prefs/tmp/inputs/previews）；`tests/image` 的 `Z01` 验证关闭后 `pgrep -f ImageJHelper` 无残留进程。
- 隐私/配置隔离：`user.home`、`java.util.prefs.userRoot`、`java.io.tmpdir` 均重定向到 helper 临时目录；不读取/写入用户个人配置；所有测试只写临时目录（REF-01 S2 夹具只读）。
- Helper 方法：`ping`、`open_image`、`close_image`、`image_info`、`pixel_hash`、`set_pixel`、`set_calibration`、`measure_roi`、`render_display`、`threshold`、`particle_analysis`、`save_image`。
- 图像测量路径：`ImageSession.select_roi`（矩形/椭圆/多边形）→ `set_calibration`（ImageJ `Calibration`）→ `measure`（helper `Roi` + `ImageStatistics` + `Analyzer.saveResults` 得到真实 ImageJ 结果表）→ 结果行保存 `imageId/imageFile/imageVersion/roiId/roi/rect/x/y/width/height/coordinateSystem(origin=top-left,x-right,y-down)/frame/channel/calibration/unitLabel/resultsTable/values`；`locate_result(rowId)` 可反查原图版本与 ROI，并在原始像素被修改后标 `stale`。
- 显示路径：`display` 状态（windowLow/High、brightness、contrast、rotation、输出位深 8/16）只传给 helper `render_display`；helper 通过 `ImageProcessor` 读取原始像素生成显示预览到临时二进制文件并返回 `displayHash/previewSha256/rawPixelHash/changedRawPixels=false`；显示旋转用 `ImageProcessor.rotateRight/rotateLeft` 只作用于预览，不改原始像素；`reset_display` 复原显示状态并得到与初始相同的 `displayHash`。
- 两个内部配置档（都驱动同一真实 ImageJ1 helper，仅显示/能力配置差异）：`imagej-classic`（8 位显示输出，`supportsFrameChannel=false`，非 0 帧/通道拒绝 `unsupported_capability`）；`fiji`（16 位显示输出，`supportsFrameChannel=true`，记录 frame/channel 元数据；不实现真实堆栈像素加载）。两者 `referenceKind=internal-profile`，不是实机 Fiji/ImageJ 验收。

## 5. Headless 可用项与禁区（实测）

| 项目 | 结果 |
|---|---|
| `-Djava.awt.headless=true -Dapple.awt.UIElement=true` | `ping` 实测 `headless=true`、`javaAwtHeadless="true"`、`appleUiElement="true"`；ImageJ `1.54p`、Java `21.0.13.1`（Eclipse Adoptium） |
| `Opener` 读图 | PNG 8/16 位灰阶（ByteProcessor/ShortProcessor）、TIFF 8/16 位（由 `FileSaver` 写出的单页 TIFF）读回成功；原始像素散列一致；16 位 PNG/TIFF 值 0,2,4,6 读取正确；未验证彩色/多页/压缩 TIFF/大规模图像 |
| `Calibration` | 设 `pixelWidth=2,pixelHeight=3,unit="um"` 后 `ImageStatistics.area` 物理面积 24（4 px×6）；`getUnit()` 返回 `µm`；旧结果行保留旧标定 2×3，再次改标定 4×5 后面积 120 |
| `Roi`/`OvalRoi`/`PolygonRoi` + `ImageStatistics` + `Analyzer`/`ResultsTable` | 矩形全图/子区、椭圆、多边形 ROI 均通过；结果表真实列 `Area, Mean, StdDev, Min, Max, X, Y, XM, YM, IntDen, RawIntDen` 与归一化字段一致 |
| `ParticleAnalyzer` | 对阈值掩膜（8×4 band-01，100–255）通过 `ParticleAnalyzer` + `ResultsTable` 检出一个颗粒、面积 8 px；未测多颗粒/孔洞/边界排除等完整选项 |
| `FileSaver` | headless 写临时 TIFF 成功并可用 `Opener` 重开（8/16 位、散列一致）；仅用于测试临时文件，不写用户原件 |
| 禁用项静态核对 | `adapters/imagej/helper/ImageJHelper.java` 中无 `IJ.run(`、`runMacro`、`RoiManager`、`WindowManager`、`GenericDialog`、`ij.plugin.frame`、`javax.swing`、`java.awt.Robot/Window`、`showDialog(`；`tests/image` `B07`/`B05` 断言 |

## 6. 实测性能/资源（ADR-03 证据，2026-12-16，macOS 27.2.1 arm64）

数据来自 `tools/image/measure_imagej.py` 一次完整运行，已存 `08-adr03-measurements.json`（单机单次结果，不是 PLAN 第 27 节正式性能验收门槛）：

| 指标 | 实测 |
|---|---|
| 冷启动（全新 helper JVM 启动 + `ping`，3 次 wall time） | `293.584 ms`（首次，含 OS/JVM 冷缓存）、`60.269 ms`、`56.900 ms`；中位数 `60.269 ms`；引擎内部计时 `287.402 / 58.490 / 55.329 ms` |
| 热调用（30 次 `measure_roi` Q02 全图，预热 1 次后） | RPC 计时 mean `0.3303 ms`、median `0.3127 ms`、P95 `0.5095 ms`、max `0.5583 ms`；包含 Python 会话层的 wall mean `0.618 ms`、median `0.5936 ms`、P95 `0.7916 ms`、max `0.962 ms` |
| 内存（`ps -o rss=` helper JVM，`-Xmx256m`） | `ping` 后 `51,840 KB`（≈50.6 MiB）；预热后 `58,240 KB`；30 次热调用后 `67,264 KB`（≈65.7 MiB） |
| 体积 | Temurin JRE 解压后 `157,357,904 B`（150.068 MB，262 文件），下载 tar.gz `47,946,379 B`（保留用于校验）；`ij-1.54p.jar` `2,586,953 B`（约 2.47 MiB）；helper classes `33,725 B`（0.032 MB，3 文件） |
| 残留 | `close()` 后 `pgrep -f ImageJHelper` 为空，`residualHelperProcesses=[]` |

## 7. 与 ImageJ 实际输出对照（不是凭记忆）

以下为 helper 返回的真实 ImageJ `Analyzer/ResultsTable` 输出，经 `tests/image` 与手算/REF-01 S2 独立基准核对：

| 图像/ROI | 标定 | 独立基准（手算 / REF-01 S2） | ImageJ 1.54p 实际输出（resultsTable，节选） |
|---|---|---|---|
| Q02 合成 2×2 16 位灰度 `[[0,2],[4,6]]` 全图 | 2×3 µm | 均值 3，面积 24 µm²，RawIntDen=12 | `Area=24, Mean=3, StdDev=2.581988897471611, Min=0, Max=6, X=2, Y=3, XM=2.333333333, YM=4, IntDen=72, RawIntDen=12`；均值/面积精确一致；ImageJ StdDev 为样本标准差 √(20/3) |
| Q02 仅调亮度/对比度/窗口后复测 | 同上 | 均值/面积/RawIntDen 不变 | `Mean=3.0, Area=24.0, RawIntDen=12`；显示预览 `displayHash` 改变而 `rawPixelHash` 保持 `603e86f6…` |
| REF-01 S2 `band-01.png` 全图（8×4，8 位） | 2×3 µm | 均值 57.5，面积 192 µm²，32 px | `Area=192, Mean=57.5, StdDev=83.58885556217137, Min=10, Max=200, X=8, Y=6, XM=8, YM=6, IntDen=11040, RawIntDen=1840` |
| REF-01 S2 `band-01.png` ROI (2,1,4,2) | 2×3 µm | 均值 200，面积 48 µm²，8 px | `Area=48, Mean=200, StdDev=0, Min=200, Max=200, IntDen=9600, RawIntDen=1600` |
| REF-01 S2 `band-02.png` 全图 / ROI (1,1,3,2) | 2×3 µm | 全图均值 38.75/面积 192；ROI 均值 120/面积 36 | 全图 `Area=192, Mean=38.75`；ROI `Area=36, Mean=120, IntDen=4320, RawIntDen=720` |
| 同名干扰图 `distractor/band-01.png` 同 ROI (2,1,4,2) / 全图 | 2×3 µm | 同 ROI 均值 50（非 200），全图 25 | 同 ROI `Area=48, Mean=50`；全图 `Mean=25`；原始像素散列 `e54d17c6…` 与 `band-01` 不同；`display_name` 均为 `band-01.png`，结果行保存 `imageId/imageVersion` 身份 |
| D01 16 位图显示调整/复原 | 默认 1×1 | 显示变、原始像素散列不变、可复原 | 两配置档 `displayHash` 初值→调整后改变→`reset_display` 恢复初值；`rawPixelHash` 不变；classic 预览 4 字节/8 位，Fiji 预览 8 字节/16 位；`set_pixel` 改变原始散列与版本 r2，显示状态不变 |
| D03 标定/旋转/显示调整后复测 | 2×3 µm→4×5 µm | 旋转/显示变化测量值不变；物理面积按标定换算 | 3×2 图全图初测 `AreaPx=6, Area=36, Mean=3.5, StdDev` 样本口径；`rotate_display(90)` 预览 3×2→2×3、显示变，复测 `Area=36, Mean=3.5`；改标定 4×5 复测 `Area=120, Mean=3.5`；旧行保留 `Area=36` 与 2×3 标定 |

说明：ImageJ `StdDev` 使用样本标准差（分母 n−1）；`IntDen = Area(物理单位²) × Mean`，`RawIntDen = sum(原始像素)`；`X/Y` 为 ROI 中心/标定坐标，`XM/YM` 为强度质心（`*Centroid` 归一化另同时给出像素坐标与标定坐标）。

## 8. 后果、风险与未验

**正面**：真实 ImageJ1 API 直接接入；测量/标定/显示处理只有一条实现；结果表/定位/版本元数据完整；许可简单；headless 可纯无头运行；测试 30/30 通过且与手算/REF-01 S2 基准一致。

**代价/风险**：
- 需要随应用管理一个常驻 JVM sidecar（冷启动约 60ms 中位/首次约 294ms，RSS 约 51–66MB，隔离 JRE 解压约 150MB + jar 2.6MB）；必须确保生命周期清理（本卡已在 `close()` 后验证无残留进程/临时目录清理），跨平台（Windows/Linux）尚未验证。
- `构建/imagej/` 是本地隔离资产（`.gitignore` 忽略，未提交）；发布/复建需按 `01-env-and-files.txt` 的官方 URL/校验和重新下载 JRE 与 jar，并用本机或提供 JDK 编译 helper；Temurin GPLv2+CE 声明需随分发保留。
- 仅支持灰阶 8/16 位 PNG/TIFF、矩形/椭圆/多边形 ROI 与 D01–D03/Q02 所需操作及基础阈值/颗粒分析；未验证真实 ImageJ/Fiji 桌面程序、插件、宏、多页/彩色/压缩 TIFF、多通道堆栈、阈值掩膜提交、批处理、复合图版/标尺导出（PLAN 18 D04–D08 后续卡）。
- `imagej-classic`/`fiji` 是内部配置档（`referenceKind=internal-profile`），不是实机 ImageJ/Fiji 验收；Fiji 未安装/未打包，不声称 Fiji 通过。
- 未做 GUI/Java Swing/窗口/菜单/输入法/剪贴板/录屏；未做多进程并发、跨文件系统/性能门槛；`ImageSession` 未接 STORE-01 草稿 hooks；PACT 1.0.0 冻结 `Selector` 尚无图像 ROI 专用 selector，未改 contracts，结果行以纯 JSON 元数据供后续消费。
