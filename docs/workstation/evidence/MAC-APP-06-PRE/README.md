# MAC-APP-06-PRE · 2.8.1 构建 7 · 2026-12-20

主仓 main 落后远端 2 个提交，原有 mac/ArchiveApp.swift、mac/SpecialistFormats.swift 和未跟踪工作树均保留。只改 hosts/mac/web/app.js、runtime/mac_bridge.py、tests/mac_app/{node_ui_harness.js,run_tests.py} 和本证据目录。runner 输出改向本目录，保留旧证据。仅 runner 重建主仓测试包。无 GUI、网络、提交、分发、升级、真实项目删除或 Prism 同步改动。

## 改前复现与改后对照

旧包 Info.plist 2.8.1/7，桥与原源码逐字节一致。在仓库外用 project.create_demo 创建项目，写入 runner 的 1919×149 合成八峰 PNG，image.open、image.profile、image.measure_batch 写两组各四条。每轮在相同路径恢复同一份草稿，project.open 后取 grid.view。Node 用 node_ui_harness.js 的 run 加载包内生产 app.js，设 wb 场景、真实项目摘要和网格，render 后按 A 列 ID 取按钮，document.fire('click') 同步发出，WK postMessage 转发给包内 /usr/bin/python3 JSON Lines 子进程。performance.now 计至事件同步返回、再至 Promise.all 完成。每版先三击一次，再交替首删、前五个不同 ID 连删各三轮。计时不含建夹具和重开，含 RPC、落盘、统计、前端回调，模拟 DOM 无原生绘制或图片解码。两版计时均使用相同无卡片节点的 harness 回退重绘，另有正式回归模拟局部更新。

|毫秒，中位数（最小–最大）|旧版|修后|
|---|---:|---:|
|单次事件同步返回|0.06（0.03–0.07），未锁|0.08（0.04–0.12），已锁|
|五次事件同步返回|0.07（0.07–0.09），未锁|0.09（0.08–0.13），已锁|
|单删完成|813.40（804.88–822.18）|16.63（16.30–16.66）|
|五连删全部完成|2489.35（2483.09–2490.54）|59.36（58.70–60.37）|
|单删 / 五连删 RPC 数|2 / 10|1 / 5|

同一按钮三击旧版 818.59 ms，三次 measurement.delete 加一次 project.summary，后两次返回 measurement_not_found，原文「测量记录不存在」。app.js 的 call → showError → toast 会提示两次。未复现逐字「该数据不存在」，也未证明原生弹窗或旧索引错删。修后 17.71 ms，仅一次删除，0 错误，剩 7 条。五连删均剩预期 3 条。

另用同一夹具在源码 MacRuntime 包装方法计时，三轮首删中位数如下。内部阶段有嵌套，不相加。

|毫秒|旧|新|
|---|---:|---:|
|measurement_delete|820.96|14.69|
|GridSession._commit_workbook 累计|388.31（328 次）|2.26（1 次）|
|_mark_grid_draft 含 XLSX 导出|2.46|2.12|
|_save_workspace_state 合计|1.31（2 次）|1.32（2 次）|
|_stats_sync|2.21|2.28|
|_document_publish_current|0.59|0.60|
|grid_view / stats_view|1.48 / 0.59|1.51 / 0.60|

旧 runtime/mac_bridge.py:1333–1383 对 A:AO 逐格平移、清尾，首删 8×41 次 set_cell_value/edit_cell。editors/grid/editor.py:430–550 每格都克隆、校验、重算、比较快照，变化格还会生成历史。提交计时不含调用前克隆。草稿、统计、论文各一次，无删除触发的图片打开、ImageJ 或重新读取原图 RPC。原 app.js:1220–1222 等两次 RPC 后全量 render，期间按钮可重复触发。

## 修复边界与回退

- runtime/mac_bridge.py:1333–1391 使用公开 select_range、copy_selection、paste_clipboard，含末尾空行，一次可撤销变更，恢复选择和剪贴板。保留同步草稿、统计、论文、状态保存，随响应带项目摘要。仅对格式合法但已缺失的系统编号返回 alreadyAbsent，不推断删除者，不新增历史。真实行优先，因此撤销后可重删。拒绝错误项目、非法编号、表头、缺测量模式或重复匹配。旧客户端可省略 projectId。2048 行新记录使用随机十六进制后缀，避免按行号重用、迟到请求误删新行，已有编号不迁移。外部若自行假设固定六位数字需适配。
- app.js:99–101、235–247、744–749、1228–1273、1496 起按项目和 ID 锁定，立即禁用并显示删除中，重绘仍锁，桥按序执行。连删结束仅替换结果卡，原图节点保持。失败提示并回读网格、统计和摘要，切项目丢弃旧应答。按行号编辑在删除期间暂停。
- 测试覆盖同 ID 三击加重绘重试、五连删、AO 标签与幸存行、失败解锁、非法输入和错误项目、刷新重开、重复请求历史不增、整行撤销重删、样本不足清空旧 P 和冻结值保持。独立故障注入逐次让第 1、2、3 次 _write_private 单次抛 OSError，三轮均恢复网格、撤销深度和动态显示，重开行一致。另测删尾后追加再重发旧 ID，新行保留。持续磁盘故障、断电、多进程并写、超大表、外部公式和实体鼠标未验。范围移动遵循网格公式平移语义，性能仍随行数增长。
- 回退前逐项比对并保留并行差异。仓库外 /tmp/pre06.Ke6Tg3/bak 存上述四文件原版，old.app 存主仓旧测试包。只撤回本轮差异，按需恢复主仓测试包并严格验签。不得回滚用户项目或其他工作区。

