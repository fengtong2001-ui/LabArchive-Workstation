# editors/image/ — ImageJ1 核心 headless 图像编辑器（MOD-D）

本目录是 MOD-D 的图像模块会话/视图/ROI/标定/结果表编排层；**所有原始像素读取、原始像素散列、显示预览渲染、ROI 面积/均值/标准差/极值/IntDen/RawIntDen/质心测量、阈值/颗粒分析都通过注入的 `image_engine` 端口委托给 `adapters.imagej.ImageJEngine`（常驻 ImageJ1 1.54p headless helper 进程）**，本目录不导入 `adapters`/`workers`/`core`/`shell`/`hosts`，不直接访问文件系统、不启动 Java/GUI。仅使用标准库 `copy`、`math` 与同目录 `envelope.py`/`profiles.py`。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 `ok`/`error_response`、canonical JSON/SHA-256。 |
| `profiles.py` | 两个**内部配置档**：`imagej-classic`（8 位显示输出、不支持非 0 帧/通道）与 `fiji`（16 位显示输出、支持非负 frame/channel 元数据），均标注 `referenceKind="internal-profile"`，说明 ImageJ 1.53 已安装但未启动、Fiji 未安装、非实机验收；两者共用同一 ImageJ1 1.54p helper 的像素/测量语义。 |
| `session.py` | `ImageSession`：打开图像（`open_image_file`/`open_image_bytes` 经引擎）、显示状态调整（window/brightness/contrast/rotation，只影响显示渲染，不改原始像素散列/版本，可 `reset_display` 复原，记录 `displaySteps`/`history`）、原始像素修改 `set_pixel`（独立改散列与 `imageVersion`）、标定 `set_calibration`（经 ImageJ `Calibration`，`areaUm2` 按 `pixelWidth*pixelHeight`）、ROI 管理（矩形/椭圆/多边形，坐标 `origin=top-left,x-right,y-down`、0 基整数格）、`measure`（经 ImageJ `ImageStatistics`+`Analyzer`/`ResultsTable` 返回 `Area/Mean/StdDev/Min/Max/IntDen/RawIntDen/X/Y/XM/YM`，结果行记录 ROI/坐标/帧/通道/标定/图像版本）、`result_table()`、`locate_result(row_id)`（从结果行找回原图版本与 ROI、当前是否 stale）、`threshold`/`particle_analysis`（经 helper）、`close_image`。 |

## 显示与测量分离

- `display` 状态（`windowLow/windowHigh/brightness/contrast/rotation` + profile 的 `displayBitDepth` 8/16）仅传给 `render_display`，helper 使用 `ImageProcessor` 读取原始像素生成显示预览二进制到临时文件并返回散列；原始 `rawPixelHash` 不变、`imageVersion` 不变、`changedRawPixels=false`；`reset_display()` 恢复满量程/0/1/0 并渲染出与初始相同的 `displayHash`。
- 测量始终读取原始像素 + ImageJ `Calibration` + ROI，与显示窗口/亮度/对比度/视图旋转无关；`rotate_display` 只改变预览方向，不改变 ROI 坐标或测量值。
- 原始像素修改 `set_pixel` 走 helper `ImageProcessor.set`，改变 `rawPixelHash` 与 `imageVersion`（r1→r2…），但不改显示状态，证明二者分离。

## 两个内部配置档（分别验收）

- `imagej-classic`：`displayBitDepth=8`、`supportsFrameChannel=false`（非 0 frame/channel 显式 `unsupported_capability`）。
- `fiji`：`displayBitDepth=16`、`supportsFrameChannel=true`（记录非负 frame/channel 元数据并随结果行保存；真实堆栈像素加载未实现）。
- 两者都使用真实 ImageJ1 1.54p helper 完成读图/标定/测量/显示渲染；D01–D03/Q02 对两个配置档分别跑同一组操作与断言。Fiji/真实 ImageJ 桌面程序未安装/未启动，仅内部配置档，不声称实机验收。

## 边界与未验

- `ImageSession` 不直接读写文件；临时输入/预览文件由 `adapters.imagej.ImageJEngine` 在其临时目录管理并在 `close()` 清理；不触碰用户原件/个人配置。
- 未实现 GUI/窗口/菜单/输入法/剪贴板/录制；未实现通道/堆栈真实像素切换、阈值掩膜提交到派生图层、批处理、宏/插件、复合图版/标尺导出（PLAN 18 D04–D08 后续卡）；未实现 STORE-01 文档草稿 hooks（结果表/来源元数据已为后续接入准备）。
- PACT 1.0.0 冻结 `Selector.oneOf` 尚无图像 ROI 专用 selector，未修改 contracts；结果行以 `imageId/imageVersion/roiId/roi/coordinateSystem/frame/channel/calibration` 纯 JSON 元数据供结果表/文档消费，后续契约扩展另卡。
- 未与真实 ImageJ/Fiji 桌面程序做界面/插件级对照（仅以 helper 的 ImageJ 1.54p Java API 实际输出与手算/REF-01 S2 基准对照）。
