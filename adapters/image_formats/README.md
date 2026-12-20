# adapters/image_formats/ — 图像格式适配器（纯标准库最小 PNG 灰阶子集）

仅使用 Python 3.9 标准库（`struct`、`zlib`、`hashlib`、`json`）与同目录模块，不导入 `editors/`、`workers/`、`core/`、`shell/`、`hosts/` 或任何第三方/ImageJ/Fiji SDK；不写磁盘，只接收/返回 bytes；原件写入关闭（`originalWriteEnabled=false`）。

## 接口

```python
from adapters.image_formats import open_bytes, serialize_snapshot, capabilities, raw_pixel_hash
dec = open_bytes(png_bytes, "png", display_name="band-01.png")
# {ok, format:"png", snapshot:{schema:"image.document.v1", width, height, bitDepth, pixels, pixelHash, displayName}, sha256, ...}
enc = serialize_snapshot(snapshot, "png")
# {ok, format:"png", bytes, byteLength, sha256, ...}
```

| 能力 | 支持 | 显式拒绝（不静默转换/丢数据） |
|---|---|---|
| 读取 | 非隔行 PNG 灰阶（color type 0），位深 8/16，过滤器 0–4（含 CRC 校验、尺寸/解压长度校验） | 非 PNG/签名或 CRC 错误/截断/解压长度不符 → `invalid_request`/`validation_failed`；RGB/RGBA/调色板/灰阶+alpha、1/2/4 位深、隔行 Adam7 → `unsupported_capability`（details 指明 feature/值）；非 png 扩展名 → `unsupported_format` |
| 写出 | 确定性灰阶 PNG：8/16 位、过滤器 0、zlib level 9、无时间戳块；round-trip 保留宽高/位深/像素 | 非法尺寸/像素越界/行数不符/`pixelHash` 不匹配 → `validation_failed`；非 png 格式 → `unsupported_format` |

`raw_pixel_hash(width,height,bitDepth,pixels)` 为原始像素确定性散列（前缀 `labarchive.image.raw.v1` + 尺寸/位深 + 大端像素字节），与 ImageJ helper 的 `rawPixelHash` 算法一致，显示调整不改变它。

本适配器只负责 PNG 灰阶格式 bytes↔snapshot 与合成图生成/格式错误拒绝；**最终图像读取、标定、ROI 测量、显示渲染与阈值/颗粒分析由 `adapters/imagej` 的 ImageJ1 1.54p headless helper 执行**，不存在第二套 Python 测量实现。

## 边界与未验

- 这是内部往返/导入最小子集，不是完整 PNG/图像引擎：不支持 RGB/彩色/透明/调色板/隔行/1-2-4 位/16 位多通道/ICC/元数据块；未验证外部 ImageJ/Fiji 打开本子集写出 PNG（`capabilities.externalImageJOpen=unverified`），未启动真实 ImageJ/Fiji。
- 未支持 TIFF/JPEG/BMP/OME 等格式（显式 `unsupported_format` 由 `open_bytes` 返回）；无压缩/大图分块，像素上限 16,000,000。
