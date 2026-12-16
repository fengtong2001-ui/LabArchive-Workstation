# MOD-K-build-01 证据入口（Illustrator 科研组版）

工单：MOD-K「Illustrator 科研组版」（M4，role 矢量，depends DEMO-02；scope「editors/vector、渲染适配器」；accept「K01–K03 通过，更新图不改变版面」；resume「先做两个有独立链接的图框」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 MOD-K-build-01）。

路线：新增纯 Python 3.9 标准库无头 `editors/vector/`（`VectorSession`：稳定画板/图层/形状/图框/链接 ID、框选与变换、多画板/多图层/z-order/锁定/对齐分布/跨画板移动、两个独立链接图框与 provenance/刷新/冻结、布局隔离不触发重算、撤销重做/快照；不导入其他层/不读写文件/GUI）+ 独立只读 `adapters/vector_render/`（确定性 SVG 文本/字节渲染、锁定/不可见规则、面板字母与 bars/points 内容、显式 unsupported 矩阵；纯标准库无文件系统/GUI）+ `tests/vector/run_tests.py` 薄入口与 README + `tools/vector/run_vector_tests.py`（22 断言）+ ADR-11 与证据 14 文件。设计与限制/未验见 [ADR-11-vector-layout-workspace.md](ADR-11-vector-layout-workspace.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/work-vector" --out-dir "$TMP/out-vector"
# 预期 exit 0；SUMMARY MOD-K pass=22 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"
# 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-events" --out-dir "$TMP/o-events"
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-stats" --out-dir "$TMP/o-stats"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖：`editors/vector` 与 `adapters/vector_render` 纯标准库、无文件/GUI/网络/外部字体/位图栅格化；测试合成 K03 场景夹具只在全新 `--workdir` 内生成；`image`/`demo02` 回归复用仓库既有隔离 `构建/imagej/` headless 资产并关闭 helper，不下载/安装/启动 Illustrator 或任何 GUI。本卡不读取/写入用户真实 Illustrator 工程/字体/配置。

## 交付位置

- `editors/vector/`：`envelope.py`、`profiles.py`（`illustrator-style` 内部参考配置、10 项能力差异、外部未验）、`session.py`（`VectorSession`）、`__init__.py`、`README.md`。
- `adapters/vector_render/`：`envelope.py`、`svg.py`（`render_svg`/`render_document`/`capabilities`、确定性 SVG 序列化与显式 unsupported 矩阵）、`__init__.py`、`README.md`。
- `tests/vector/run_tests.py`（仅标准库薄入口）+ `tests/vector/README.md`；`tools/vector/run_vector_tests.py`（22 断言：B01–B08、R01、R01b、R02、K01_01–03、K02_01–03、K03_01–03、C01–C02）。
- 证据目录本文件所在 `docs/workstation/evidence/MOD-K/MOD-K-build-01/`（14 文件，见下表）；交接 `tasks.json`（MOD-K REVIEW/owner/evidence 14 项/reviewer 空/current=MOD-K）、`HANDOFF.md` 顶部 MOD-K 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **K01 选择与变换** | 框选固定边界规则 `closed_intersect`：marquee `[30,50]×[30,50]` 精确命中 `shape-0001,shape-0002,shape-0003`（含接触角点/边的对象），偏移 `30.0001` 仅命中 `shape-0003`，隐藏对象排除、锁定可见对象可命中；`add/remove` 模式、选择不增版本；7 类非法模式/坏矩形/负宽/布尔/NaN/未知画板/不存在对象 PACT ErrorResponse Schema 合法且快照不变。移动 (15,-5) 后 (25,15,100,50)；锁定长宽比只给宽 200→(25,15,200,100)、只给高 50→(25,15,100,50)；比例冲突/负宽/零高/布尔/坏锁定/坏锚点/无尺寸/NaN/负宽/比例冲突/空几何/Inf 等 12 类错误 Schema 合法且快照不变；自由 80×80、精确几何 `(5.5,6.5,120,60)`、高度 30 锁比→(5.5,6.5,60,30)、center 锚点椭圆→(180,60,80,160) 比例 0.5 均复核；移动→比例缩放→精确几何三步 undo/redo（含 add_shape 撤销）、空栈错误、快照重开（去 sessionId 一致）并继续撤销恢复 base 几何。 | `03-k01-selection-transform.json`、K01_01–03、R01、ADR-11 §2.1 |
| **K02 画板与图层** | 2 画板（`artboard-0001` 800×600、`artboard-0002` 600×400 @900,50）各多图层；layerOrder/objectOrder 重排后绘制顺序与 SVG 导出顺序一致（`shape-0002,shape-0001,shape-0005`）；跨画板移动 `shape-0003` 到 `artboard-0001/layer-0001` index0 后顺序 `shape-0002,shape-0003,shape-0005,shape-0001`、原画板仅余 `shape-0004`；移动画板页面位置仅 page x/y 1000,25，对象局部坐标/SVG 不变；artboardOrder 重排与 `render_document` 顺序一致；5 步 undo/redo 恢复层级/位置/对象归属；10 类非法 artboard/layer/index/mismatch/conflict/style 错误 Schema 合法且快照不变。锁定对象与锁定图层内对象在框选移动/缩放/对齐/删除中逐字段不变并列 `skippedLockedIds`，直接锁定操作返回 `invalid_command/object_locked|layer_locked` 且快照不变；仅锁定选择移动/删除 0 项；解锁对象/图层后移动恢复。6 种对齐（left/right/top/bottom/centerX/centerY）精确位置、水平/垂直均匀分布（中心等距、锁定项不变）、不足数量错误；所有布局/图层/选择/变换操作 `recalc_port` 调用 0 次、`frameDataUpdateCount=0`、`layoutRecalcNotifications=0`。 | `04-k02-artboards-layers-locking.json`、K02_01–03、R01、ADR-11 §2.1 |
| **K03 数据组版 + 渲染** | workdir 合成场景在 `artboard-0001` 建标题形状与两个独立图框：`frame-0001/link-0001`（面板 A，source `chart-A` v1，bars `[1,3]`）与 `frame-0002/link-0002`（面板 B，source `chart-B` v1，points 5 点），外框几何/样式/面板字母固定。更新 A 为 source v2、binding v2、3 根柱数据：仅 A 的 content/binding/contentDigest 变化，A 的 x/y/width/height/style/panelLabel/link/name 不变；B 对象逐字段完全不变、B 的 SVG 组整段字符串不变；A 的外框与面板字母 SVG 两行不变、A 组内容与元数据变化；导出对象顺序 `shape-0001,frame-0001,frame-0002`、layerOrder、panelLabels `[A,B]`、画板布局不变；probe 仅收到 A 一次更新。独立刷新 B 到 v3/binding v2 不影响 A；`frame_provenance`/`get_frame_binding` 提供来源/版本/摘要/面板/几何/样式；9 类来源不匹配/非法版本/缺失数据/不支持内容/坏 bars/负值/非图框/未知图框错误 Schema 合法且快照不变、无通知；冻结后刷新 `frame_frozen` 保留旧值、解锁后刷新至 v4/binding v3；锁定图框刷新 `object_locked` 保留旧值。同一数据被两个文档引用时各自深拷贝；doc1 移动画板 (120,80)+改图层顺序不改变图框对象/图框 SVG 组/其他文档快照与 SVG，probe 0；更新 doc1 图框仅 doc1 probe 1 次、doc2 probe 0 且 doc2 快照不变；快照重开（去 sessionId 一致）保留位置/层级/绑定/SVG SHA，重开后布局 0 通知、刷新 1 通知。渲染器确定性 SVG：重复渲染同文本/字节/SHA-256（3014 bytes，SHA 见 `02`/`03` 证据），锁定可见对象包含标 `data-locked="true"`，隐藏对象/图层跳过并单列，面板字母 `A` 与 XML 转义 `B<&`，bars/points 内容计数 2/5，PDF/PNG/AI 及外部字体/栅格化/蒙版/未知选项/坏 schema/未知对象/形状/内容 kind 共 14 类显式 `unsupported_capability`/`unsupported_format`/`validation_failed`/`not_found` ErrorResponse Schema 合法。 | `05-k03-data-layout-frames.json`、K03_01–03、R01/R01b/R02、ADR-11 §2.1–2.2 |
| **边界/能力差异/外部未验** | 契约 1.0.0；冻结 contracts 56 文件 0 差异；prestate 1338 受保护旧文件 0 变化、参考夹具 7 文件 0 变化；`editors/vector` 仅标准库白名单+同目录（无其他层/IO/GUI token）；`adapters/vector_render` 仅标准库+同目录（无文件/IO/GUI/字体/栅格化 token）；薄入口仅标准库且三个 README 齐备；Q04 无；合成 K03 夹具写 workdir 且 SHA-256 稳定（1506 bytes，`82eb5ce2…`），未加载 numpy/PIL/cairo/tkinter/PyQt/PySide。10 项能力：`supported=3` K01/K02/K03、`limited_degradation=1` SVG 子集、`unsupported=5` K04–K08、`unverified_external=1` 真实 Illustrator/原生 `.ai`；`illustrator-style` 配置、深拷贝隔离；外部未验报告 `verified=false` 不启动/下载/安装 Illustrator、不读写用户工程/字体/配置；ARCH 0 违规；check.py 三模式 0；无残留进程/GUI；无提交/推送。 | `02-vector-tests.json/.txt`、`06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、B01–B08、C01–C02、ADR-11 §2.2–2.3 |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（MOD-K TODO、current=MOD-K、DONE 26/34）、冻结 contracts 56 核对 0 差异、1338 个受保护既有文件散列、参考夹具 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `editors/vector`、`adapters/vector_render`、`tests/vector`、`tools/vector` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/Illustrator 启动说明 |
| `02-vector-tests.json` / `02-vector-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**22 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-k01-selection-transform.json` | 框选命中/边界规则、移动/约束/自由缩放/精确几何与非法错误、多步 undo/redo/快照重开 |
| `04-k02-artboards-layers-locking.json` | 多画板/图层/z-order/跨画板移动/导出顺序、锁定保护与错误、对齐分布精确位置、重算通知 0 |
| `05-k03-data-layout-frames.json` | 两独立链接图框 A/B 更新 A 仅变 A 内容、B 不变、面板/外框/布局不变、provenance/冻结/错误、共享来源两文档独立版式与快照重开、渲染细节 |
| `06-capabilities.json` | `illustrator-style` 配置、10 项能力差异计数、有限降级、外部未验、渲染适配器能力矩阵 |
| `07-external-unverified.json` | 真实 Adobe Illustrator 桌面/原生 `.ai/.ait/.pdf` 外部未验报告 |
| `08-boundary-static.json` | B01–B08 边界静态结果 + prestate/保护文件/参考夹具/契约/ARCH 计数/回归摘要 |
| `09-final-check.txt` | 最终校验：tests/vector A/B 22/0、M1 6/6 215、既有回归 document/grid/slides/image/wps/references/plots/events/statistics/demo01/demo02、ARCH 0 违规、check.py 三模式 0、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-11-vector-layout-workspace.md` | ADR-11「科研矢量组版工作区与只读确定性 SVG 渲染适配器」 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/vector` **22/0 exit 0**（A/B 新临时目录去 `ranAt` 一致，03–07 场景 JSON 一致）；K01 框选/变换/undo-redo 通过；K02 多画板/图层/锁定保护/对齐分布/零重算通过；K03 两独立链接图框更新 A 仅内容变化、B 整段 SVG 不变、面板字母/外框/布局不变、共享来源两文档独立版式、错误保留旧值通过；R SVG 确定性与 unsupported 矩阵通过；C 能力/外部未验通过。
- **未验**：真实 Adobe Illustrator 桌面软件、原生 `.ai/.ait/.pdf` 往返/可编辑原生图层、K04 路径/锚点/贝塞尔/布尔、K05 排字/字体替换/上下标、K06 PDF/位图/完整科学 SVG 导出、K07 色彩管理/蒙版/裁切、K08 原生 `.ai` 往返、外部字体/字体替换、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动 Illustrator 或任何 GUI，未读取/写入用户真实工程/字体/配置；无 numpy/pillow/cairo/第三方依赖。
- 交接：`tasks.json` MOD-K = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-K-build-01，evidence 14 项，reviewer 空），不置 DONE；current 保持 MOD-K，既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-11、README/WORKLOG，确认无残留进程/外部依赖/GUI/Illustrator 且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `editors/vector/`、`adapters/vector_render/`、`tests/vector/`、`tools/vector/`、`docs/workstation/evidence/MOD-K/`；恢复 `tasks.json` MOD-K 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先做两个有独立链接的图框」），删除 HANDOFF 顶部 MOD-K 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
