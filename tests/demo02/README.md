# tests/demo02/ — DEMO-02 无头集成测试入口（S2、S4 引文段、办公配置切换）

`tests/demo02/run_tests.py` 是薄入口（仅标准库；不导入第一方模块，保持既有 ARCH-01 复制工作区夹具与 M1 回归），实际套件在 `tools/demo02/run_demo02_tests.py`。纯 Python 3.9 标准库 + 既有工作台模块 + `构建/imagej/` 现有 ImageJ headless 隔离资产（不下载/安装，资产缺失时如实失败）；无 GUI/Office/WPS/EndNote/Zotero 窗口或进程，无网络；只写 `--workdir`/`--out-dir` 指定的全新临时目录，不读取/修改用户真实文献库、附件、配置或实验数据。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/demo02/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY DEMO-02 pass=43 fail=0 contractVersion=1.0.0
```

输出：

- `02-demo02-tests.json`：43 条断言结果与摘要
- `03-s2-image-to-slides.json`：合成 WB 图、ImageJ 实测、同表追加/去重、窗格关闭继续、Prism 分组汇总与反查、演示动态/冻结与快照重开、图像源移动/同名干扰拒绝/显式重连
- `04-s4-citation-segment.json`：endnote/zotero 两配置的文献导入/重复合并/撤销重做/引文/样式切换隔离/双向定位/快照重开
- `05-office-config-switch.json`：WPS 工具栏/快捷键切换隔离、聚焦保存/撤销重做、S2/S4 会话组合不串写、只读路由
- `06-boundary-static.json`：契约/受保护旧文件/参考夹具未变、新层静态导入/禁令 token、helper 资产与无 GUI API、错误信封 Schema
- `07-external-unverified.json`：EndNote/Zotero/WPS 外部重开未验报告

## 覆盖（43 条断言）

- **B01–B09 边界静态**：契约 1.0.0 与全局原件写入关闭；冻结 contracts 56 文件 0 差异；`00-pre-state.json` 1231 受保护旧文件 0 变化；REF-01 S2 参考 7 文件 0 变化；`demo/s2` 静态导入仅白名单标准库/既有正式层，无禁用 GUI/网络/数据库/Office token，薄入口无第一方导入、无 legacy 导入；helper 资产存在且 Java 源无 `IJ.run(`/`RoiManager`/`WindowManager`/`GenericDialog`/Swing/Robot；错误信封 PACT Schema 合法；独立文件存在。
- **S2_01–S2_13**：全新 workdir 合成 `band-01.png`/`band-02.png`/同名干扰 `distractor/band-01.png`；真实 headless ImageJ helper 打开、标定 2×3 µm、干扰 ROI 均值 50.0（非原图 200）且散列不同；两张 WB 依次测量并追加同一 MOD-A `Measurements` 工作表（行 2/3：均值 200/120、面积 8 px/48 µm²、6 px/36 µm²、版本 `img-band-01-v1`/`img-band-02-v1`、r1、来源路径/原始像素散列/标定/ROI/完整结果表）；同图同 ROI 矩形去重（不重复测量/不改表/返回既有行），换图相同坐标 (2,1,4,2) 不误去重（band-02 均值 70 追加第 4 行）；演示贴入动态图+冻结图+摘要，冻结初始快照保留；关闭条带窗格只释放订阅（1→0）、ImageJ/Excel 会话保持，窗格关闭时继续追加 row5 全图 band-01（均值 57.5、32 px/192 µm²）、`pane.reopen` 新窗格读取当前会话订阅恢复；Prism 分组汇总 n/均值/样本 SD（band-01 [200,57.5] 均值 128.75 SD 100.7627…；band-02 [120,70] 均值 95 SD 35.3553…），两图 n=2 时真实双样本 t 检验 resultVersion/means/variances 与分组数值一致，系列点与分组列一致；表格行/分组反查原图版本、ROI 坐标与 Prism 单元格；undo/redo/delete/re-append 同步 MOD-A、Prism 分析状态、演示动态图/摘要，冻结图稳定字段始终等于初始（仅 `sourceTrace.currentSourceVersion` 为源当前版本信息）；动态图与冻结图模式/版本/PNG 散列不同且 `locate_chart` 均可追溯；`SlidesSession.from_snapshot` 重开后快照、页序/标题、摘要、图表版本/散列/位置/追踪一致；band-01 文件移动后登记路径缺失拒绝自动匹配同名文件（`not_found/source_unavailable`），旧路径放同名干扰返回 `fingerprint_mismatch/source_modified`，显式重连干扰被拒（`fingerprint_mismatch/source_identity_mismatch`），缺失候选拒绝，显式重连移动文件（SHA-256 匹配）成功且不重测、原测量版本/记录不变；helper `close()` 后 `alive=false`、无残留 Java 进程。
- **S4_endnote_01–07 / S4_zotero_01–07（两配置独立各 7 条）**：RIS 2 条 + BibTeX 2 条（含 1 条重复 DOI+title-year-author 显式 `on_duplicate="import"` 报告）；`find_duplicates` 1 组 [ref-0001,ref-0003]；条目作者顺序/年份/标识符保留；插入 4 条带页码引文（`p. 20`/`pp. 10-12`/`p. 5`/`p. 3`），endnote 默认 numeric `[n, p…]`、zotero 默认 author-year（同年 3 条 a/b/c 消歧）；`CitationPort` 定位旧引文 prior 合并指向 ref-0003 + 附件 att-0002 + 书目项；合并 ref-0003→ref-0001 补全 identifiers.PMID/ISBN、附件全部保留转挂（att-0001/att-0002）、标签合并，旧引文 cit-0001/0002 重定向 ref-0001（redirected true/aliasChain），引文重排（numeric 3 条、author-year 2020b），`locate_entry("ref-0003")` 解析 ref-0001 且 citations 2 条；undo 精确恢复 4 条目/空 aliases/旧引文回 ref-0003/附件归属/合并前显示与书目，redo 重新应用；样式切换 numeric↔author-year 前后文献库快照逐字段相等、正文 4 段+批注 2 条+页眉不变、块数 8 不变、仅引文展示段落块 ID 替换、书目重排且切回复原；正文引文↔条目↔附件↔书目双向定位（pageLabel、attachments、bibliographyItem、collectionIds、tags）；文档+文献库+端口三快照重开内容/版本/显示/书目一致，重开后定位仍重定向可追溯，且可再次切换样式并保持原对象不变；合成 sandbox 附件文件散列全程不变。
- **O01–O04 办公配置切换与组合**：真实 MOD-F/MOD-A/MOD-G 会话经 `WpsConfigAdapter` 切换 toolbars（word→review、sheet→formulas、slides→design）及快捷键（sheet.quickSum `Mod+Alt+Shift+Q`）均为 stateOnly、`keymapApplied=false`，会话快照/光标/选区/草稿/焦点/顺序/SHELL-01 16 条默认快捷键不变；聚焦保存只写对应 `ProjectStore` 草稿（word/sheet/slides 分别 `sess-1/2/3` `draftRev 0→1`），其他草稿与 `ORIGINAL_WRITE_ENABLED=false` 不变；word 中文插入/保存/撤销/重做、sheet B4 3→4 保存/撤销且选区 B2:B4 保持、slides 新增页保存/撤销，各自只影响自身会话与草稿；修改后工具区/快捷键仍可解析，`sheet.quickSum` 只读汇总 B2:B4=6/count3/平均值2 且不改会话/选区/keymap；与集成 S2 grid/slides + S4 zotero document 组合挂载到同一 SHELL-01 shell，切换 toolbars/快捷键与只读 `word.preview.pagination`、`slides.chart.locate` 均不修改三会话快照、窗格顺序/焦点/keymap。
- **C01–C03 外部未验/清理**：`unverified_external_report()` 两参考配置 verified=false（EndNote/Zotero 桌面/原生库未启动未访问），WpsConfigAdapter 三组件外部重开 verified=false；ImageJ helper 关闭后 `alive=false` 且无集成进程被启动。

## 未验

真实 ImageJ/Fiji/Prism/Excel/PowerPoint/Word/WPS/EndNote/Zotero 桌面程序、外部格式重开/插件域/原生库、GUI/输入法/录屏、Windows/Linux、并发与性能门槛均未验；未启动任何 GUI/Office/文献软件，未下载/安装依赖，未读写用户真实数据。既有模块缺口（MOD-C 无 Grouped 表/汇总 API、MOD-A 无整行原子 API、MOD-F 无原生引文域/文本范围替换、MOD-D 无外部文件重连守卫）未修改既有模块，集成层按 `demo/s2/README.md` 与 `ADR-07-demo02-integration.md` 显式有限降级并登记。
