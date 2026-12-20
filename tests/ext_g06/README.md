# tests/ext_g06（EXT-G06 PowerPoint 图片裁切与表格结构编辑扩展测试入口）

薄入口 `tests/ext_g06/run_tests.py` 只调用 `tools/ext_g06/run_ext_g06_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区测试通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/PowerPoint/WPS/Office/外部桌面软件/外部图像解码器；测试只用自造小 PNG（`zlib`/`struct`/`hashlib`）与合成数据，只写 `--workdir`/`--out-dir` 指定的全新临时目录，不触碰原始夹具、正式应用或真实用户图片/演示文稿/配置。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g06/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# 预期：exit 0；SUMMARY EXT-G06 pass=25 fail=0 contractVersion=1.0.0
```

`--workdir` 与 `--out-dir` 必须不存在或为空目录。输出：
- `02-ext-g06-tests.json`：25 个断言结果、摘要与范围；
- `03-g06-image-png-insert.json`、`04-g06-image-crop-restore.json`、`05-g06-table-structure-rows-cols.json`、`06-g06-table-cells-structure-preserved.json`、`07-g06-clone-snapshot-undo-errors.json`、`08-g06-unicode-boundary-static.json`、`09-g06-capabilities-external.json`、`10-boundary-guard.json`：场景明细（供证据归档与独立复核 A/B 比对）。

## 覆盖（25 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B04 | 边界/静态 | PACT 1.0.0；冻结 contracts 56 文件 0 差异；EXT-G06 prestate 1674 个受保护旧文件 0 变化、2 个允许 slides 文件实际变更、`authorizedRegressionGuardOriginalHashes` 1 项（`tools/ext_g05/run_ext_g05_tests.py` 最小透明同步+`EXT-G06 guard sync` 标记）、其余 27 个既有 tools 守卫 runner 0 改动（19 个 G04 守卫 `ext_g04_scope` 标记保留）、7 参考夹具/contracts/catalog SHA `0ece6bac…` 104 行 0 变化、gap 卡 `GAP-EXT-powerpoint-G06-macos-arm64`、47 任务/DONE42/TODO4/current EXT-G06、新路径改前不存在；`editors/slides` 7 个 py 纯标准库/相对导入/无禁用 token/无文件系统 `open`；薄入口与 README |
| I01–I03 | 图片形状/PNG 校验 | 原始 bytes 与严格 base64 插入、显式/自动 `shN`、Unicode 名称/altText、几何、原图 base64/sha256/pixel 尺寸/默认全图 crop、`get_image_info`/`list_images`、无新顶层快照键；纯标准库校验坏签名/截断/坏 CRC/缺 IDAT/缺 IEND/尾随字节/重复 IHDR/非法 IHDR、尺寸超限、字节超限、非法 base64/类型/空数据稳定错误原子；非法几何/名称/altText/shape_id/重复 shapeId/未知 slide 稳定错误原子 |
| C01–C03 | 裁切与恢复 | 像素源矩形 cropped/effectiveSourceRect/effectivePixel* /effectiveAreaRatio、显示框与 `pngBase64/pngSha256` 不变；相同裁切 `noChange`、连续覆盖；负值/反序/零面积/越界/bool/float/缺键/未知 shape/非图片形状错误原子；`reset_image_crop` 后形状逐字段等于裁切前、原图字节与 sha 不变、重复 reset `noChange`、多轮 crop/reset、undo/redo 精确回退重做 |
| T01–T06 | 表格结构/单元格 | 2D 单元格（文本/样式/对齐，默认/自定义权重）、Unicode/空文本、`get_table_info` effective 宽高总和精确等于 shape 宽高、structureDigest、list_tables；单元格文本/样式/对齐合并与清空、`noChange`、空更新/非法行列/文本超长/样式/对齐/非表格错误原子；行列插入（头/中/尾、可选 data）与删除混合后矩阵逐格内容/样式/对齐对位、权重同步、digest 变化；非法 index/bool/越界及删除最后一行/列 `invalid_table_dimensions`；rows=50/cols=20 边界接受、51/21 拒绝、满表再插入拒绝、1x1 保留 |
| S01–S03 | 重复/快照/严格校验 | `duplicate_slide` 深复制独立 image/table 新 shapeId，改副本 crop/cell 不影响原形状且反向亦然；富文档（G04 主题/多版式/本地覆盖/4:3、G05 备注、图片裁切、表格、textbox/chart）快照无新增顶层键、重开逐字段一致（bytes/sha/crop/cells/weights/digest/design）、继续编辑/重开仍一致、G05 观众/演讲者视图显示表格单元格与图片元数据且零备注泄露、show_active 阻断 G06 编辑；67 类畸形 image/table 快照全部 `ValueError` 且输入不变，旧无 G06 快照仍可读 |
| R01–R02 | 撤销重做/共存 | 图片插入/crop/crop/reset、表格创建/单元格/行列插删逐步 undo/redo 内容/结构/digest 精确恢复；image/table 参与 selection、z-order reorder、move_shape、group/ungroup 与 textbox/placeholder 共存且快照重开一致 |
| U01–U02 | Unicode/边界/错误语料 | 中文/emoji 图片名/altText/表格名/单元格文本/样式 fontFamily、1000 字符单元边界、100/500 元数据边界、多图多表多页、两次独立同参构造 `to_snapshot` 确定性；U02 汇总 123 条记录错误（3 code/25 reason）全部 PACT 1.0.0 ErrorResponse Schema 合法、allCleanJson、状态/版本/撤销/redo/内容/选择/show 原子 |
| K01–K02 | 能力/外部未验/导出降级 | `g06_capability_report()` profile `powerpoint-image-crop-table-g06-headless`、11 项（supported=6/limited_degradation=2/unsupported=1/unverified_external=2）、`unsupportedCodes`、copy 隔离；`g06_unverified_external_report()` `verified=false` 8 features 全 false、未下载/安装/启动声明；含 G06 形状 `export_snapshot` 显式 ValueError（不静默丢数据），不含 G06 形状旧 deck 仍可 `export_snapshot` + `serialize_snapshot`/`open_bytes` 往返且 notes/旧形状兼容 |

## 未验

真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 图片裁剪 UI/渲染/像素重采样、原生表格编辑/合并单元格/公式/富文本/自动行列高、原生 PPTX `srcRect`/`a:tbl` 部件写盘与重开对拍、GUI/目视/打印验收、Windows/Linux、并发与大文件性能门槛；能力报告 6/2/1/2、外部 `verified=false`、`export_snapshot` 对 image/table 显式拒绝已登记。
