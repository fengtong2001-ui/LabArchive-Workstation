# MAC-APP-02 — V2.6 统一界面、四合一 ImageJ1 与统计联动

日期：2026-12-19　　工作目录：`/Users/fengtong/Documents/实验档案项目开发`

## 结论

MAC-APP-02 已完成。无头重打包产物为 [`实验档案工作站.app`](../../../../构建/mac-app/实验档案工作站.app)，版本 `2.6.0`；最终包包含统一主题 CSS、Token JSON、四合一测量 UI 与 ImageJ1 运行时。应用包没有启动，未打开浏览器；所有图像和文件写入场景只使用 runner 创建的临时示例项目。

## MAC-APP-02-HOTFIX 终验

热修复改前快照见 [`07-hotfix-pre-state.json`](07-hotfix-pre-state.json)，合成 WB 的打包桥复现见 [`09-preview-before-reproduction.json`](09-preview-before-reproduction.json)：原 `image.open` 把 `ImageJSession.render_display()` 写出的裸 8/16-bit 像素缓冲直接标为 `data:image/png`，签名校验失败；改后统一经 PNG 编码器生成合法 8-bit 灰阶显示预览。16-bit 输入按 big-endian 高字节转换到显示 PNG，旋转后的像素排列和输出宽高沿用 ImageJ1 已变换的 buffer，测量会话的原始像素/ROI/标定不被显示转换改写。`image.open` 和 `image.set_display` 共用同一预览路径。

同一热修复还加入禁用 `<img>` 原生拖动、pointerdown 阻止默认拖图、零尺寸检查、四边钳位、缩放/滚动坐标逆映射、旋转后坐标逆变换、仅图片项目自动进入第 1 步，以及经 Swift 多选 `NSOpenPanel` 导入多张图片到项目 `images/` 的隔离核心。重名自动编号；导入取消不写入；来源软链和项目 `images/` 目标软链均拒绝。热修复未改 362 个保护文件。

最终 [`01-run-tests.json`](01-run-tests.json) 为 **PASS，1210 项 Python 断言**，23 次含 `previewDataURL` 的真实 RPC 预览均经生产 `_decode_png` 和 `/usr/bin/sips` 解码与宽高核对。16-bit 2×3 显示字节序列经高字节转 PNG 为 `[0,255,64,128,192,32]`；旋转 90° 后宽高为 3×2、排列为 `[192,64,0,32,128,255]`，旋转前后原始散列与 ROI 测量值相同。合成 1919×149 RGBA 条带显示为 1919×149 PNG，右下角 1×1 ROI 返回 mean 255、area 1，并直达第 2 步。Node 回放用缩放/滚动后的逆向拖框、四边越界、零尺寸、90° ROI 映射和 image-only 自动展示验证真实 JS 事件路径；导入重名、取消和软链边界通过隔离 RPC 合成样本验收。

按工单对主人上传图片做过一次打包桥只读复测，结论及“原件 SHA-256 未变化/临时副本已清理”见 [`05-uploaded-image-probe.txt`](05-uploaded-image-probe.txt)。原路径、散列、尺寸、像素与预览没有保存到仓库、日志或证据；面板实机选择、可见窗口与人工操作仍未验（工单禁止开窗）。

README 的 13 条本地交付链接均已解析到主仓文件；逐项结果见 [`06-link-validation.txt`](06-link-validation.txt)。

## 改前复现与范围

`00-pre-state.json` 记录了原分支/未提交状态、允许范围内源文件散列、原应用包清单及包备份路径；`00-protected-baseline.json` 保存 362 个保护文件的散列清单。改前对照 362/362 匹配，保留的既有 `mac/ArchiveApp.swift` 与 `mac/SpecialistFormats.swift` 修改没有覆盖。

1 → 2 断点由 Node 前端回放和真实 RPC 分别复现，见 [`01-before-ui.json`](01-before-ui.json) 与 [`02-before-rpc.json`](02-before-rpc.json)。ImageJ1 对样例 WB ROI `(2,1,4,2)` 返回 `areaPx=8`、`mean=200.0`、`IntDen=1600.0` 并追加到 `gray_records.xlsx`；第 2 步仍只打开 `实验组/实验组.xlsx`，显示 4 行旧输入数据，且统计只读实验组/对照组，因此看不到刚测量的行。改前 P 值为 `0.02131164112875673`，与新测量无关。

