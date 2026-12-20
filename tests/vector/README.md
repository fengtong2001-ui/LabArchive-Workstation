# tests/vector/ — MOD-K Illustrator 风格科研组版测试入口

`tests/vector/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/vector/run_vector_tests.py`。纯 Python 3.9 标准库 + 新增 `editors/vector` + `adapters/vector_render`；无 GUI/Illustrator/Tk/Qt、无网络、无下载/安装/第三方依赖（无 numpy/pillow/cairo）；不读写用户真实工程/字体/配置，合成 K03 场景夹具仅在 `--workdir`/`--out-dir` 全新临时目录生成。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY MOD-K pass=22 fail=0 contractVersion=1.0.0
```

## 覆盖（22 条断言）

- **B01–B08 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；MOD-K prestate 受保护旧文件（1338）与参考夹具 7 文件 0 变化；`editors/vector` 仅标准库白名单（copy/hashlib/json/math）+同目录（无 adapters/workers/core/shell/hosts/其他编辑器、无文件 IO/GUI/网络/数据库 token）；`adapters/vector_render` 仅标准库+同目录且无文件 IO/GUI/字体/栅格化 token；薄入口仅标准库且三个 README 齐备；代表性错误信封通过 PACT `ErrorResponse` Schema；workdir 合成 K03 场景夹具 SHA-256 稳定且未加载 numpy/PIL/cairo/tkinter/PyQt/PySide。
- **R01/R01b/R02 SVG 渲染适配器**：确定性只读 SVG（重复渲染同文本/字节/SHA-256）；画板背景与 viewBox；图层顺序 + 对象 z-order 与导出顺序一致；锁定可见对象包含并标 `data-locked="true"`，隐藏对象/隐藏图层跳过并单列；矩形/椭圆几何样式、面板字母 A/B 与 XML 转义 `B<&`、bars 柱与 points 圆点内容、图框绑定属性（link/source/version/bindingVersion/contentDigest/frozen）；`render_document` 按 artboardOrder 输出两个画板；PDF/PNG/AI 格式、外部字体/栅格化/蒙版/未知选项、坏 schema/缺字段、未知画板、未知对象/形状/内容 kind 全部显式 PACT ErrorResponse（`unsupported_capability`/`unsupported_format`/`validation_failed`/`not_found`）且 Schema 合法；`capabilities()` 登记 SVG 子集与不支持/未验矩阵。
- **K01_01–03 选择与变换**：闭区间相交框选（接触角点/边算命中；严格远离不命中）精确命中集合 `shape-0001..3`，隐藏对象排除、锁定可见对象可命中；add/remove 模式、选择不增版本；非法模式/坏矩形/负宽/布尔/NaN/未知画板/不存在对象错误 Schema 合法且快照不变。移动/锁定长宽比缩放（只给宽或高推导另一边；明确尺寸冲突 `aspect_ratio_mismatch`）/自由缩放/精确 `set_object_geometry` x/y/width/height/长宽比、center 锚点；12 类非法数字/负尺寸/零尺寸/布尔/坏锁定/坏锚点/无尺寸/比例冲突错误 Schema 合法且快照不变。三步变换（移动→比例缩放→精确尺寸）逐步 undo/redo、空栈错误、快照重开（去 sessionId 一致）并继续撤销。
- **K02_01–03 画板/图层/锁定/对齐分布**：多画板（2 个）+多图层；`layerOrder`/`objectOrder` 重排与 SVG 导出顺序一致；跨画板图层移动保留局部坐标；移动画板页面位置不改对象局部坐标/SVG；artboardOrder 重排；错误层级/索引/样式无部分修改；undo/redo 恢复。锁定对象与锁定图层内对象在框选移动/缩放/对齐/删除中保持逐字段不变并列 `skippedLockedIds`，直接操作锁定对象返回 `invalid_command/object_locked|layer_locked`；仅锁定选择移动/删除 0 项；解锁后恢复可操作；undo/redo 恢复锁定状态。6 种对齐（left/right/top/bottom/centerX/centerY）精确位置、水平/垂直均匀分布（中心等距、锁定项不变）、不足数量错误；移动画板/图层顺序/重排/变换/对齐/分布全部不调用 `recalc_port`（探测调用 0、`frameDataUpdateCount=0`、`layoutRecalcNotifications=0`）。
- **K03_01–03 两个独立链接图框**：同一画板 `frame-0001/link-0001`（A，bars）与 `frame-0002/link-0002`（B，points）由 workdir 合成场景创建；更新 A（source v2，柱数据变更）仅 A 的 content/binding/sourceVersion/bindingVersion/contentDigest 变化，A 的外框 x/y/width/height/style/panelLabel/link 不变；B 对象逐字段完全不变、B 的 SVG 组整段字符串不变；A 的外框/面板字母 SVG 行不变而内容/元数据组变化；图层/对象导出顺序、面板字母 A/B、画板布局不变；probe 仅收到 A 更新一次。独立刷新 B（source v3/binding v2）不影响 A；`get_frame_binding/frame_provenance` 提供 linkId/sourceId/sourceVersion/bindingVersion/contentDigest/frozen/panelLabel/geometry/style；9 类错误（来源不匹配、版本非法/0、缺失数据、不支持内容 kind、坏 bars、负值 bars、非图框、未知图框）Schema 合法且快照不变、不触发通知；冻结后刷新 `invalid_command/frame_frozen` 保留旧值、解锁后刷新成功；锁定图框刷新 `object_locked` 保留旧值；同一份数据被两个会话引用时各自深拷贝、版式独立（移动画板/改图层顺序不触发 probe、不改变图框内容/另一文档快照与 SVG），快照重开后位置/绑定/导出 SHA 一致，重开后布局操作 0 通知、刷新 1 通知。
- **C01–C02 能力差异/外部未验**：10 项能力 `supported=3`（K01/K02/K03）、`limited_degradation=1`（SVG 子集）、`unsupported=5`（K04 路径/锚点/贝塞尔/布尔、K05 排字/字体/上下标、K06 PDF/位图/完整 SVG、K07 色彩管理/蒙版/裁切、K08 原生 `.ai` 往返）、`unverified_external=1`（真实 Illustrator 桌面/原生 `.ai`）；`illustrator-style` 内部参考配置、深拷贝隔离；外部报告 `verified=false` 不启动/下载/安装 Illustrator、不读写用户工程/字体/配置；`capabilities()` 明确 `unsupported_capability`/`unverified_external` 矩阵与 `noExternalResources/noBitmapRasterization/noExternalFonts/originalWriteEnabled=false`。

## 未验

真实 Adobe Illustrator 桌面软件、原生 `.ai/.ait/.pdf` 往返、可编辑原生图层、PDF/PNG/TIFF 导出、完整科学 SVG 特性、外部字体/字体替换/上下标、色彩管理/透明度/蒙版/裁切、路径/锚点/贝塞尔/布尔、GUI/输入法/录屏、Windows/Linux、并发/性能门槛；本卡未下载/安装/启动任何 GUI/Illustrator，未读取/修改用户真实工程/字体/配置。
