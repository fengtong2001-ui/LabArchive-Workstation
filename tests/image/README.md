# tests/image/ — MOD-D ImageJ1 headless 图像测试入口

仅 Python 3.9 标准库；无 GUI/Java Swing/ImageJ/Fiji 窗口，无宏/插件执行，无网络；测试写入只发生在全新 `--workdir`、`--out-dir` 以及 ImageJ helper 的临时进程目录（关闭时清理）；隔离资产位于 `构建/imagej/`（Temurin 21 JRE + `ij-1.54p.jar` + 编译后的 helper class，`.gitignore` 忽略，不提交）。

`tests/image/run_tests.py` 为薄入口（仅标准库），套件实现位于 `tools/image/run_image_tests.py`，保持 ARCH-01 copied-workspace 夹具与 M1 回归不变。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/image/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测：**30 PASS / 0 FAIL**，退出 0（`SUMMARY MOD-D pass=30 fail=0 contractVersion=1.0.0`）。

输出：

- `02-image-tests.json`：30 条断言结果 + helper 冷启动/调用统计
- `03-d01-display-vs-pixels.json`：16 位灰阶显示/亮度/对比度/窗口调整、复原、原始像素散列不变，两配置档
- `04-d02-roi-measurements.json`：2×2 合成图全图/子区手算测量、结果表、反查原图/ROI，两配置档
- `05-d03-calibration-profiles.json`：标定/单位换算/显示旋转/显示调整不影响测量、旧结果保留旧标定、两配置档能力差异
- `06-q02-baseline.json`：Q02 四像素 0,2,4,6 @ 2×3 µm 全图均值 3/面积 24 µm²、仅调亮度数值不变，两配置档
- `07-adapter-ref01-check.json`：PNG 8/16 适配器往返/显式拒绝、REF-01 S2 条带/同名干扰图图像基线对照

## 覆盖（30 条断言）

