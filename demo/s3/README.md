# demo/s3/ — DEMO-03 专业分析与组版联动（S3 + S4，无头集成层）

本目录是 DEMO-03 的组合根/集成层：只通过既有公开端口编排 MOD-H 事件、MOD-I 统计（`workers.statistics` 注入）、MOD-K 矢量组版（`adapters.vector_render` 只读渲染）、MOD-J 文献与 MOD-F 文档（复用 `demo/s2/citations.py` 公开组合）；不复制业务逻辑、不新建存储层、不修改任何既有模块/测试/夹具；所有合成夹具仅写入 `--workdir` 全新临时目录。

| 文件 | 职责 |
|---|---|
| `artifacts.py` | 在显式全新 workdir 写合成 FCS3.0 FLOAT32 事件表（8 事件×4 通道 `x,y,score,group`）与内部 `flowjo.workspace.v1` 清单（`synthetic/s3-events.fcs`、`synthetic/s3-workspace.json`），字节/散列确定。 |
| `workflow.py` | `S3Workflow`：合成事件经 `adapters.flow_formats.resolve_workspace_samples` → `EventSession` 导入、父子矩形门（`gate-0001` 父 x≥1 / `gate-0002` 子 x≥3 且父为父门）得到事件子集（初始 `event-000004..000008`，5/8 事件，占父 5/7）→ `StatisticsSession` 变量字典（`var-0001..0004` 对应 x/y/score/group；score 用户缺失 99；group 值标签 1=对照/2=处理；字段/单位注册表 `field-0001..0004` 保留单位 `a.u.`/`code` 与标准化元数据）→ 频数/描述输出 `out-0001`（score 描述）、`out-0002`（group 频数）、`out-0003`（score 频数）→ `LinkedLayoutBoard` 两个独立链接图框（A=`s3-score-summary`、B=`s3-group-frequency`）。上游父门更新 `update_upstream_parent(...)` 后：`EventSession` 统计标记 stale（`gate_members` 返回 `invalid_command/statistics_stale`），集成状态 `stale=true/current=false`，`current_summary()`/`render_layout()`/`sync_layout_from_statistics()` 均显式返回 `invalid_command/statistics_stale`，`stale_view()` 仅以 `stale/current=false` 标记旧输出，不把旧值当当前结果；`refresh()` 显式重算事件、统计筛选与输出（`out-0004..0006`）并更新两个图框（sourceVersion/bindingVersion 2）且保持字段/单位元数据与版式几何/面板字母/图层顺序不变。`standardized_fields()`/`locate_field()` 追溯字段/单位/值标签/缺失规则；`make_layout_document()` 创建同图第二文档（位置独立）；`to_snapshot()`/`from_snapshot()` 重开事件/统计/组版并可继续刷新。 |
| `layout.py` | `LinkedLayoutBoard`：组织 `VectorSession` + `adapters.vector_render`（两个独立链接图框面板 A/B 位于 `artboard-0001` 两层、标题形状、`artboard-0002` + 图例形状）；`update_frame_a/update_frame_b` 只改目标图框内容/绑定；`make_second_document` 同源同版本但不同页坐标的独立文档；`render_artboard/render_document/layout_info`。 |
| `citations.py` | `run_s4_citations(profile, root)`：复用 `demo/s2/citations.py` 的公开 `S4CitationWorkflow`（MOD-J `ReferenceSession`/`CitationPort` + MOD-F `DocumentSession`）跑 `endnote`/`zotero` 两配置，输出紧凑证据摘要（RIS/BibTeX 导入与重复、合并/撤销/重做与旧引文重定向、numeric↔author-year 切换只改引文/书目不改正文/批注/页眉/元数据、正文↔条目↔附件↔书目双向定位、快照重开与重开后样式切换）。 |
| `capabilities.py` | DEMO-03 内部能力矩阵（supported=5、limited_degradation=1、unsupported=1、unverified_external=1）与外部未验报告聚合（FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ 桌面软件均未安装/未启动/未读取用户数据）。 |
| `__init__.py` | 公开导出。 |

## 既有模块缺口/有限降级（已报告未改）

- 仓库无既有完整 M4 专业分析集成链路；`demo/s3` 仅用公共端口编排。FCS 仅合成 FCS3.0 FLOAT32 列表模式子集 + 内部 `flowjo.workspace.v1`；统计仅基础频数/描述统计（用户缺失离散/范围）；`S3Workflow` 的“事件子集 → 统计筛选”映射按其合成矩形 x 下界门实现（父/子门均为 x_min 矩形门、y 覆盖样本范围），其它门形状/通道映射未实现；SVG 渲染仅 rect/ellipse/bars/points 子集（无 PDF/PNG/字体/色彩管理/蒙版）；`demo/s3` 不新建存储层，快照为 JSON 字典。

## 未验（外部能力）

真实 FlowJo/IBM SPSS Statistics/Adobe Illustrator/EndNote/Zotero/Office-WPS/ImageJ 桌面程序、原生 `.wsp/.sav/.zsav/.spv/.ai/.ait/.pdf/.enl/.rdf/.sqlite/.docx/.pptx/.xlsx` 交换、GUI/输入法/录屏、Windows/Linux、并发/性能门槛均未验；未下载/安装/启动任何外部桌面程序，未读取/修改用户真实工作区/样本/文献库/工程/字体/配置；回归中 `image`/`demo02` 复用仓库隔离 `构建/imagej/` headless 资产并关闭 helper（缺失时如实失败）。