本轮只改了 `runtime/`、`hosts/mac/`、`tests/mac_app/`、`docs/workstation/evidence/MAC-APP-02/` 和指定 `.app`。未改 `adapters/imagej/`、ImageJ helper、362 个保护文件、任务看板/HANDOFF 或其他工作区；测试没有访问外部实验目录或 MAC-APP-01 证据写入点。

## 实施内容

- `hosts/mac/web/app.html` 移除了 V2.5 多场景内联样式，加载只读规范对应的 `unified-theme.css` 与 `design-tokens.json`。统一浅色默认、深色持久化切换、四页顶栏/面板/按钮；仅图像画布使用 `--canvas-bg`。论文单栏态使用 `.work-grid.is-solo`，第 2 步双栏没有被单栏规则折叠。
- `runtime/image_channels.py` 在纯 Python PNG/RGBA/8-bit 与 macOS `/usr/bin/sips` TIFF/JPEG 转换之间提供 8-bit 单通道输入，附带源图 SHA-256、通道与精度信息；所有临时图在会话关闭/重开时清理。R/G/B 8-bit 样本均值与输入值精确一致，源 SHA-256 不变。
- `runtime/mac_bridge.py` 通过公开 `ImageSession`/`ImageJEngine` 调用真实 ImageJ1 测量、阈值、颗粒分析与标定。IF/IHC 阳性率在 ROI 裁剪临时图上调用 ImageJ1 阈值，遮蔽矩形边界外的椭圆/多边形补区；阳性计数不得大于 ImageJ1 的 ROI `areaPx`，分母使用同一 ROI 像素数。WB 行保留 A–E 既有列，并增加模式/组别/样本/时间点/通道/面积/背景/比值/阳性率/细胞数/纳入状态/主指标/源散列等字段。测量、编辑和删除都进入项目内草稿；重开后按项目侧车恢复，不覆盖原件。相同原图切换 R→G 后 ROI 面积与 `0.5 μm/px` 标定继续一致。
- 划痕多边形用 ImageJ1 `PolygonRoi` 测量；阈值方式调用 ImageJ1 `threshold` 并以同组 0h 面积计算愈合率。Transwell 调用 ImageJ1 `ParticleAnalyzer`，补点/删点更新视野计数。IF/IHC 根据所选通道、ROI 和 ImageJ1 阈值计算 ROI 内阳性面积占比，并通过 ImageJ1 标定换算物理面积。
- 第 2 步有图像记录与实验组/对照组两种数据源。筛选维度包括模式、主指标、时间点与通道；单位、时间点或通道不兼容时停止合并，样本不足时清空当前检验结果并明确提示。两组使用 `PrismSession`/`StatsEngine` t 检验（含 Welch）；三组及以上直接调用 `editors/prism/anova.py` 的 `one_way_anova` 与 Holm 多重比较。SVG 图包含各组原始散点、均值与 SD。动态论文字段随来源重算，冻结字段保持原值。
- Swift 宿主 RPC 白名单新增统计来源、阈值、颗粒、标定、手动点和测量行删除等最小方法。构建脚本打包 V2.6 CSS/Tokens，并将应用版本标记为 2.6.0 / MAC-APP-02。

## 实测结果

[`01-run-tests.json`](01-run-tests.json) 和 [`01-run-tests.txt`](01-run-tests.txt) 是最终一轮完整结果：**PASS，1210 项 Python require 断言**。无头 Node 回放确认测量行在第 2 步实际展示、两数据源可切换、论文字段随源变化、主题写入并从 `localStorage` 恢复。构建后从包内直接运行桥接 RPC，未运行 `.app`。