- **B01–B08 边界**：契约版本/Schema；冻结 contracts 56 文件 0 差异；MOD-D 前 1100 个受保护既有文件散列 0 变化；REF-01 S2 六个参考文件散列 0 变化；`editors/image` 仅 `copy/math/hashlib/json` 等同目录/白名单导入、无 os/pathlib/tempfile/shutil/subprocess、无 GUI/Java/网络 token；`adapters/image_formats` 仅标准库；`workers/image` 草稿实现已移除（无两套矛盾测量）；helper 资产存在（JRE/java、`ij-1.54p.jar`、`ImageJHelper.class`、源文件）且 Java 源无 `IJ.run`/宏/`RoiManager`/`WindowManager`/`GenericDialog`/Swing/Robot 等禁用 API；错误码属于冻结集合。
- **P01–P04 helper**：`ping` 返回 helper `ij-helper/1.0.0`、ImageJ `1.54p`（full `1.54p99`）、Temurin `21.0.13.1`、`headless=true`、`java.awt.headless=true`、`apple.awt.UIElement=true`；缺失文件返回 PACT `not_found` ErrorResponse Schema 合法且进程存活；TIFF 8 位保存/重开散列一致、阈值 100–255（in=8/out=24/inMean=200/outMean=10）、颗粒 1 个总 8 px、椭圆/多边形 ROI 成功；16 位 TIFF 保存/重开散列、位深、均值 3/面积 24 µm²/RawIntDen 12 一致。
- **D01（两配置档各 2 条）**：16 位灰阶 `[[0,16384],[32768,65535]]` 打开；ImageJ 原始散列与适配器算法一致；初始显示预览文件存在、哈希匹配、输出位深/字节数符合配置（classic 8 位 4 字节 vs fiji 16 位 8 字节）；`adjust_brightness(0.25)`/`adjust_contrast(1.5)`/`set_display_window(0,32768)` 后显示预览哈希/字节变化而原始像素散列、`imageVersion`、`changedRawPixels=false` 不变；`reset_display()` 后显示预览与初始完全一致、窗口/亮度/对比度/旋转复原；历史记录含 3 次显示操作。`set_pixel` 修改原始像素 → 散列变、版本 r1→r2、`original_raw_pixel_hash` 保持、显示状态不变、`reset_display` 不回退像素。
- **D02（两配置档各 2 条）**：2×2 8 位合成图 `[[0,2],[4,6]]` 标定 2×3 µm；全图 ROI：`areaPx=4`、`areaUm2=24.0`、`mean=3.0`、`stdDev=2.581988897471611`（ImageJ 样本标准差 n−1=√(20/3)）、`min=0`、`max=6`、`intDen=72`、`rawIntDen=12`；子区顶行：`areaPx=2`、`areaUm2=12`、`mean=1.0`、`stdDev=√2`、`min=0/max=2`、`intDen=12`、`rawIntDen=2`；结果行含 `imageId/imageFile/imageVersion=r1/profile/roiId/rect/coordinateSystem(origin=top-left,x-right,y-down)/frame=0/channel=0/calibration(pw2,ph3,area6,µm)` 与 ImageJ `resultsTable` 原始列（Area/Mean/StdDev/Min/Max/X/Y/XM/YM/IntDen/RawIntDen）；`result_table` 列齐；`RunResult` Schema 合法。`locate_result` 从两行找回原图文件/`imageVersion=r1`/ROI `[0,0,2,2]`/`[0,0,2,1]`、available=true/stale=false；椭圆 ROI 全图 areaPx=4/mean3；越界 ROI `validation_failed/roi_out_of_bounds`、缺失结果 `not_found` ErrorResponse 合法。
- **D03（两配置档各 2 条）**：3×2 8 位 `[[1,2,3],[4,5,6]]` 标定 2×3 µm；全图初测 `areaPx=6`、`areaUm2=36`、`mean=3.5`、`rawIntDen=21`、`intDen=126`；`rotate_display(90)` 后预览形状 3×2→2×3、窗口/亮度/对比度变化预览哈希变，但原始散列不变、复测 area/mean/stdDev/min/max/intDen/rawIntDen 与初测一致；改标定 4×5 µm 后复测 areaPx=6/areaUm2=120/mean=3.5/rawIntDen=21、旧结果行保留旧标定 2×3 与 areaUm2=36；子区左列 areaPx=2/areaUm2=40/mean=2.5；`reset_calibration` 回 1×1 µm。经典档：`displayBitDepth=8`、`supportsFrameChannel=false`、`referenceKind=internal-profile`/状态含“非实机”；非 0 frame `set_stack_position(1,0)` 拒绝 `unsupported_capability/frame_channel_not_supported`；默认 0/0 成功。Fiji 档：`displayBitDepth=16`、`supportsFrameChannel=true`、内部配置档；`set_stack_position(2,1)` 成功，ROI 结果行与 `locate_result` 携带 frame=2/channel=1，均值仍 3.5。
- **Q02（两配置档 + 对比）**：16 位 2×2 `[[0,2],[4,6]]` PNG 经适配器生成后打开；标定 2×3 µm；全图初测均值 3.0、面积 24.0 µm²、`areaPx=4`、min0/max6、IntDen72、RawIntDen12、imageVersion r1；调亮度/对比度/窗口后显示预览哈希变、原始散列不变，复测 mean/area/rawIntDen 与初测逐值相等；`locate_result` 返回 r1 与 ROI `[0,0,2,2]`；两配置档 Q02 数值完全一致，显示预览字节 classic 4 vs fiji 8（输出位深不同）；ImageJ 结果表实际列同存于 JSON。
- **A01–A02 适配器与 REF-01 S2 对照**：PNG 8 位/16 位适配器 roundtrip 像素/位深/`pixelHash` 一致；非 png `unsupported_format`、坏 PNG `invalid_request`、RGB PNG `unsupported_capability` ErrorResponse 合法；`externalImageJOpen=unverified`/`originalWriteEnabled=false`。用真实 ImageJ helper 读 REF-01 S2 只读夹具：band-01 全图 mean 57.5/area 192 µm²/32 px、条带 ROI (2,1,4,2) mean 200/area 48 µm²/8 px/IntDen 9600/RawIntDen 1600；band-02 全图 mean 38.75/area192、ROI (1,1,3,2) mean120/area36/6 px；同名干扰 `distractor/band-01.png` 同 ROI mean50（非 200）/area48、全图 mean25、原始散列与原图不同；全部与 REF-01 S2 独立基准一致，夹具散列未变。
- **Z01 进程清理**：`ImageJEngine.close()` 后 `pgrep -f ImageJHelper` 无残留进程，`alive=false`，临时目录清理。

## 边界与未验

- 测试通过真实 ImageJ1 1.54p Java API 完成；未启动任何 GUI/Java Swing、ImageJ.app、Fiji、宏/插件；`ping` 明确记录 `headless=true`/`java.awt.headless=true`/`apple.awt.UIElement=true`。未验证真实 ImageJ/Fiji 桌面程序界面/插件/外部打开（Fiji 未安装、不打包 GPL 发行）。
- 两个配置档是内部配置档（`referenceKind=internal-profile`），不是实机 Fiji/ImageJ 验收；Fiji 档仅额外支持 frame/channel 元数据记录与 16 位显示输出，不实现真实堆栈像素切换。
- 未实现 GUI/窗口/菜单/输入法/剪贴板/录制；未实现阈值掩膜提交派生图层、批处理、宏/插件、复合图版/标尺导出（D04–D08 后续卡）；未做 STORE-01 草稿 hooks；未做跨平台 Windows/Linux 与性能门槛。
