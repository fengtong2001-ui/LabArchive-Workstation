# MOD-E-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：MOD-E「Origin 科学绘图」（M4，role 绘图，depends DEMO-02；scope「editors/plots、拟合计算包」；accept「E01–E03 通过，字段交换不影响图层映射」；resume「先实现确定性线性拟合样例」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-E-build-01）
- 接手：核对 DEMO-02 复核 DONE、current=MOD-E、34 tasks、DONE 23/34；记录 `00-pre-state.json`（1255 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、参考夹具 7 文件散列、新目录起始不存在）；MOD-E 置 ACTIVE（owner 我），current 保持 MOD-E；`check.py --sync` 与 check 0。

## 1. 设计与实现

1. 读取任务卡、PLAN 第 04 节相关场景、06–12、19 节 E（Origin）、26–30 节；核对 PACT-01 `contracts/` 1.0.0、ARCH-01 规则（editors 仅 contracts+$self、workers 仅 contracts+$self、无第三方/文件/GUI/网络）；检查既有 MOD-A `GridSession` 公开接口、MOD-C `PrismSession`+`workers/stats` 端口隔离风格、MOD-G 快照风格与 DEMO-01/02 证据惯例。
2. 写 `docs/workstation/evidence/MOD-E/MOD-E-build-01/ADR-08-plots-linear-fit.md`：决定 `editors/plots/` 无头会话 + 独立 `workers/plots/` 确定性线性拟合计算包、`fit_engine` 注入端口、稳定字段 ID、轴/曲线/图层独立模型历史、不可变拟合记录与拟合曲线、线性拟合子集 E06、E04–E08 未实现与 Origin 外部未验、回退。
3. 新增 `workers/plots/`（纯标准库 `copy/hashlib/json/math` + 同目录）：
   - `envelope.py`：PACT-01 1.0.0 `ok`/`error_response`/canonical JSON/SHA-256。
   - `linear_fit.py`：`linear_least_squares(xs,ys,weights=None,x_range=None,field_x_id/field_y_id/curve_id)` 与 `LinearFitEngine.fit`/`analyze`；正权重/普通 OLS、闭区间 `xRange`、逐点排除 `missing_value`/`non_finite`/`invalid_weight`/`out_of_range`、残差表（index/x/y/fitted/residual/weight/weightedSquaredResidual）、拟合记录（fieldX/fieldY/inputRange/parameters/pointsUsed/exclusions）、`values{slope,intercept,rSquared,sse,n,df,xMean,yMean}`、`inputDigest=sha256(canonical JSON input)`、`paramsDigest`、6 outputs、引擎名/版本/精度、稳定错误原因；`__init__.py`、`README.md`。
4. 新增 `editors/plots/`（纯标准库 `copy/hashlib/json/math/re` + 同目录，不导入 `workers/plots`）：
   - `envelope.py`、`model.py`（ROLES x/y/error/ignore、数值/误差非负校验、曲线样式键 color/lineStyle/lineWidth/symbol/symbolSize/errorBars、轴补丁 title/unit/min/max/tickMajor/tickMinor/position/visible 校验与默认轴/层）。
   - `profiles.py`：`origin-style` 内部参考配置、角色声明、9 项能力差异（supported=3 E01/E02/E03、limited_degradation=1 E06 线性子集、unsupported=4 E04/E05/E07/E08、unverified_external=1 真实 Origin 桌面/原生 .opj/.opju）、`unverified_external_report()` verified=false。
   - `session.py` `PlotSession`：字段稳定 ID/角色/重排与角色占用守卫；默认轴/层；`add_axis`/`update_axis`/`set_axis_*`/`add_layer`/`update_layer`；`add_curve`/`update_curve`/`get_curve`/`curve_series`（按字段 ID 解析数据/误差或拟合线）；`linear_fit` 经注入 `fit_engine` 端口计算、保存不可变拟合记录并添加 fit 曲线；`get_fit`/`list_fits`；`undo`/`redo` 仅轴/层/曲线模型；`summary`/`to_snapshot`/`snapshot_json`/`from_snapshot`（恢复字段/角色/顺序/轴/层/曲线/拟合记录与计数器）。
   - `__init__.py`、`README.md`。
