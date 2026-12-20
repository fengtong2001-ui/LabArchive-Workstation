# adapters/imagej/ — ImageJ1 headless sidecar 适配器（MOD-D）

本目录把 **ImageJ1 1.54p 核心**（`net.imagej:ij:1.54p`，public domain）作为无头计算引擎，经一个极薄常驻 Java helper 进程（`ij-helper`）直接调用显式 Java API；不启动任何 GUI/Java Swing 窗口，不嵌入 `IJ.run` 宏、`RoiManager`、`WindowManager`、`GenericDialog`。Python 适配器只使用标准库（`json`、`subprocess`、`tempfile`、`pathlib`、`hashlib`、`shutil`、`time`、`os`、`copy`），不导入其他适配器/编辑器/worker；不写原件，只写自身临时工作目录（`tempfile.mkdtemp`，关闭时清理）。

## 隔离资产与构建

- `构建/imagej/`（项目内隔离目录，`.gitignore` 已忽略 `构建/`，未提交）：
  - Temurin 21 JRE macOS aarch64（Adoptium 官方）：`jre-21/Contents/Home/bin/java`，版本 `21.0.13.1+2-LTS`，压缩包 SHA-256 `848feb1906c7de79de4f8391636042193fbd46eff86e26299506c4656f62c260`（与 Adoptium API checksum 一致），解压约 151MB；
  - `ij-1.54p.jar`（Maven Central `net.imagej:ij:1.54p`）：2,586,953 字节，Maven 官方 `.sha1` `5a677e50910599433e65f4b5bb390e5cd1f794dd` 校验通过，SHA-256 `2e1a09961dfb41cee66ddc821b2577a41a072566ce45a49bae69267099741e20`；
  - `helper/ImageJHelper.class`（Java 21 编译，由 `helper/ImageJHelper.java` 生成；编译使用本机已有 JDK 21 的 `javac`，未额外下载/安装依赖，运行时只用 Temurin 21 JRE）。
- 许可：ImageJ1 public domain；Temurin GPLv2+CE（仅作为隔离 JRE 使用，不修改/再分发声明）；未打包 Fiji（GPL，仅作外部可选，不随本仓库分发）。
- 编译命令（在仓库根，使用本机已有 JDK，仅生成 class 到 `构建/imagej/helper/`）：`<jdk>/bin/javac -cp 构建/imagej/ij-1.54p.jar -d 构建/imagej/helper adapters/imagej/helper/ImageJHelper.java`。

## Helper 协议（JSON-RPC over stdio，按行）

启动参数：`java -Djava.awt.headless=true -Dapple.awt.UIElement=true -Duser.home=<临时>/home -Djava.util.prefs.userRoot=<临时>/prefs -Djava.io.tmpdir=<临时>/tmp -Xmx256m -cp 构建/imagej/helper:构建/imagej/ij-1.54p.jar ImageJHelper`；ImageJ 控制台输出重定向到 stderr，stdout 只输出 JSON 响应；不传像素 base64，大图/预览经临时文件路径。方法：

| method | 说明 |
|---|---|
| `ping` | 返回 helper 版本、`IJ.getVersion()`/`getFullVersion()`、Java 版本、`headless`/`apple.awt.UIElement` 状态、已加载图像 id |
| `open_image` / `close_image` / `image_info` / `pixel_hash` | `Opener` 读 PNG/TIFF 8/16 位；校验 ByteProcessor/ShortProcessor 灰阶；返回 ImageJ 版本、宽高、位深、原始像素 SHA-256（同 `adapters/image_formats.raw_pixel_hash` 算法）；`close_image` 释放 |
| `set_calibration` | 通过 `ij.measure.Calibration` 设 `pixelWidth/pixelHeight/unit` 并绑定 ImagePlus；返回校准副本（`pixelArea`）与原始像素散列 |
| `set_pixel` | 通过 `ImageProcessor.set` 修改原始像素并返回新散列（用于验证显示调整与原始像素修改分离） |
| `measure_roi` | 支持矩形 `Roi`、椭圆 `OvalRoi`、多边形 `PolygonRoi`；`ImageStatistics.getStatistics` + `Analyzer`/`ResultsTable` 输出真实 ImageJ 结果列 `Area/Mean/StdDev/Min/Max/X/Y/XM/YM/IntDen/RawIntDen`；返回归一化 `values`（`areaPx/areaUm2/mean/stdDev/min/max/intDen/rawIntDen/centroid/roiCenter`）与原始结果表行 |
| `render_display` | 只生成显示预览（窗口 low/high、brightness、contrast、outputBitDepth 8/16、视图旋转 0/90/180/270，使用 `ImageProcessor` 像素读取与 `rotateRight/rotateLeft`），写预览二进制到临时文件，返回 `displayHash/previewSha256/rawPixelHash/previewPath/changedRawPixels=false`；不修改原始像素 |
| `threshold` | 用 `ImageProcessor.setThreshold`+`createMask` 统计阈值内外像素数/均值（不改原图） |
| `particle_analysis` | 用 `ParticleAnalyzer` + `ResultsTable` 做阈值颗粒分析（不写正式结果，不改原图） |
| `save_image` | 用 `FileSaver` 写临时 TIFF/PNG（验证 TIFF/PNG 读回，不写用户原件） |

## Python 接口（`ImageJEngine`）

- `start()` / context manager / `close()`：启动常驻进程（`ping` 计时为冷启动）、关闭时等待退出并清理临时目录；若 `构建/imagej/` 资产或 helper class 缺失则返回 `internal_error`/`imagej_helper_unavailable`。
- `open_image_file(path, image_id, display_name=None)` / `open_image_bytes(data, image_id, ...)`：按文件或 PNG/TIFF bytes（写临时文件后按路径传给 helper）打开；
- `set_calibration`、`measure_roi(image_id, roi, context)`（返回 PACT `RunResult` 兼容结构，含 `values/resultsTable/resultsTableColumns/calibration/rawPixelHash/imagejVersion` 等）、`render_display(...)`、`threshold(...)`、`particle_analysis(...)`、`save_image(...)`、`pixel_hash`、`set_pixel`、`close_image`；
- `stats()`：记录冷启动耗时、调用次数/耗时列表、当前 RSS（`ps -o rss=`）、helper 信息与资产路径，供 ADR-03 实测。

## 边界与未验

- 实测环境 macOS 27.2.1 arm64、Temurin 21.0.13.1、ImageJ 1.54p、`-Djava.awt.headless=true -Dapple.awt.UIElement=true`（`ping` 返回 headless=true/javaAwtHeadless=true/appleUiElement=true），未启动 GUI/Swing/ImageJ.app/Fiji。
- 只支持灰阶 8/16 位图像与矩形/椭圆/多边形 ROI；只实现 D01–D03/Q02 所需测量/显示操作及基础阈值/颗粒分析；未验证真实 ImageJ/Fiji 桌面程序与外部插件（PLAN 18 D04–D08 留后续卡）；未验证 TIFF 多页/压缩/彩色/宏；不执行任何宏或未知脚本。
- 未验跨平台 Windows/Linux sidecar；未做并发多进程调用、性能门槛/大规模图像基准；不写原件/个人配置（`user.home`/prefs/tmp 隔离到临时目录）。
