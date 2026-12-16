# DEMO-02-build-01 证据入口（图像至汇报与引文，S2 + S4 引文段 + 办公配置切换）

工单：DEMO-02「图像至汇报与引文」（M3，集成，depends MOD-B/MOD-D/MOD-G/MOD-J；scope「S2、S4 引文段与办公回归」；accept「完成 S2、S4 引文段及办公配置切换，S1 重跑通过」；resume「复用样例测量并更新演示，补测 WB 换图后向同一表追加及 Prism 读取」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-16，工单 DEMO-02-build-01）。任务卡状态与交接事实以 `docs/workstation/tasks.json`、`HANDOFF.md` 为准。

路线：新增无头集成层 `demo/s2/`（组合根与公开端口编排，不复制业务逻辑、不新建存储层、不改既有模块）+ `tests/demo02/` 薄入口+README + `tools/demo02/run_demo02_tests.py`（43 断言）；证据 14 文件。设计/缺口/回退见 [ADR-07-demo02-integration.md](ADR-07-demo02-integration.md)，施工与自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧，避免并发大进程）

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期 exit 0；SUMMARY DEMO-02 pass=43 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/work-d1" --out-dir "$TMP/out-d1"   # 35/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"          # 6/6、215 断言 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/work-doc" --out-dir "$TMP/out-doc" # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/work-grid" --out-dir "$TMP/out-grid"   # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/work-sl" --out-dir "$TMP/out-sl"     # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/work-img" --out-dir "$TMP/out-img"    # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/work-wps" --out-dir "$TMP/out-wps"      # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/work-ref" --out-dir "$TMP/out-ref" # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                       # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（Temurin 21 JRE + `ij-1.54p.jar` + `helper/ImageJHelper.class`）须存在。它是 `.gitignore` 的隔离资产、不随仓库提交；缺失时套件 B07/S2/C03 会如实失败，不伪造测量。合成附件文件只在 workdir 下；测试不读/写任何用户真实文献库、附件、配置或样本。

## 交付位置