5. 新增 `tests/plots/run_tests.py` 薄入口（仅 `__future__/os/subprocess/sys/pathlib`，无第一方导入）+ `tests/plots/README.md`；`tools/plots/run_plots_tests.py` 22 断言（B01–B07、E01_01–03、E02_01–03、E03_01–06、P01、C01–C02），包括用真实 MOD-A `GridSession` 公开 `cell_value` 读取三列注入绘图字段、CountingFitEngine 计数、手算加权拟合、错误信封 Schema、能力差异与快照重开。
6. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、旧证据、正式应用源码、夹具；未下载/安装依赖；未启动 GUI/Origin/Tk/Qt；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **E01 自动字段 ID 被失败请求消耗**：初版 `add_field` 在校验值之前调用 `_new_id`，非法负误差请求使 `field_counter` 前进，随后合法 `short-y` 获得 `field-0005` 而测试构造的下一条曲线引用 `field-0004` 返回 `field_not_found`。修正为校验角色/数值/元数据后再分配自动 ID（`add_axis`/`add_layer` 同样先验证再分配，避免失败烧号）；`short-y` 为 `field-0004`、错误列表恢复为 `length_mismatch`，断言未放宽。
2. **B04/B05 模块数量阈值**：初版把 `editors/plots` 文件数门槛写成 ≥6、`workers/plots` ≥4；实际模块为 5/3 个 py 文件（README 单列）。修正为与模块清单一致的 ≥5/≥3，静态导入/禁用 token 检查未改。
3. **E01_02 期望字段顺序写错**：`move_field(field_err, 1)` 从 `[err,y,x]` 移出再插入索引 1 的结果是 `[y,err,x]`（`field-0002,field-0003,field-0001`）；初版误写成 `[err,x,y]`，且重开字段顺序比较在新增 `extra` 字段之后读取（此时多出 `field-0004`）。改为在新增前记录 `reopen_order_before_add` 并按实际移序 `[y,err,x]` 断言；映射/数据/ID 保持断言不变。
4. **E03_02 检查时机误报**：初版在连续三次撤销后又 redos 恢复，却在断言里读取 `s2.curve_series(fit_curve_id)` 仍期望撤销态颜色 `#D9534F`（实际已被 redos 恢复为 `#00AA00`）。改为在 `und_fit` 后立即捕获 `fit_series_style_after_fit_undo` 再 redos；同时修正 `other_layer_unchanged` 只比较第二图层的轴子集（原来拿第二层轴与全量轴列表比较）。拟合记录不变、调用次数恒 1、第二层隔离与三次撤销/重做恢复断言完整保留。
5. **E03_03 公开结果缺少 `inputs`**：测试从 `linear_fit` 公开响应读取 `inputs.weights` 时 `KeyError('inputs')`（拟合记录里已有但公开响应未带）；在 `PlotSession.linear_fit` 成功响应补出 `inputs` 副本（可追溯输入 x/y/weights），未改计算语义。
6. **E03_06 重开后编辑后再比较初态**：初版在调用 `edit_after`（改轴）与 `next_fit` 后读取 `undoDepth`/`x-axis` 初值，导致 `undoDepth` 已是 2、min 已是 -3 的误报。改为在编辑前捕获 `reopened_undo_depth_initial` 与 `reopened_axis_before_edit`；快照内容逐字段相等、版本单调、新 ID 计数器不回退断言保持。
7. **C01 能力差异变异测试顺序错误**：初版先修改 `diff["capabilities"][0]["status"]="MUTATED"` 再检查 `by_id["E01"]=="supported"`，导致自检误报；改为对独立 `probe=capability_diff()` 变异，断言原始 `diff` 与再次 `capability_diff()` 均未受影响。
8. **E01_03 期望错误码顺序修正**：`field_id` 重复错误正确返回 `validation_failed/duplicate_field_id`，缺失字段返回 `not_found/field_not_found`（初版期望列表里漏了 code 差异）；最终 9 类错误原因按实际稳定原因断言且所有 ErrorResponse 通过 Schema。
9. **临时路径笔误清理**：编写测试套件时一次 `write` 误落至仓库外相邻同名目录，已立即移至仓库 `tools/plots/run_plots_tests.py` 并删除仅由该次操作创建的空目录，仓库/正式路径未受影响（最终 09 扫描无残留）。

修正后 `tests/plots`：**22 PASS / 0 FAIL**，exit 0；A/B 新临时目录去 `ranAt` 后 02–07 JSON 一致；场景 JSON 输出 03–07。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/plots/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-E pass=22 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/m1/run_m1.py`：exit 0，6/6、215 断言。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/demo01` 35/0、`tests/demo02` 43/0 均 exit 0（代码/既有断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（209 文件/117 py/1 JS-TS、514 imports、141 解析边；layers adapters=28, contracts=51, core=11, editors=47, hosts=10, shell=7, tests=45, workers=10）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current MOD-E`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1255 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/Origin/Office/WPS/Java 残留进程。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-plots-tests.json/.txt`、`03-e01-column-roles.json`、`04-e02-layer-axis-editing.json`、`05-e03-linear-fit.json`、`06-capabilities-fit-controls.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-08-plots-linear-fit.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实 Origin/OriginPro 桌面重开、原生 `.opj/.opju` 读取/写回、导出保真、图模板/三维/矩阵图、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）均未验；未下载/安装/启动 Origin 或任何 GUI，未读取/写入用户 Origin 工程/数据/配置。
- E04 共享轴联动/多图叠加、E05 矩阵热图/等高线、E07 模板批图、E08 三维/原生交换未实现，显式登记 `unsupported`；E06 仅线性最小二乘子集（正权重/闭区间/排除原因/残差表）标 `limited_degradation`；E01–E03 通过并支持基本多轴/多图层容器。
- `editors/plots` 不导入 `workers/plots`，需调用方注入 `LinearFitEngine`（未注入时 `no_fit_engine`）；`PlotSession` 为内存会话，快照 JSON 由调用方/既有 STORE 保存，不新建存储层；模型 undo/redo 不恢复字段顺序/角色变更、不移除拟合记录；`linear_fit` 操作进入模型历史（撤销移除拟合曲线但保留拟合记录）。

## 5. 交接与回退

- `tasks.json`：MOD-E 置 REVIEW（owner 我，工单 MOD-E-build-01，evidence 14 项，reviewer 空，current 保持 MOD-E），不置 DONE；既有 DONE 未改。
- 复核：全新临时目录串行运行 `tests/plots/run_tests.py`（预期 22/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、既有回归 document/grid/slides/image/wps/references/demo01/demo02、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-08、README/WORKLOG；确认无残留进程/外部依赖/GUI/Origin 且受保护文件/参考夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/plots/`、`workers/plots/`、`tests/plots/`、`tools/plots/`、`docs/workstation/evidence/MOD-E/`；恢复 `tasks.json` MOD-E 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先实现确定性线性拟合样例」），删除 HANDOFF 顶部 MOD-E 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
