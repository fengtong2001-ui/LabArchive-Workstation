# adapters/flow_formats/ — MOD-H 只读 FCS/工作区清单适配器（纯标准库）

纯 Python 3.9 标准库（`copy`/`hashlib`/`json`/`math`/`re`/`struct`）与同目录模块；不导入 editors/core/shell/hosts/workers/其他适配器，不访问文件系统、不写盘、不启动 GUI/FlowJo/网络；仅接收调用方传入的只读字节/JSON 文本并返回 PACT-01 1.0.0 中性数据或 `ErrorResponse`。**不是真实 FlowJo WSP 解析器，也不是完整 FCS 实现**；合成夹具在测试 workdir 内构造，原件字节/散列全程只读检验。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 兼容 `ok`/`error_response`/canonical JSON/SHA-256。 |
| `fcs.py` | `parse_fcs(bytes) -> ok/ErrorResponse`：只读 FCS 2.0/3.0 子集：58 字节 HEADER（TEXT/DATA/ANALYSIS 偏移）、TEXT 分隔符与 `//` 转义、保留全部 keywords（重复键/坏 UTF-8/缺分隔符显式报错）、必需 `$TOT/$PAR/$DATATYPE/$MODE/$BYTEORD/$PnN`；仅 `$MODE=L` 列表模式；`$DATATYPE=F`（IEEE-754 FLOAT32）或 `I`（无符号 16/32 位整数，逐参数 `$PnB`）；`$BYTEORD` 升序小端/降序大端（`1,2,3,4`/`4,3,2,1` 等）；可选 `$PnS/$PnR/$BEGINDATA/$ENDDATA` 校验；数据长度严格等于 `$TOT × Σbytes`、拒绝 NaN/Inf；显式拒绝 ANALYSIS 段、`$SPILLOVER/$COMP` 补偿关键字、非零 `$NEXTDATA` 多数据集、非 2.0/3.0 版本、非 L 模式、非 F/I 类型、其它位宽/字节序（`unsupported_format`/`unsupported_capability`/`validation_failed`）。返回版本、参数/通道、事件二维数值、全部 keywords、原始字节 SHA-256/长度与 `readOnly=true`、`compensation.supported=false`、`analysisSegment.supported=false`。 |
| `workspace.py` | 内部合成清单 schema `flowjo.workspace.v1`（非原生 WSP）：`parse_workspace_manifest` 校验 `workspaceId/name/samples[{sampleId,name,locator,sha256?}]/references[{refId,sampleId?/locator?,purpose?}]`，样本按 `sampleId` 唯一与 `locator` 唯一区分（允许同名不同目录）、可选 SHA-256 64 位十六进制；`resolve_workspace_samples(manifest, blobs{locator: bytes})` 只读内存绑定：逐样本按 locator 存在性 + 可选 SHA-256 身份核对（不靠 basename），缺失样本单列 `missing`（`sample_not_found`），清单引用缺失/引用目标样本缺失单列（`missing_reference`/`referenced_sample_missing`），指纹不匹配 `fingerprint_mismatch/sample_fingerprint_mismatch`，每个已解析样本调 `parse_fcs` 并携带 `sampleId/name/locator/sha256/bytesLength/fcs`；返回 `originalHashes`、`unreferencedBlobs` 与 `missing` 列表，不改原件字节。 |

## 未实现/未验

真实 FlowJo 工作区 WSP/原生 `.wsp`、FlowJo 桌面软件、插件/扩展、完整 FCS 2.0/3.0/3.1 语法（非列表模式 `$MODE=C`、`$DATATYPE=D/A`、补偿矩阵 `$SPILLOVER` 应用、ANALYSIS 段、多数据集 `$NEXTDATA`、8 位/混合位宽/有符号整数、展开/大文件流式）均未实现/未验；本卡未下载/安装/启动 FlowJo 或任何 GUI，未读取/修改用户真实工作区/样本/配置。
