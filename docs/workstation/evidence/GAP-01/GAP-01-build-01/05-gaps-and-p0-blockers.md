# GAP-01 全量差距与 P0 阻断清单（05-gaps-and-p0-blockers）

> 本报告不是对整体还原百分比的宣称，只是当前已验收/未验差距登记；权重 P0=5、P1=3、P2=1；仅 passed_within_documented_scope 计分，partial（含有限降级）/not_implemented/unverified/blocked 均计 0；Windows 当前没有实机验证，全部 Windows 项按 unverified 计 0。

- 总平台条目：208（104 条 catalog × 2 平台）；已计通过：33；未通过/未验差距：175。
- P0 阻断条目：47（macOS arm64 8、Windows x64 39）；P1 未达标：76（macOS 37 / Windows 39）；P2 未达标：52（macOS 26 / Windows 26）。
- P1/P2 独立扩展子卡：128 张（见 06-p1p2-extension-cards.json/.md）。

## P0 阻断清单（阻断发布范围；按平台）

### macOS arm64（8 项未达标）

| Catalog ID | 配置 | 模块 | 状态 | 差距/限制 |
|---|---|---|---|---|
| B02 | WPS | B | partial | 选区/框选扩展、复制粘贴矩形、公式填充经 MOD-A 公开接口通过；但快速求和 sheet.quick_sum 声明为 limited_degradation（仅数值选区扫描与可选 =SUM，无格式/启发式），单元格格式 sheet.cell_formatting 显式 unsupported，故 B02 不计通过。 |
| B03 | WPS | B | partial | IME 组合抑制/提交/取消、样式定义应用、分页预览与字体 fallback 检查已测；但段落缩进 word.paragraph_indent 为全角空格 shim，word.pagination_preview/word.font_substitution 均为 limited_degradation（MOD-F 无原生缩进与 fontFamily），故 B03 不计通过。 |
| C02 | Prism | C | partial | 等方差与 Welch 的 t、df、P 对照 REF-01/PLAN 独立基准通过；但 Welch 置信区间无独立参考基准，仅做有限性与区间包含差值结构核对并登记未验（Q01_06），不满足“t、df、P 和区间逐项独立基准”，故 C02 不计通过。 |
| D01-Fiji | Fiji | D | partial | 内部 fiji 配置档（16 位显示输出）共享同一 ImageJ1 helper 并通过 D01_fiji 断言；但 referenceKind=internal-profile，真实 Fiji 未安装/未启动，不能作为 Fiji 产品实机通过，故不计通过。 |
| D02-Fiji | Fiji | D | partial | 内部 fiji 配置档通过 2×2 全图/子区 ROI 手算断言（共享 ImageJ1 helper）；真实 Fiji 未安装/未验，产品级不计通过。 |
| D03-Fiji | Fiji | D | partial | 内部 fiji 配置档通过标定/旋转/物理面积断言，并仅以元数据方式支持 frame/channel（不实现真实堆栈像素切换）；真实 Fiji 未安装/未验，产品级不计通过。 |
| J02-EndNote | EndNote | J | partial | 两配置独立运行 J02_01–08：正文引文展示段落、书目、重排编号、双向定位与样式切换断言通过；但正文引文锚点依赖 CitationPort 有限降级（MOD-F 无原生引文域/锚点/段落内文本范围替换，仅通过 insert_paragraph/delete_block 插入可撤销引文展示段落并托管映射，references.citation_port_document_gap=limited_degradation），故 J02 不计通过。 |
| J02-Zotero | Zotero | J | partial | 两配置独立运行 J02_01–08：正文引文展示段落、书目、重排编号、双向定位与样式切换断言通过；但正文引文锚点依赖 CitationPort 有限降级（MOD-F 无原生引文域/锚点/段落内文本范围替换，仅通过 insert_paragraph/delete_block 插入可撤销引文展示段落并托管映射，references.citation_port_document_gap=limited_degradation），故 J02 不计通过。 |

### Windows x64（39 项全部未验）

| Catalog ID | 配置 | 模块 | 状态 | 原因 |
|---|---|---|---|---|
| A01 | Excel | A | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| A02 | Excel | A | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| A03 | Excel | A | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| B01 | WPS | B | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| B02 | WPS | B | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| B03 | WPS | B | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| C01 | Prism | C | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| C02 | Prism | C | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| C03 | Prism | C | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D01-ImageJ | ImageJ | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D01-Fiji | Fiji | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D02-ImageJ | ImageJ | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D02-Fiji | Fiji | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D03-ImageJ | ImageJ | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| D03-Fiji | Fiji | D | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| E01 | Origin | E | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| E02 | Origin | E | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| E03 | Origin | E | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| F01 | Word | F | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| F02 | Word | F | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| F03 | Word | F | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| G01 | PowerPoint | G | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| G02 | PowerPoint | G | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| G03 | PowerPoint | G | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| H01 | FlowJo | H | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| H02 | FlowJo | H | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| H03 | FlowJo | H | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| I01 | SPSS | I | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| I02 | SPSS | I | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| I03 | SPSS | I | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J01-EndNote | EndNote | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J01-Zotero | Zotero | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J02-EndNote | EndNote | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J02-Zotero | Zotero | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J03-EndNote | EndNote | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| J03-Zotero | Zotero | J | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| K01 | Illustrator | K | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| K02 | Illustrator | K | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |
| K03 | Illustrator | K | unverified | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |

## 全量差距按平台/状态分布

| 平台 | 差距总数 | partial | not_implemented | unverified | P0 阻断 | P1 未达标 | P2 未达标 |
|---|---:|---:|---:|---:|---:|---:|---:|
| macos-arm64 | 71 | 20 | 50 | 1 | 8 | 37 | 26 |
| windows-x64 | 104 | 0 | 0 | 104 | 39 | 39 | 26 |

## 说明
- P0 阻断以 catalog 的 P0（39 条 × 2 平台 = 78 项）中未达到 `passed_within_documented_scope` 者为准；即使内部模块任务卡已 DONE，有限降级/未验子条件（如 B02/B03 有限降级、C02 Welch CI 无独立基准、Fiji 仅内部配置档、J02 CitationPort 有限降级）以及全部 Windows 未验仍列为阻断差距。
- P1/P2 逐项差距与独立子卡见 03 矩阵与 06 子卡；本文件不修改 tasks.json。