| 场景 | 真实结果 |
|---|---|
| RGB PNG 单通道 | R/G/B 均值分别为 `25.0 / 65.0 / 115.0`；源图 SHA-256 `0d8400a8…` 逐次一致 |
| Color TIFF / JPEG | TIFF G 均值 `65.0`；JPEG G 均值 `64.75`；两源文件字节未改变 |
| WB 背景/内参 | `mean=200.0`、`IntDen=1600.0`、背景均值 `10` 后净值 `1520.0`、内参值 `800` 得比值 `1.9` |
| 划痕 | 多边形 0h/24h 面积 `1827 / 693 px²`，愈合率 `62.0689655%`；阈值识别空白区 `768 px²`。不足样本时结果为空并返回 `insufficient_samples` |
| Transwell | ImageJ1 自动 `6` 个；补 `1`、删 `1` 后净计数 `6` |
| IF/IHC ROI 阈值 | R 通道矩形 `4×4 px` 在阈值 `0..0` 时阳性 `75%`；全零椭圆 ImageJ ROI `32 px` 和非矩形多边形 ROI `16 px` 均为 `100%`，含边界补区的像素未混入；同图切换 G 通道后均值 `50`，`0.5 μm/px` 标定下椭圆面积 `8 μm²`；全量阈值 `0..255` 为 `100%` |
| 图像源 2 组 / 3 组 | t 检验 P=`0.0194193243`；ANOVA `F=233.3333333`、`P=0.0005105018`，与独立固定样本计算 F 一致；Holm 两两比较 `3` 对 |
| SVG/论文/重开 | 统计 SVG `2126` 字节；动态论文 P 与 ANOVA 相同；冻结值 `0.02131164113` 保持；测量行改/删、项目重开恢复成功，删除后不足样本不保留旧 P |
| 三步安全写盘 | 草稿/确认阶段原件散列不变；外部冲突拦截、自动备份、无部分写入、另存/重载与旧功能回归通过 |

JPEG 解码具有有损误差；16-bit 输入转 8-bit 时会量化。RGB PNG 的 R/G/B 选通道精确；灰阶采用 Rec.709 luma 并取整。TIFF/JPEG 通过本机 `sips` 解码，原件始终只读。上述结论来自合成图，不代表对真实显微镜图像的生物学有效性或人工判读验收。

## 最终命令与边界

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python3 tests/mac_app/run_tests.py` | 0 | 1210 断言；打包后 ImageJ1 RPC、预览 PNG 解码、Node UI、Swift JSON Lines、三步安全保存均通过 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | 严格签名通过（runner 构建前后核验亦通过） |
| `python3 tools/arch/check_deps.py` | 0 | `violations: 0 {}` |
| `python3 docs/workstation/check.py` | 0 | `OK 47 tasks, 104 cases, current WIN-01` |
| `node --check hosts/mac/web/app.js` | 0 | 语法通过 |
| 保护文件散列核对 | — | 362 个文件 changed=0、missing=0 |

测试关闭时，本轮 Python bridge 退出码为 0，ImageJ Java helper 子进程列表为空；未运行可见 `.app`、浏览器、ImageJ/Fiji 桌面程序或外部软件。Node UI 是 DOM/RPC mock 回放，实际可见窗口/输入法/人工像素判读未验。全局关闭时另有非本任务的进程被系统进程表列出；本轮没有停止或读取其文件，因此这里只报告本轮启动的子进程清理结果。

首轮修复记录也保留在本目录：[`02-attempt-01-failure.json`](02-attempt-01-failure.json) 是测试导入了架构白名单外的 `plistlib`；[`03-attempt-02-failure.json`](03-attempt-02-failure.json) 是 IF/IHC 直接 RPC 未先指定 ROI；[`08-attempt-01-hotfix-failure.json`](08-attempt-01-hotfix-failure.json) 是预览校验器重复定义导致 16-bit 校验元数据键缺失。均已修复，最终 1210 断言全量重跑通过。

## 回退

当前 MAC-APP-02 基线应用包备份在 `/tmp/MAC-APP-02-preexisting.app`；MAC-APP-02-HOTFIX 改前应用包备份在 `/tmp/MAC-APP-02-HOTFIX-preexisting.app`，来源/散列见 `07-hotfix-pre-state.json`。需要撤回热修复时优先恢复热修复前包：

```sh
rm -rf '构建/mac-app/实验档案工作站.app'
ditto /tmp/MAC-APP-02-HOTFIX-preexisting.app '构建/mac-app/实验档案工作站.app'
```

热修复只涉及 `runtime/mac_bridge.py`、`hosts/mac/HostApp.swift`、`hosts/mac/build-app.sh`、`hosts/mac/web/app.js`、`tests/mac_app/run_tests.py`、`tests/mac_app/node_ui_harness.js` 和单个 `.app`；保护文件/他人未提交目录未回退。改前散列见 `07-hotfix-pre-state.json`；热修复改前 runtime/web 资源也在应用包备份中。`HostApp.swift`、构建脚本及测试脚本是原有 untracked 文件，改前内容未另外逐文件复制，若需精确回到每个源文件版本需用仓库外原始副本按上述散列恢复；不要重置整个工作区。
