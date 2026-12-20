# tests/events/ — MOD-H FlowJo 风格事件数据工作区测试入口

`tests/events/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/events/run_events_tests.py`。纯 Python 3.9 标准库 + 新增 `editors/events` + `adapters/flow_formats`；无 GUI/FlowJo/Tk/Qt，无网络、无下载/安装/第三方依赖（无 numpy/pandas/scipy）；不读写用户真实工作区/样本/配置，合成 FCS 与工作区清单仅在 `--workdir`/`--out-dir` 全新临时目录生成。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY MOD-H pass=22 fail=0 contractVersion=1.0.0
```

## 覆盖（22 条断言）

- **B01–B07 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；MOD-H prestate 受保护旧文件及参考夹具 7 文件 0 变化；`editors/events` 仅标准库白名单+cop/hashlib/json/math 与同目录模块（无其他层/文件 IO/GUI/网络/数据库 token）；`adapters/flow_formats` 仅标准库+同目录（无 IO/GUI/第三方）；薄入口仅标准库且 README 齐备；代表性错误信封通过 PACT `ErrorResponse` Schema。
- **F01–F03 格式适配器**：只读 FCS 2.0/3.0 子集：FLOAT32 小端/大端、INTEGER 32 大端、INTEGER 16 小端解析，保留 keywords/参数标签与范围、`sourceSha256`/`byteLength`、`readOnly=true`、`compensation.supported=false`、`analysisSegment.supported=false`，输入字节不变；不支持/损坏 FCS 显式错误（FCS3.1、`$MODE=C`、`$DATATYPE=D`、`$SPILLOVER`、`$NEXTDATA`、ANALYSIS 段、截断头、数据长度不符、重复通道名）且 ErrorResponse Schema 合法；工作区清单 `flowjo.workspace.v1` 校验/解析/错误（坏 JSON、错 schema、重复 sampleId/locator、坏 SHA-256、坏引用、样本指纹不匹配、坏 FCS blob、非法 blobs）ErrorResponse Schema 合法。
- **H01_01–02 样本导入**：同显示名 `sample.fcs` 但不同目录/内容/散列的两个样本按 `sampleId+locator+sha256` 区分（不靠 basename），缺失样本与缺失/悬挂引用单列（`sample_not_found`/`referenced_sample_missing`/`missing_reference`），原件字节与 SHA-256 前后不变；`EventSession.import_workspace` 导入后事件 ID 稳定 `event-000001…000008`、逐事件值/散点可复验、重复导入显式拒绝、缺失报告/工作区/样本数据在快照重开后完全一致。
- **H02_01–03 图窗与门**：固定散点 `(0,0),(1,1),(2,1),(3,2),(4,0)` 的 x/y 通道值与事件 ID 可复验；矩形门 `[1,3]×[1,2]` 闭边界命中 `(1,1),(2,1),(3,2)` 三个事件 ID；多边形门 `[[1,0],[4,0],[1,3]]` 闭边界包含边上 `(1,1)`、顶点 `(4,0)` 与内部 `(2,1)`，排除外部 `(0,0),(3,2)`；边界点 `point_in_gate` 逐点核对；非法边界/NaN/短顶点/退化/自交/未知通道/同通道/越界/空矩形/空多边形/未知样本共 11 类门错误显式 PACT ErrorResponse Schema 合法，失败不改变状态且不烧门 ID（随后首个合法门为 `gate-0001`）。
- **Q03_01 / H03_01–04 父子层级与 Q03**：Q03 固定事件表 x=0..4（y 见合成点）：父矩形 x≥1（y[-1,3]）→ 4 个成员 `event-000002..000005`；子矩形 x≥3 且父为父门 → 2 个成员 `event-000004..000005`；逐事件 ID 验证子集关系、`parentCount=4`、`totalCount=5`、`percentOfParent=0.5`（50%）、`percentOfTotal=0.4`（40%），另有其它根门 2 个成员；修改父门 `x_min=2` 后统计显式 `statistics_stale` 错误，`refresh_statistics()` 后父 3（`event-000003..5`）、子 2（`event-000004..5`）、占父 2/3、占全集 0.4、子集保持、其它分支成员/统计完全不变；撤销恢复父 4/子 2/0.5，重做后 stale 需刷新且结果可复现；父门改为 x∈[4,5] 后父 1/子 1（占父 1.0、占全集 0.2）且子集保持；环路/缺父/越界/空门/非法属性/未知门 6 类错误 ErrorResponse Schema 合法且状态逐字段不变；快照重开（去 sessionId 一致）保留层级/成员/统计/缺失报告/散点，重开后新门 `gate-0004` 命中 2 事件、可撤销重做。
- **C01–C02 能力差异/外部未验**：10 项能力 `supported=3`（H01/H02/H03）、`limited_degradation=1`（FCS 只读子集）、`unsupported=5`（H04/H05/H06/H07/H08）、`unverified_external=1`（真实 FlowJo 桌面/原生 WSP）；边界规则 `inclusive`；深拷贝隔离；外部报告 `verified=false`，策略不启动/不下载/不安装 FlowJo、不读写用户工作区/样本/配置，原生 `.wsp`/完整 FCS 未验。

## 未验

真实 FlowJo 桌面软件、原生 `.wsp`、完整 FCS 格式（非列表模式/其它数据类型/ANALYSIS/补偿/多数据集）、H04–H08、GUI/输入法/录屏、Windows/Linux、并发/性能门槛；本卡未下载/安装/启动任何 GUI/FlowJo，未读取/修改用户真实工作区/样本/配置。
