# tests/ext_g05（EXT-G05 PowerPoint 放映、演讲者视图与备注隔离扩展测试入口）

薄入口 `tests/ext_g05/run_tests.py` 只调用 `tools/ext_g05/run_ext_g05_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区测试通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/PowerPoint/WPS/Office/外部桌面软件/双屏；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录，不触碰原始夹具、正式应用或真实用户演示文稿/配置。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g05/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# 预期：exit 0；SUMMARY EXT-G05 pass=22 fail=0 contractVersion=1.0.0
```

`--workdir` 与 `--out-dir` 必须不存在或为空目录。输出：
- `02-ext-g05-tests.json`：22 个断言结果、摘要与范围；
- `03-g05-start-navigation.json`、`04-g05-audience-view-no-notes.json`、`05-g05-presenter-view-notes-next.json`、`06-g05-exit-origin-restore.json`、`07-g05-transient-snapshot-compat-errors.json`、`08-g05-unicode-boundary-static.json`、`09-g05-capabilities-external.json`、`10-boundary-guard.json`：场景明细（供证据归档与独立复核 A/B 比对）。

## 覆盖（22 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B04 | 边界/静态 | PACT 1.0.0；冻结 contracts 56 文件 0 差异；EXT-G05 prestate 1654 个受保护旧文件 0 变化、2 个允许 slides 文件实际变更、既有 26 个守卫 runner 0 变化且 `authorizedRegressionGuardOriginalHashes={}`、7 个参考夹具/contracts/catalog SHA `0ece6bac…` 104 行 0 变化、gap 子卡 `GAP-EXT-powerpoint-G05-macos-arm64`、新路径改前不存在；`editors/slides` 6 个 py 纯标准库/相对导入/无禁用 token/无文件系统 `open`；薄入口与 README |
| S01–S03 | 开始放映 | 显式页开始记录 `showId/show1`、`origin/start/current/index/slideOrder/total`、默认 audience、`active=true`、`elapsedSeconds=0` 且快照/版本/撤销/选择/内容不变；无参从当前 `selection_slide_id`（有效）开始，无选择从第一页；空演示 `show_no_slides`、未知页 `slide_not_found`、非法类型 `invalid_show_start`、重复 start `show_already_active`、未活动视图/导航/退出 `show_not_active` 全原子；退出后再次 start 生成 `show2/show3` |
| N01–N02 | 导航 | `show_next/show_prev` 顺序与页码；首尾边界停留 `noChange=true`；`show_first/show_last/show_goto(slide_id|index)` 与别名；同目标 `noChange`；非法/未知/越界/双参/非 int/bool index 稳定错误原子；导航不改内容/版本/快照/撤销/选择；`move_slide` 后的下一轮放映按新 `slideOrder` |
| A01–A02 | 观众视图 | 当前页可见 shapes/占位符/几何/有效 G04 主题样式/本地覆盖/4:3 页面尺寸；递归键扫描无 `notes/notesId/notesText/speakerNotes/nextSlide/elapsedSeconds/timer`；全部页备注唯一标记（中文/emoji/长文本/空备注）绝不出现在观众视图 JSON/任意字符串；不同页可见内容/页码正确；presenter 模式下查询观众视图仍严格无备注/无下一页/无计时 |
| P01–P02 | 演讲者视图 | 默认 audience 下 `get_presenter_view` 拒绝 `show_not_presenter_view`；`enter_presenter_view`/`switch_to_presenter`/`set_show_view` 切换后 state/view mode=presenter；presenter 视图含当前页备注 `notesText`/`notesId`、当前页观众安全 shapes、`nextSlide{slideId,index,slideNumber,title}`（末页 `null`，末尾不泄露下一页备注）、origin/start/page/total、`elapsedSeconds`；当前/下一页备注隔离；切换回 audience 后 presenter 视图再次拒绝；`tick()` 确定性递增 timer 且不改快照/版本/撤销；非法 tick/视图错误原子 |
| E01–E02 | 退出/不变量 | 从选中页/显式中间页开始→导航→切换视图→tick→exit 恢复 `originSelection/originSelectionSlideId` 与 `restoredSlideId/restoredIndex/currentSlideId/currentIndex/slideNumber` 原页；inactive 后 mode/view/showId 清空/state 保留回复原页；inactive exit `show_not_active`；重复放映正确；放映期间 8 类编辑/选择/撤销/发布操作拒绝 `show_active` 且快照/show 状态/版本/撤销栈不变；退出后编辑恢复可用 |
| R01–R02 | 瞬态/兼容 | 放映前/中/导航/切换/tick/退出快照、`snapshot_json`、`export_snapshot` 逐字段/字节一致，快照无 show 键、旧 15 键/旧对象形状不变、重开会话 inactive 且可重新 show1；G04 主题/多版式/本地覆盖/孤儿/4:3 同步后观众/演讲者读取有效内容，exit/重开不改 `design`/版式/形状/备注/版本 |
| U01–U02 | Unicode/边界/错误语料 | 中文/emoji 标题与备注、300+ 字符长备注、空备注 `notesText=""`、JSON clean、两轮独立会话确定性一致；单页 next/prev `noChange` 且退出回 0 页；U02 汇总所有记录错误（≥30 条）全部 PACT 1.0.0 ErrorResponse Schema 合法、3+ code/reason、输入/放映态/快照/版本/撤销/选择不变 |
| K01–K02 | 能力/外部未验/PPTX 降级 | `g05_capability_report()` profile `powerpoint-show-presenter-g05-headless`、11 项（supported=6/limited_degradation=2/unsupported=1/unverified_external=2）、`unsupportedCodes`、copy 隔离；`g05_unverified_external_report()` `verified=false` 8 features 全 false、未下载/安装/启动声明；旧 PPTX 适配器导出/重开兼容：快照/导出无 show 态、确定性字节、notesSlide 保留备注且 slide XML 不含备注、重开会话 inactive、再次 show 时观众仍无备注 |

## 未验

真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 放映/演讲者控制台/双屏投影/渲染/动画切换、完整原生 PPTX 放映设置与 notes-master 部件写盘、GUI/目视验收、Windows/Linux、并发与大文件性能门槛；能力报告 6/2/1/2、外部报告 `verified=false` 已登记。
