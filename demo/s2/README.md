# demo/s2/ — DEMO-02 无头集成层（S2 图像至汇报 + S4 引文段 + 办公配置切换）

本目录是 DEMO-02 的组合根/集成层（`demo/` 不在 ARCH-01 正式工作台分层内，只允许导入既有正式层与纯标准库），不重复实现 ImageJ、表格、Prism、演示、文档或文献模块的业务逻辑，不复制/新建存储层，不修改任何既有模块断言或实现。

| 文件 | 职责 |
|---|---|
| `artifacts.py` | 在显式全新合成 workdir 内生成合成 8 位灰阶 WB PNG（`band-01.png` 背景 10/条带 200/(2,1,4,2)；`band-02.png` 背景 20/条带 120/(1,1,3,2)；同名干扰 `distractor/band-01.png` 条带 90/(4,1,3,2)），像素值可手算；不读取用户数据或 REF-01 夹具文件。 |
| `workflow.py` | `S2Workflow`：经 `adapters.imagej.ImageJEngine`（现有 `构建/imagej/` headless 资产，不下载）+ `editors.image.ImageSession` 测量；记录追加同一张 `editors.grid.GridSession` 工作表（`Measurements`，15 列含 12 列 REF S2 基准字段 + 来源路径/原始像素散列/图像修订）；同图同 ROI 矩形去重返回既有行（不重复测量/追加），换图后相同坐标不误去重；`undo_measurement`/`redo_measurement`/`delete_last_measurement` 同步 MOD-A 单元格、`editors.prism.PrismSession` 按图分组列/表与 `editors.slides.SlidesSession` 动态图/摘要；`locate_measurement_row`/`locate_group` 经 `ImageSession.locate_result` 反查原图版本、ROI 坐标与 Prism 单元格；`check_source`/`move_source`/`reconnect_source` 图像源定位守卫（缺失/外部修改/同名干扰显式拒绝，仅显式指纹匹配才重连且不修改既有测量）；`setup_shell` 用 `shell.WorkbenchShell` 无头窗格模型演示关闭条带窗格释放视图后可继续测量再重开。 |
| `citations.py` | `S4CitationWorkflow`：在 `editors.document.DocumentSession` 中用 `editors.references.ReferenceSession`/`CitationPort` 完成 RIS/BibTeX 导入、重复条目合并/撤销/重做与旧引文重定向、带页码引文插入、numeric↔author-year 样式切换（仅替换引文展示段落与书目）、`locate_citation`/`locate_entry` 双向追溯附件/书目、三对象快照重开与重开后再切换样式；`endnote`/`zotero` 两套参考配置各跑一遍。 |
| `office.py` | `OfficeSwitchWorkspace`：复用既有 `core.project.ProjectStore` 沙盒与真实 MOD-F/MOD-A/MOD-G 会话，经 `adapters.wps_config.WpsConfigAdapter` 切换工具栏/快捷键并验证不触碰会话状态、光标/选区、SHELL-01 keymap 或草稿；不新建存储层。 |
| `panes.py` | 极薄 SHELL-01 `EditorPort` 适配器（Image/Sheet/Slides/Word/Prism），只转发公开会话方法与保存/订阅/快照，不持有业务数据。 |

## 既有模块真实缺口与有限降级（已报告，未修改既有模块）

- **MOD-C（Prism）**：只有 Column 表与独立双样本 t 检验（C01–C03），没有 Grouped 表/按组 n、均值、样本 SD 汇总 API（C04 范围）。`S2Workflow` 用普通 `ColumnTable`（每图一列，值=该图 ROI 均值）经 `PrismSession` 公开接口同步读取，在集成层计算 n/均值/SD 分组投影；两图各 n≥2 时同时调用 `PrismSession.run_analysis` 得到真实 t 检验结果并交叉核对组均值/方差（不改 MOD-C）。
- **MOD-A（Grid）**：无整行追加/删除/批量原子 API，集成层用公开 `set_cell_value` 逐格写同一工作表，并维护记录级撤销/删除索引以同步 Prism/Slides；绕过集成层直接对单个单元格 undo 不会同步记录索引（已登记限制）。
- **MOD-F（Document）**：继承 MOD-J 已登记的缺口（无原生引文域/锚点/文本范围替换）；`CitationPort` 仍只通过公开 `insert_paragraph`/`delete_block` 插入可撤销引文展示段落并托管锚点映射（未改 MOD-F）。
- **MOD-D（Image）**：无图像文件外部移动/重连身份守卫；`S2Workflow.check_source`/`reconnect_source` 以登记文件 SHA-256 做最小显式定位守卫，仅在 workdir 内合成图上工作，不改 MOD-D。

## 未验（外部能力）

真实 ImageJ/Fiji/Prism/Excel/PowerPoint/Word/WPS/EndNote/Zotero 桌面程序重开与插件域、原生库迁移、GUI/输入法/录屏、Windows/Linux、并发与性能门槛均未验；未启动任何 GUI/Office/文献软件，未下载/安装依赖，未读取/修改用户真实文献库、附件、配置或实验数据。ImageJ 仅使用仓库隔离目录现有 headless 资产（未随仓库提交；缺失时如实失败）；测试合成附件文件只写入 workdir。