- `demo/s2/`：`artifacts.py`（合成 WB PNG，手算像素）；`workflow.py`（`S2Workflow`：ImageJ 实测→同一 MOD-A `Measurements` 表追加/去重/换图追加/记录级 undo-redo-delete→Prism 分组投影+t 检验交叉核对→反查→Slides 动态/冻结图与摘要→快照重开→图像源移动/同名干扰拒绝/显式重连→SHELL-01 无头窗格关闭继续）；`citations.py`（`S4CitationWorkflow`：两配置 S4 全链路）；`office.py`（`OfficeSwitchWorkspace`：复用 ProjectStore + MOD-B 工具栏/快捷键切换与聚焦编辑保存撤销）；`panes.py`（薄 `EditorPort` 适配器）；`README.md`。
- `tests/demo02/run_tests.py`（薄入口，仅标准库无第一方导入）+ `tests/demo02/README.md`；`tools/demo02/run_demo02_tests.py`（43 条断言：B01–B09、S2_01–S2_13、S4_{endnote,zotero}_01–07、O01–O04、C01–C03）。
- 证据目录本文件所在 `docs/workstation/evidence/DEMO-02/DEMO-02-build-01/`（14 文件，见下表）。
- 交接：`tasks.json`（DEMO-02 REVIEW/owner/evidence 14 项/current 保持 DEMO-02，reviewer 空）、`HANDOFF.md` 顶部 DEMO-02 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **S2 图像→同一表→Prism→演示与回跳** | 合成 8×4 灰阶 `band-01`(bg10/band200/rect 2,1,4,2)、`band-02`(bg20/band120/rect 1,1,3,2)、同名干扰 `distractor/band-01.png`(band90/rect 4,1,3,2)。真实 ImageJ1 1.54p headless（`headless=true`、`imagejVersion=1.54p`、Java 21）实测：条带 ROI band-01 mean=200/8px/48µm²、band-02 mean=120/6px/36µm²；干扰同名图同 ROI mean=50/8px/48µm²（非 200，散列不同），全图 57.5/38.75/25。同一 MOD-A `Measurements` 表 15 列追加 row2/row3（版本 `img-band-01-v1`/`img-band-02-v1`、r1、来源路径/原始像素散列/标定 2x3um/ROI/坐标/完整结果表）；同图同 ROI 去重返回既有 row2（不重复测量/不改表），换图 band-02 同坐标 (2,1,4,2) 不误去重追加 row4 mean=70/8px/48µm²；关闭 pImage 窗格只释放订阅（1→0）余窗补位、会话保留，关闭期间继续追加 row5 band-01 全图 mean=57.5/32px/192µm²，`pane.reopen` 新窗格恢复读取/订阅（rows=2）；最终 4 行：band-01 [200,57.5]、band-02 [120,70]。Prism 分组投影 n/mean/sampleSD：band-01 n=2 mean=128.75 SD=100.76271631908303，band-02 n=2 mean=95 SD=35.35533905932738；两图 n=2 时真实 t 检验 succeeded（resultVersion 同 documentVersion、sampleSizes {band-01:2,band-02:2}、mean1=128.75/mean2=95、variance1=10153.125/variance2=1250、p=0.69863894146），undo 至 n=1 时显式 `insufficient_samples`（不展示过期成功值），redo/delete/re-append 同步；行/分组反查经 `ImageSession.locate_result` 返回原图版本 r1、ROI 坐标、原始散列、Prism 列/行值与来源。演示 3 页第 2 页贴动态图+冻结图+摘要文本；换图追加/undo/redo/delete/re-append 后动态图版本/摘要/散列更新，冻结图稳定字段（sourceVersion/bindingVersion/pngSha256/analysisSummary/graphData/frame）始终等于初始，动态/冻结 `chartMode`/运行版本/PNG 可区分且 `locate_chart` 可追溯；`SlidesSession.from_snapshot` 重开后去 sessionId 快照逐字段相等、页序/标题/摘要/两图定位一致。 | `02-demo02-tests.json`、`03-s2-image-to-slides.json`、S2_01–S2_13（含 S2_11、S2_13）、B07、C03 |
| **S2 图片移动/外部变化/重连** | `band-01` 移动到 `moved/band-01.png` 后登记 locator 保持 `images/band-01.png` 并断链 `not_found/source_unavailable`（autoMatched=false）；旧路径放同名干扰后 `check_source` 报 `fingerprint_mismatch/source_modified`（expected/actual 不同），显式重连旧路径被拒 `fingerprint_mismatch/source_identity_mismatch`（autoMatched=false、记录拒绝事件、locator 不变）；缺失候选 `not_found/source_unavailable`；仅显式重连 `moved/band-01.png`（SHA-256 匹配）成功并保持 r1、remeasured=false、measurementCount=2；3 个事件 `external_move/reconnect_rejected/explicit_reconnect`；既有 4 条测量记录、工作表、演示不变；合成附件/图像均只在 workdir。 | `03-s2-image-to-slides.json`、S2_12、ADR-07 §2.4 |
| **S4 引文段（endnote + zotero 独立）** | 两配置独立各跑：RIS 2 条（Smith/张三 2020、李娜/王小明 2021）+ BibTeX 2 条（ref-0003 重复 DOI/title-year-author 显式 imported 报告；ref-0004 Smith/Doe 2020 同年不同题名）；`find_duplicates` 1 组 [ref-0001,ref-0003]；4 附件（metadata 3 + sandbox-ref 1，合成附件文件散列不变）；4 条带页码引文 `p.20/pp.10-12/p.5/p.3`，endnote 默认 numeric `[1..4]`、zotero 默认 author-year（同年 Smith 3 条 2020a/b/c 消歧）；合并 ref-0003→ref-0001 填充 ISBN/PMID、转挂 att-0002（两附件全保留）、tags 合并，旧引文 cit-0001/0002 重定向 ref-0001（redirected=true、aliasChain）并重排（numeric 3 条编号 `[1,p20]/[1,pp10-12]/[2,p5]/[3,p3]`；author-year 2020a/b），`locate_citation`/`locate_entry` 双向追溯条目+附件+书目项+tags/collectionIds；undo 精确恢复 4 条目/空 aliases/旧引文回 ref-0003/原附件归属/合并前显示与书目，redo 重新应用；numeric↔author-year 切换前后文献库快照逐字段一致、正文 4 段+2 批注+页眉不变、块数 8 不变、仅引文块 ID 替换与书目重排，切回复原；文档+文献库+端口三快照重开内容逐字段一致（去 sessionId）、显示/书目/双向定位/重定向保留，重开后仍可切换样式且原对象/重开库不变。 | `04-s4-citation-segment.json`、S4_endnote_01–07、S4_zotero_01–07、ADR-07 §2.5 |
| **办公配置切换回归 + S1 重跑** | `WpsConfigAdapter` 切换 word/sheet/slides 工具栏（review/formulas/design）与快捷键 `sheet.quickSum=Mod+Alt+Shift+Q` 均 stateOnly、sessionStateTouched=false、keymapApplied=false；三会话快照/光标/选区/草稿/窗格顺序焦点/SHELL-01 16 条默认 keymap 全部不变；聚焦保存只改对应 ProjectStore 草稿（word/sess-1、sheet/sess-2、slides/sess-3，draftRev 0→1），word 中文插入/撤销/重做、sheet B4 3→4/撤销且选区 B2:B4 保留、slides 新增页/撤销，只影响自身会话/草稿；修改后工具栏/快捷键仍解析，只读 `sheet.quickSum` B2:B4 sum=6/count=3 且不改状态、`inserted=null`、`limited_degradation`；与集成 S2 grid/slides + S4 zotero document 组合挂载同一 shell，切换 3 工具栏/自定义快捷键、只读 `word.preview.pagination`、`slides.chart.locate`（冻结图 traceable/frozen）均不改三会话快照/窗格顺序焦点/keymap。既有回归 `tests/demo01` 35/0、`tests/wps` 44/0 等全部 exit 0。 | `05-office-config-switch.json`、O01–O04、`08-gaps-and-regression.json`、`09-final-check.txt` |
| **边界/静态/外部未验** | 契约 1.0.0 与 `GLOBAL_ORIGINAL_WRITE_ENABLED=false`；冻结 contracts 56 文件 0 差异；`00-pre-state.json` 的 1231 受保护旧文件 0 变化；REF-01 S2 参考 7 文件 0 变化；`demo/s2` 静态导入仅白名单标准库/既有正式层，无禁用 GUI/网络/数据库/Office token，薄入口仅标准库，无 legacy/demo.s1 导入；helper 资产存在且 Java 源无 `IJ.run(`/`RoiManager`/`WindowManager`/`GenericDialog`/Swing/Robot；`ErrorResponse` PACT Schema 校验通过；`unverified_external_report` EndNote/Zotero/WPS 三组件均 verified=false（未启动未读写用户数据）；helper close 后 alive=false、无残留 Java 进程。 | `06-boundary-static.json`、`07-external-unverified.json`、B01–B09、C01–C03、`09-final-check.txt` |
| **ADR-07 / 缺口 / 有限降级** | ADR-07 记录组合层决策。既有模块缺口（已报告未修改）：MOD-C 无 Grouped 表/按组汇总 API（C04 范围），集成层用普通 Column 表投影 n/mean/sampleSD + 两图 n≥2 时真实 t 检验交叉核对；MOD-A 无整行原子 API，集成层逐格写同一表并持有记录级撤销索引；MOD-F 继承无原生引文锚点/文本范围替换（CitationPort 有限降级）；MOD-D 无文件移动/重连守卫，集成层合成图范围显式 SHA-256 守卫。 | `ADR-07-demo02-integration.md`、`08-gaps-and-regression.json`、`09-final-check.txt` |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（DEMO-02 TODO、DONE 22/34、current DEMO-02）、冻结 contracts 56 核对 0 差异、1231 个受保护既有文件散列、REF-01 S2 参考 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `demo/s2`、`tests/demo02`、`tools/demo02` 全部文件 SHA-256/大小、无下载/新依赖/GUI/Office 启动说明（`构建/imagej` 为既有隔离资产） |
| `02-demo02-tests.json` / `02-demo02-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**43 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-s2-image-to-slides.json` | S2 实测、追加/去重/换图、窗格关闭继续、Prism 分组与 t 检验、反查、Slides 动态/冻结/重开、源移动/拒绝/重连 |
| `04-s4-citation-segment.json` | endnote/zotero 两配置 S4 全流程与完整快照/断言数据 |
| `05-office-config-switch.json` | MOD-B 工具栏/快捷键切换隔离、聚焦保存/撤销/重做、组合会话只读回归、草稿/资产状态 |
| `06-boundary-static.json` | B01–B09 边界静态断言结果、prestate/契约摘要 |
| `07-external-unverified.json` | EndNote/Zotero/WPS 外部桌面/原生库/GUI 重开未验报告 |
| `08-gaps-and-regression.json` | 既有模块缺口/有限降级登记 + 全部回归套件命令/退出码/计数摘要 + 资产/进程/边界确认 |
| `09-final-check.txt` | 最终校验：tests/demo02 A/B（43/0）、demo01 35/0、M1 6/6 215、document 47/0、grid 56/0、slides 57/0、image 30/0、wps 44/0、references 46/0、arch 0 违规、check.py 三模式 0、git/index、冻结 contracts/受保护 files/参考夹具 0 差异、pycache/残留/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-07-demo02-integration.md` | ADR-07「无头集成层 demo/s2」（决定/缺口/有限降级/未验/回退） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（设计、实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、边界与交接

- `tests/demo02` **43/0 exit 0**；S2/S4/O/C 全部通过；A/B 新 workdir/out-dir 两次去 `ranAt` 一致、03–07 场景 JSON 一致；`tests/demo01` 35/0；`tests/m1` 6/6 215 断言；既有 `tests/document` 47/0、`grid` 56/0、`slides` 57/0、`image` 30/0、`wps` 44/0、`references` 46/0 均 exit 0；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0；冻结 contracts/prestate 受保护旧文件/REF-01 S2 参考 0 差异；未提交/推送；git index 空；helper close 后无残留 Java 进程；无 GUI/Office/WPS/LibreOffice/EndNote/Zotero 进程；证据与新增代码脱敏扫描干净。
- **未验**：真实 ImageJ/Fiji/Prism/Excel/PowerPoint/Word/WPS/EndNote/Zotero 桌面程序与外部重开/插件域/原生库迁移、GUI/输入法/录屏、Windows/Linux、并发与性能门槛（PLAN 26–30）均未验；未启动任何 GUI/Office/文献软件，未下载/安装依赖，未读取/修改用户真实文献库/附件/配置/实验数据。`构建/imagej/` 是仓库隔离资产（gitignored），本次接手初期曾缺失并已向 chat 短报；随后资产可用，所有 ImageJ 相关断言在最终环境真实运行通过（本卡未下载/未修改资产）。
- **交接/复核**：`tasks.json` DEMO-02 = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 DEMO-02-build-01，evidence 14 项，reviewer 空），不置 DONE；`current` 保持 DEMO-02；MOD-J/MOD-G/MOD-D/MOD-B/MOD-F 等既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-07、README/WORKLOG；确认 `构建/imagej` 三项资产存在、`pgrep -f ImageJHelper` 为空、无 GUI/Office 进程、`tests/demo01` 35/0 与既有回归全绿；通过后置 DONE，失败退回 ACTIVE。
- **回退**：删除新增 `demo/s2/`、`tests/demo02/`、`tools/demo02/`、`docs/workstation/evidence/DEMO-02/`；恢复 `tasks.json` DEMO-02 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「复用样例测量并更新演示，补测 WB 换图后向同一表追加及 Prism 读取」），删除 HANDOFF 顶部 DEMO-02 条目并运行 `check.py --sync`；既有契约/模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
