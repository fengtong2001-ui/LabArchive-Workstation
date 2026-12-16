# MOD-D-build-01 证据入口（ImageJ1 核心 headless + 自研会话/ROI/结果表）

工单：MOD-D「ImageJ 与 Fiji」第一版内部可用图像测量/选区（M3，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
路线：按主人拍板，直接接入 **ImageJ1 核心 1.54p**（`net.imagej:ij:1.54p`，public domain）作为 headless 引擎 + 自己的 viewer/ROI/结果表/会话层；常驻极薄 Java helper（`ij-helper`，`-Djava.awt.headless=true -Dapple.awt.UIElement=true`），只用显式 Java API；不嵌入 Java Swing、不启动任何 GUI/ImageJ.app/Fiji、不使用宏/`RoiManager`/`WindowManager`/`GenericDialog`；未下载/安装其它依赖；未提交/推送。详见 `ADR-03-image-engine.md` 与 `08-adr03-measurements.json`。

## 复验命令（仓库根，全新空临时目录）

```sh
python3 tests/image/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out   # 预期 30 PASS / 0 FAIL，exit 0
python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out        # 既有 6/6、215 断言
python3 tools/arch/check_deps.py                                                # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

`构建/imagej/`（隔离资产，`.gitignore` 忽略 `构建/`，未提交）：Temurin 21.0.13.1+2-LTS JRE、`ij-1.54p.jar`、编译后的 `helper/*.class`（源 `adapters/imagej/helper/ImageJHelper.java`）。若在全新克隆复验，需按 `01-env-and-files.txt` / ADR-03 的官方 URL 与 SHA-256/SHA-1 重新获取这两项资产并用本机已有 JDK 21 编译 helper（本卡只下载了 JRE 与 ij jar，没有下载/安装其它依赖）。

## 交付位置

- `adapters/imagej/`：`engine.py`（常驻 helper 生命周期、隔离临时目录、JSON-RPC、PACT 信封、RunResult 兼容封装、指标 stats）、`envelope.py`、`__init__.py`、`README.md`、`helper/ImageJHelper.java`（源）。
- `adapters/image_formats/`：纯标准库 PNG 灰阶 8/16 位 codec/合成图生成/显式拒绝（不承担最终测量，避免第二套测量实现）。
- `editors/image/`：`session.py`（显示状态/亮度/对比度/旋转与原始像素分离、ROI 管理、标定、测量结果表、`locate_result` 反查、阈值/颗粒分析）、`profiles.py`（内部 `imagej-classic` / `fiji` 配置档）、`envelope.py`、`__init__.py`、`README.md`；不导入文件系统/Java/adapters/workers。
- `tests/image/run_tests.py`（薄入口）+ `tests/image/README.md`；`tools/image/run_image_tests.py`（30 断言）、`tools/image/measure_imagej.py`（ADR-03 冷启动/热调用/内存/体积实测）。
- 已删除 `workers/image/` 此前未评审的纯 Python 测量草稿（避免两套矛盾实现）。
- 本证据目录 `docs/workstation/evidence/MOD-D/MOD-D-build-01/`（14 个文件）；`tasks.json`（MOD-D REVIEW/owner/evidence/resume、current=MOD-D）、`HANDOFF.md`（顶部 MOD-D REVIEW 条目）、`STATUS.md`（`check.py --sync`）。

## 验收映射（D01–D03 两配置分别验收、Q02 通过）

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **D01 16 位灰阶显示与原始像素分离（两配置档）** | 打开 16 位灰阶 `[[0,16384],[32768,65535]]`（PNG 经 helper `Opener` 读取为 `ShortProcessor`；原始像素散列 `a344f1e8…` 与适配器算法一致）；classic 输出 8 位显示预览 4 字节、fiji 输出 16 位预览 8 字节；`adjust_brightness(0.25)`、`adjust_contrast(1.5)`、`set_display_window(0,32768)` 后显示预览 `displayHash`/文件散列变化，而原始像素散列、`imageVersion=r1`、`changedRawPixels=false` 不变，历史记录 3 次显示操作；`reset_display()` 后显示预览与初始完全一致（窗口 0..65535/亮度 0/对比度 1/旋转 0）；`set_pixel` 修改原始像素 → 散列变、版本 r1→r2、`original_raw_pixel_hash` 保持、显示状态不变、`reset_display` 不回退原始像素。两配置档各 2 条断言均 PASS。 | `03-d01-display-vs-pixels.json`、`D01_classic_01/02`、`D01_fiji_01/02` |
| **D02 2×2 合成图 ROI 测量、结果表与反查（两配置档）** | 2×2 8 位 `[[0,2],[4,6]]`，标定 2×3 µm。全图：`areaPx=4`、`areaUm2=24.0`、`mean=3.0`、`stdDev=2.581988897471611`（ImageJ 样本标准差 n−1=√(20/3)）、`min=0/max=6`、`IntDen=72`、`RawIntDen=12`；子区顶行：`areaPx=2`、`areaUm2=12.0`、`mean=1.0`、`stdDev=√2`、`min0/max2`、`IntDen=12`、`RawIntDen=2`；结果行包含 `imageFile=imageId=imageVersion r1/profile/roiId/roi/rect/coordinateSystem(origin=top-left,x-right,y-down)/frame=0/channel=0/calibration(pw2,ph3,area6,µm)/unitLabel=µm/ImageJ ResultsTable 原始列`；`result_table` 列齐；`RunResult` Schema 0 错。`locate_result` 从结果行返回原图文件、`imageVersion=r1`、ROI `[0,0,2,2]`/`[0,0,2,1]`、`available=true/stale=false`；椭圆 ROI 全图 areaPx4/mean3；越界 ROI `validation_failed/roi_out_of_bounds`、缺失结果 `not_found` ErrorResponse 合法。两配置档均 PASS。 | `04-d02-roi-measurements.json`、`D02_classic_01/02`、`D02_fiji_01/02` |
| **D03 标定/单位/旋转/显示变化不影响测量 + 两配置档能力（两配置档）** | 3×2 8 位 `[[1,2,3],[4,5,6]]`，标定 2×3 µm；全图初测 `areaPx=6/areaUm2=36/mean=3.5/rawIntDen=21/intDen=126`；`rotate_display(90)` 显示预览 3×2→2×3，窗口/亮度/对比度变化预览哈希，但原始散列不变，复测 area/mean/stdDev/min/max/intDen/rawIntDen 全部与初测一致；改标定 4×5 µm 复测 `areaPx=6/areaUm2=120/mean=3.5/rawIntDen=21`，旧结果行保留旧标定 2×3 与 `areaUm2=36`；子区左列 `areaPx=2/areaUm2=40/mean=2.5`；`reset_calibration` 回 1×1 µm。classic 档 `displayBitDepth=8/supportsFrameChannel=false`，非 0 frame `set_stack_position(1,0)` 拒绝 `unsupported_capability/frame_channel_not_supported`；fiji 档 `displayBitDepth=16/supportsFrameChannel=true`，`set_stack_position(2,1)` 成功，结果行及 `locate_result` 携带 frame=2/channel=1，均值仍 3.5；两档均标 `referenceKind=internal-profile`、状态含“非实机”说明。 | `05-d03-calibration-profiles.json`、`D03_classic_01/02`、`D03_fiji_01/02` |
| **Q02 四像素 0,2,4,6 @ 2×3 µm（两配置档通过）** | 16 位 2×2 PNG 经适配器生成 → helper `Opener` 读为 ShortProcessor；标定 2×3 µm；全图初测 `mean=3.0`、`areaUm2=24.0`、`areaPx=4`、min0/max6、`IntDen=72`、`RawIntDen=12`、`imageVersion=r1`；调亮度/对比度/窗口后显示预览哈希变、原始散列保持 `603e86f6…`，复测 mean/area/rawIntDen 与初测逐值相等；`locate_result` 返回 r1 与 ROI `[0,0,2,2]`；两配置档 Q02 数值完全一致，显示预览字节 classic 4 vs fiji 8；ImageJ ResultsTable 实测 `Area=24, Mean=3, StdDev=2.581988897…, Min=0, Max=6, X=2, Y=3, XM=2.333333333, YM=4, IntDen=72, RawIntDen=12`。 | `06-q02-baseline.json`、`Q02_classic_01`、`Q02_fiji_01`、`Q02_03` |
| **格式/REF-01 S2 对照与 helper 能力** | PNG 8/16 位适配器往返像素/位深/`pixelHash` 一致；非 png `unsupported_format`、坏 PNG `invalid_request`、RGB PNG `unsupported_capability` ErrorResponse 合法。真实 ImageJ helper 读 REF-01 S2 只读夹具（散列未变）：`band-01` 全图 `mean=57.5/area=192/32px`、ROI (2,1,4,2) `mean=200/area=48/8px/IntDen=9600/RawIntDen=1600`；`band-02` 全图 `mean=38.75/area=192`、ROI (1,1,3,2) `mean=120/area=36/6px`；同名干扰 `distractor/band-01.png` 同 ROI `mean=50`（非 200）/`area=48`、全图 `mean=25`、原始散列与原图不同，全部匹配 REF-01 S2 独立基准。额外 helper 能力：8/16 位 TIFF 经 `FileSaver`/`Opener` 往返散列与测量一致；阈值 100–255 得 in=8/out=24/inMean=200/outMean=10；`ParticleAnalyzer` 检出 1 颗粒、area 8 px；椭圆/多边形 ROI 成功。 | `07-adapter-ref01-check.json`、`P01–P04`、`A01–A02` |
| **ADR-03 选型/许可/sidecar/实测/对照** | `ADR-03-image-engine.md` 记录选型理由、许可（ImageJ1 public domain；Temurin GPLv2+CE 保留声明；Fiji 未下载/未打包）、sidecar 架构、headless 可用/禁区（`ping` 实测 `headless=true/javaAwtHeadless=true/appleUiElement=true`；源无 `IJ.run`/宏/`RoiManager`/`WindowManager`/`GenericDialog`/Swing 等禁用 API）、冷启动 3 次 wall `293.584/60.269/56.900 ms`（中位 60.269ms）、30 次热调用 RPC 中位 `0.3127ms`/P95 `0.5095ms`/max `0.5583ms`（含会话 wall P95 `0.7916ms`/max `0.962ms`）、RSS `51,840→58,240→67,264 KB`（`-Xmx256m`）、体积（JRE 解压 150.068MB/262 文件、tar.gz 47,946,379B、jar 2,586,953B、helper classes 33,725B）、与 ImageJ 实际 ResultsTable 输出对照（Q02/band-01/band-02/干扰/显示/标定）。 | `ADR-03-image-engine.md`、`08-adr03-measurements.json` |
| **边界/回归** | 未修改既有 `contracts/`（56 文件 0 差异）、core/shell/hosts/editors 其余/adapters/workers 既有文件、既有各套 tests、tools/arch、旧证据、正式应用源码、分支/索引；MOD-D prestate 1100 个受保护既有文件散列 0 变化；REF-01 S2 参考 6 文件 0 变化；删除的仅为此前未评审草稿 `workers/image/`。`tests/image` 30/0 exit 0；`tests/m1` 6/6、215 断言；`tools/arch/check_deps.py` 0 违规（165 文件/84 py/1 JS-TS、382 imports、102 解析边、无环；layers adapters=19/contracts=51/core=11/editors=26/hosts=10/shell=7/tests=35/workers=6）；`check.py` 三模式 0（OK 34 tasks、104 cases、current MOD-D；BASELINE MATCH 122）；关闭 helper 后无残留 Java 进程；无 `__pycache__`/仓库内状态备份残留；未提交/推送；仅下载批准的 Temurin 21 JRE 与 `ij-1.54p.jar` 到 `构建/imagej/`。 | `B01–B08`、`Z01`、`09-final-check.txt` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手 MOD-D 时平台/时间/git/check.py/任务状态（FIX-DOCVER-01 DONE、MOD-D ACTIVE、current MOD-D、34 tasks）、冻结 contracts 56 核对、1100 个受保护既有文件散列、REF-01 S2 6 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python、Temurin JRE/ij jar/helper 版本/来源/SHA-256/SHA-1/大小/许可、新交付文件 SHA-256/字节、删除草稿说明 |
| `02-image-tests.txt` / `.json` | `tests/image/run_tests.py` 全新 workdir/out-dir 完整输出与脱敏结果（**30 PASS / 0 FAIL**）+ helper stats |
| `03-d01-display-vs-pixels.json` | D01 两配置档 16 位显示调整/复原/原始散列不变/原始像素修改分离明细 |
| `04-d02-roi-measurements.json` | D02 两配置档 2×2 全图/子区 ROI 数值、结果表元数据、反查原图/ROI |
| `05-d03-calibration-profiles.json` | D03 两配置档标定/旋转/显示独立、物理面积缩放、旧行标定保留、配置能力差异 |
| `06-q02-baseline.json` | Q02 两配置档 Q02 实测值与 ImageJ ResultsTable、显示位深差异 |
| `07-adapter-ref01-check.json` | PNG 8/16 适配器往返/拒绝、REF-01 S2 条带/干扰图 ImageJ 输出对照 |
| `08-adr03-measurements.json` | ADR-03 原始实测：冷启动 3 次、30 次热调用、RSS、体积/许可/校验、Q02/band-01 ImageJ 实际输出、残留进程检查 |
| `ADR-03-image-engine.md` | ADR-03「图像引擎：ImageJ1 核心 headless + 自研 UI」 |
| `09-final-check.txt` | 收尾校验：tests/image A/B、M1、ARCH、check.py 三模式、git 状态/索引、冻结契约/受保护/REF 散列、新增文件/证据散列、脱敏/`__pycache__`/残留 Java 进程扫描、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（下载校验、helper 构建、删除草稿、自测修正、最终结果、未验/交接回退） |

## 关键结果与边界

- `tests/image` 30/0 exit 0；D01–D03 两内部配置档分别验收、Q02 通过，数值与手算/REF-01 S2 独立基准及 ImageJ 1.54p 实际 ResultsTable 输出一致。
- 真实 ImageJ1 1.54p headless helper 直接执行 `Opener`/`ImagePlus`/`ImageProcessor`/`Roi`/`Calibration`/`ImageStatistics`/`Analyzer`/`ResultsTable`/`ParticleAnalyzer`/`FileSaver`；无 GUI/Java Swing/ImageJ.app/Fiji 启动；未使用/未扫描到禁用 API；关闭后无残留进程；`user.home`/prefs/tmp 隔离到 helper 临时目录。
- 仅下载批准的 Temurin 21 JRE（macOS aarch64，SHA-256 匹配 Adoptium）与 `ij-1.54p.jar`（Maven SHA-1 匹配）到 `构建/imagej/`；未全局安装/未提交；ImageJ1 public domain、Temurin GPLv2+CE 声明保留、Fiji 未下载/未打包。
- **未验**：Fiji 真实程序（未安装/不打包）；真实 ImageJ/Fiji 桌面程序 UI/插件/宏/外部打开；彩色/多页/压缩 TIFF；多通道/堆栈真实像素切换；阈值掩膜提交派生图层、批处理、宏/插件、复合图版/标尺导出（D04–D08 后续卡）；Windows/Linux sidecar；并发/性能门槛；STORE-01 草稿 hooks；PACT 1.0.0 冻结 `Selector` 无图像 ROI 专用类型（未改 contracts，结果行以纯 JSON 元数据供消费）。

## 交接与回退

- `tasks.json`：MOD-D 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-D-build-01，evidence 14 项，reviewer 空），`current` 保持 MOD-D；不置 DONE；FIX-DOCVER-01/DEMO-01/MOD-F/IO-01 等保持 DONE。HANDOFF 顶部已加 MOD-D 交付条目，STATUS 已 `--sync`。
- 复核建议：全新临时目录运行 `python3 tests/image/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 30/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 03–09 与 ADR-03/08 实测，确认 `构建/imagej/` 资产校验与无 GUI/残留 Java 进程（`pgrep -f ImageJHelper` 为空）；通过后置 DONE。
- 回退：将 `tasks.json` MOD-D 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`（“导入合成灰阶图，分离显示与像素”），删除 HANDOFF 顶部 MOD-D 条目，删除新增 `adapters/imagej/`、`adapters/image_formats/`、`editors/image/`、`tests/image/`、`tools/image/`、证据目录 `docs/workstation/evidence/MOD-D/` 与 `构建/imagej/`（隔离下载资产/编译产物），如需恢复已删除草稿无旧证据依赖；运行 `check.py --sync`。既有契约/模块/旧证据/正式应用源码未改，回退不影响 M1。
