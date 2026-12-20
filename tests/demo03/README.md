# tests/demo03/ — DEMO-03 专业分析与组版联动测试入口

`tests/demo03/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/demo03/run_demo03_tests.py`。纯 Python 3.9 标准库 + 集成层 `demo/s3/` 与既有公开模块；无 GUI/Office/外部桌面应用启动、无网络、无下载/安装/第三方依赖；合成 FCS 事件表、工作区清单、S4 附件/引文夹具只写入 `--workdir` 全新临时目录。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY DEMO-03 pass=16 fail=0 contractVersion=1.0.0
```

## 覆盖（16 条断言）

- **B01–B07 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；DEMO-03 prestate 受保护旧文件（1364）与参考夹具 7 文件 0 变化；`demo/s3` 仅标准库 + 既有层（adapters/editors/workers/demo）导入，无 GUI/网络/第三方/外部进程 token；薄入口仅标准库且 README 齐备；10 类代表性错误（非法门界/越界、stale 摘要/渲染/同步、缺失字段/变量、非法属性、crosstab 不支持、PDF 渲染不支持）PACT `ErrorResponse` Schema 合法；合成 FCS/工作区清单在 workdir 生成、只读解析 8 事件×4 通道且原件散列不变、无 numpy/PIL/cairo/tkinter/PyQt/PySide 加载。
- **S3_01 合成事件→门控子集→统计→字段/单位→组版**：8 事件 x=0..7、score=1,2,3,4,5,99,6,7（99 用户缺失）、group=1,1,1,2,2,1,2,2；父门 `gate-0001` x≥1 命中 event-000002..8（7/8），子门 `gate-0002` x≥3 且父为父门命中 event-000004..8（5/8，占父 5/7）；`StatisticsSession` `var-0001..0004` 元数据（score numeric scale/decimals1/信号强度/用户缺失 99；group nominal/decimals0/处理组/值标签 1=对照、2=处理）；字段/单位注册表 `field-0001..0004`（单位 a.u./a.u./a.u./code，digest `sha256:c51686d0…`）与 `locate_field`；初始输出 out-0001 描述统计有效 4/缺失 1（用户 1）/均值 5.5/和 22/中位 5.5/最小 4/最大 7/样本方差 5/3/标准差 √(5/3)、out-0002 group 频数 对照 1/处理 4、out-0003 score 频数 4/5/6/7 各 1 + 用户缺失 99 计 1；输出参数 inputRowIds `row-0004..0008` 与 event IDs `event-000004..000008` 映射一致；`locate_output` 反查变量/参数/摘要；组版图框 A（s3-score-summary，bars 4/1/5.5，面板 A，x40,y70,320×240）与 B（s3-group-frequency，bars 1/4，面板 B，x420,y70,320×240）渲染确定性。
- **S3_02 上游父门变更→stale→显式 refresh**：`update_upstream_parent(5,10,-10,10)` 后 EventSession `gate_members(child)` 返回 `invalid_command/statistics_stale`，集成 `stale=true/current=false`，`current_summary()`/`render_layout()`/`sync_layout_from_statistics()` 全部显式返回 `invalid_command/statistics_stale`（Schema 合法），`stale_view()` 标 `current=false/valuesAreCurrent=false` 且旧输出状态 `stale`，probe 调用 0、旧帧内容未静默更新。`refresh()` 后新输出 out-0004/0005/0006，旧 out-0001..0003 状态 `superseded`；子集 event-000006..8（3 事件，父 3/子 3，占父 1.0、占全集 3/8），stats filter-0002，inputRows row-0006..8；out-0004 有效 2/缺失 1（用户 1）/均值 6.5/和 13/中位 6.5/方差 0.5/标准差 √0.5/最小 6/最大 7/缺失规则仍 `[99]`；out-0005 对照 1/处理 2；out-0006 有效 6/7 各 1 + 用户缺失 99 计 1；变量元数据、字段 digest、stats 原始值摘要全不变；图框 A 内容 [2,1,6.5]、B 内容 [1,2]，sourceVersion/bindingVersion 2，外框/面板字母 SVG 两行不变，几何/样式/层级/画板不变，probe 仅两次 frame 更新，no-op refresh 0 通知。
- **S3_03 版式操作零重算 + 第二文档独立 + 快照重开继续**：移动 `artboard-0002`、重排 `layer-0002` 到 0 后统计/事件快照与 current summary 逐字段不变、probe 0、`frameDataUpdateCount=0`；第二文档（同样 source/version，面板 A/B y=370）在主管版操作/刷新/错误后快照完全不变、probe 0；S3Workflow 快照重开（exact snapshot equality）后摘要/版式/SVG SHA 一致，重开后可继续 `update_upstream_parent(5)`+`refresh()` 生成 out-0004..0006、帧 sourceVersion/bindingVersion 2 且原工作流快照/输出/探针不变。
- **S3_04 错误路径**：非法门界（x_min>x_max `invalid_gate_bounds`、越界 `gate_out_of_bounds`）ErrorResponse Schema 合法且快照/探针/stale 不变；stale 守卫错误 Schema 合法且 0 探针；refresh 后缺失变量/非法属性/crosstab 不支持/PDF 渲染不支持/缺字段/缺失数据/source 不匹配/未知图框全部 Schema 合法、错误原因匹配且快照逐字段不变、current 摘要/版式与探针 2 次不变。
- **S4_01–02 引文段（endnote + zotero）**：两配置各跑 RIS/BibTeX 导入（2+2、1 重复）、重复组 ref-0001/ref-0003、4 条带页码引文（p.20/pp.10-12/p.5/p.3）、合并 ref-0003→ref-0001（填补 ISBN/PMID、迁移 att-0002、别名 `ref-0003→ref-0001`、旧引文重定向/重新编号）、undo 精确恢复/redo 重新应用；numeric↔author-year 切换（endnote 默认 numeric、zotero 默认 author-year）只改引文显示段落与书目，正文/批注/页眉/文献库快照/块数 8 不变、切回复原；正文↔条目↔附件↔书目双向定位（cit-0001 重定向到 ref-0001，附件含 metadata att-0001 与 sandbox-ref att-0002 且 att-0002 标 mergedFromEntryId ref-0003）；三快照重开（库/文档/引文端口）一致、重开后仍可切换样式且原库/文档快照不变；合成附件文件散列不变（endnote/zotero 两配置独立且散列不同）。
- **S4_03 同图更新保留版面/隔离/错误/重开**：`LinkedLayoutBoard` 两个独立链接图框 A/B + 标题 + 第二画板图例；更新 A（`figure-A` sourceVersion2/bindingVersion2，bars [2,1,6.5]）只改 A 内容/绑定/摘要，A 几何/样式/面板字母/链接不变，B 对象逐字段不变且 B SVG 组整段不变，A/B 外框+面板字母 SVG 行不变，导出顺序/面板字母/画板层级不变；重复渲染 SVG/SHA 一致；第二文档同源同版本但帧 y=370，主文档更新/布局操作/错误后快照不变、probe 0；布局操作（移动 `artboard-0002`、重排图层）不改帧几何/内容/帧更新计数、不追加 probe；冻结 B 刷新 `frame_frozen` 保留旧值（快照不变）；解锁后错误批（source 不匹配、缺失数据、未知图框）快照不变、锁定 A 刷新 `object_locked` 保留旧值（快照不变）；快照重开一致、渲染 SHA 相同，重开后继续更新 A 到 sourceVersion3/bindingVersion3 且几何/面板不变。
- **C01–C02 能力差异/外部未验**：集成能力 8 项 `supported=5`（S3 事件→统计管线、S3 stale/refresh、S3 版式隔离/快照、S4 引文链、S4 同图组版）、`limited_degradation=1`（合成 FCS/工作区+基础统计+SVG 子集）、`unsupported=1`（I04–I08/K04–K08 与原生交换）、`unverified_external=1`（真实外部桌面软件）；深拷贝隔离；events/statistics/vector 模块能力摘要各 3/1/5/1；外部未验报告全部 `verified=false`、不启动/下载/安装 FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ、不读写用户数据/库/工程/字体/配置、原生格式未实现。

## 未验

真实 FlowJo/SPSS/Illustrator/EndNote/Zotero/Office-WPS/ImageJ 桌面软件、原生 `.wsp/.sav/.zsav/.spv/.ai/.ait/.pdf/.enl/.rdf/.sqlite/.docx/.pptx/.xlsx` 交换、GUI/输入法/录屏、Windows/Linux、并发/性能门槛；本卡未启动任何外部桌面软件，未读取/修改用户数据；image/demo02 回归复用仓库既有隔离 `构建/imagej/` headless 资产并关闭 helper。