## WB 同步诊断（未改动）

1. runtime/mac_bridge.py:67–78、1828–1838、1852–1855 将同一峰 netArea 同时写 O/netIntDen、AG/peakAUC，但 V/W 主指标与值只有 peakAUC 及其值。单框 2169–2177 主指标是 netIntDen。836–866 按行提取，2585–2588 传当前工作簿记录。885–888 的默认指标服务旧统计，不会创建 Prism 表。
2. runtime/prism_workspace.py:229–235 仅按 primaryMetric 排序去重。hosts/mac/web/prism.js:67–68、87–97 主指标没有显式选中最近批次，混合时首项 netIntDen 排在 peakAUC 前。288 单次只发送一个指标。后端 387–414 缺省时 WB 优先 netIntDen，只有一个可选指标时采用唯一值。筛选要求模式、主指标、组别、数值及可选时间和通道匹配，跳过排除项，校验单位、通道和 ID。未按最新批次过滤，同指标历史行可能一起进入。
3. 422–446、487–503 按表型及来源（模式、指标、时间、通道等）匹配，默认更新同源表，另一指标另建，显式 target 或 replaceExisting=false 会影响复用。139–148、185–220 从项目私有 prism_workspace.json 持久化恢复。切换步骤 prism.js:49–60 读取已有目录。同步不建图，已有图可随表更新。prism.js:294–295 新图/原始图按 tableId 请求，runtime/prism_svg.py:453–462 未带 graphId 才新建并沿用表名，带 ID 的预览复用。prism_workspace.py:522–524 分析显式 autoCreateGraph 才自动建图，现版 prism.js:265–270 普通分析未传该标志。

包内隔离 RPC 实测如下。没有查看主人项目，不能由目录名反推本人操作。

|场景|表与图|
|---|---|
|新示例|无测量主指标，0 表 0 图|
|单框 1 行|写后 0/0，默认同步 netIntDen 1 行，1 表 0 图|
|纯波峰 8 行|8 行 O=AG，默认和显式重复同步同一 peakAUC 表，8 行 0 图。强选 netIntDen 返回 no_image_measurements|
|上述项目再加单框|选项为 netIntDen、peakAUC，未同步仍 1 表 0 图。省略指标同步后新增 netIntDen 1 行，合计 2 表 0 图|
|显式对单框表建图，重同步波峰、重开|保留 2 表 1 图，图名 wb · netIntDen|

建议 v2.9 从最近写入批次明确传主指标和选中 ID，先预览来源、历史行数和目标表，混合时显式选择，单框可独立同步。已有表先比较手工编辑、排除、来源、分析、图、拼版和论文绑定。冲突时保留原表并允许另存，旧条目仅经用户确认后归档并可恢复。禁止按名称或 O=AG 自动删表、删图、覆盖编辑或重绑。此次未清理数据。

## 验证

- 测试进程临时注入 MAC_APP_03_REAL_IMAGE 后运行 python3 tests/mac_app/run_tests.py，退出 0。3585 条 Python 断言，Node 删除相关检查 31 项（含夹具 RPC）、Prism 41、交互 54 和 58，数值 45、XML 38。六行首删 8.67 ms；稀疏七行先删一行再五连删 22.84 ms，与上方八峰基准分开。真实 WB 只读副本扫描通过，原件未变，临时副本已清除。无本轮桥、Java helper 或回放进程残留。
- python3 tools/arch/check_deps.py 退出 0，302 文件、0 违规。python3 docs/workstation/check.py 退出 0，47 任务、104 案例。node --check 分别检查 hosts/mac/web/app.js、hosts/mac/web/prism.js、tests/mac_app/node_ui_harness.js 均退出 0。codesign --verify --strict 构建/mac-app/实验档案工作站.app 退出 0。362 个受保护文件变更 0、缺失 0。
- 见 01-run-tests.json、01-run-tests.txt。未开窗、未做实体输入或外部统计软件对照。后续仅在另行授权的 v2.9 工单合入同步选择与界面。
