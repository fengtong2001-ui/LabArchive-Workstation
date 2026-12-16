# MOD-I-build-01 施工记录（WORKLOG）

- 日期：2026-12-17
- 任务：MOD-I「SPSS 统计工作区」（M4，role 统计，depends DEMO-02；scope「editors/statistics、统计计算包」；accept「I01–I03、Q04 通过，缺失和值标签语义可复验」；resume「先定义变量字典和标签显示策略」）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 MOD-I-build-01）
- 接手：核对 MOD-H 复核 DONE、current=MOD-I、34 tasks、DONE 25/34；记录 `00-pre-state.json`（1312 个受保护既有文件散列、冻结 contracts 56 文件 0 差异、参考夹具 7 文件散列、新目录起始不存在、MOD-I TODO/current=MOD-I）；MOD-I 置 ACTIVE（owner 我），current 保持 MOD-I；`check.py --sync` 与 check 0。

## 1. 设计与实现

1. 读取 MOD-I 任务卡、PLAN 第 04 节相关场景、06–12、23 节 I（IBM SPSS Statistics）、26–30 节 Q04 数值基准；核对 PACT-01 `contracts/` 1.0.0、ARCH-01（editors 仅 contracts+$self；workers 仅 contracts+$self）、既有模块公开接口/风格（`editors/grid`、`editors/plots`、`workers/stats`、`workers/plots` 注入端口、`adapters/*`、`demo/s2` 编排）。
2. 写 ADR-10：决定 `editors/statistics/` 无头统计工作区 + `workers/statistics/` 确定性计算包 + 注入端口；变量字典/值标签显示策略/缺失语义/筛选/重编码/输出树/撤销重做/快照；Q04 口径；有限降级/未验/回退。
3. 新增 `workers/statistics/`（仅标准库 `copy/hashlib/json/math` + 同目录）：
   - `envelope.py`：PACT-01 1.0.0 信封。
   - `engine.py`：`StatisticsEngine.frequency/descriptive/run`、纯函数 `compute_frequency/compute_descriptive`、`normalize_missing_rules/normalize_value_labels/is_user_missing/classify_values`；无状态确定性（`runId=stats-run-<请求摘要12位>`、`inputDigest=sha256:...`、`parameters` 保留规则/标签/显示/附加参数、`rawValuesDigest`、`engine=workers.statistics 1.0.0`）；缺失语义 null=系统缺失始终计入，用户缺失离散/数值范围，`missingN=userMissingN+systemMissingN`；频数结果分类含 `value/label/display/count/percentOfValid/percentOfTotal/missingKind`，描述统计含 `mean/sum/min/max/median/variance/varianceKind/stdDev`（N=0 null、N=1 方差/标准差 null）；错误全部 PACT ErrorResponse。
   - `__init__.py`、`README.md`。
4. 新增 `editors/statistics/`（仅标准库 `copy/hashlib/json/math` + 同目录，不导入 adapters/workers/其他层，不读写文件/GUI）：
   - `envelope.py`、`profiles.py`（`spss-style` 内部参考配置、缺失/值标签/百分比/ID 方案声明、10 项能力差异：supported=3 I01/I02/I03、limited_degradation=1 基础统计与缺失子集、unsupported=5 I04–I08、unverified_external=1 真实 SPSS 桌面/原生 SAV/ZSAV/SPV；`capability_diff` 深拷贝隔离；`unverified_external_report` verified=false）。
   - `session.py` `StatisticsSession`（schema `statistics.session.v1`）：稳定 `dict-0001`/`dataset-0001`/`var-0001…`/`row-0001…`/`out-0001…`/`filter-0001…`/`recode-0001…`；`_model_state/_commit` 提交前验证、失败恢复、不烧 ID、撤销栈+清空重做栈；`add_variable/update_variable/set_value_labels/set_user_missing/set_measure/set_decimals/set_value_label_display/set_view_mode/list_variables/get_variable/data_view/variable_view/current_view/raw_values_digest/summary`；`apply_filter/clear_filter/get_filter/visible_row_ids`（条件叶子/组合、类型/操作符校验、缺失比较为假、is_* 判定、隐藏行 ID 不改底层行）；`recode_to_new_variable/recode_history`（离散 from/values、range 含边界/重叠检测、else error/copy/system_missing/字面量、全底层行包括隐藏行、provenance/来源摘要/parametersDigest/计数、历史记录、失败无部分修改）；`run_frequency/run_descriptive`（注入引擎对可见行计算、参数含 filterId/inputRowIds/underlyingRowCount、成功后分配输出 ID、输出树节点 OutputTable/输出记录/变量快照、`get_output/list_outputs/output_tree/locate_output/outputs_for_variable`）；`undo/redo`（变量/字典/筛选/重编码，输出追加保留）；`to_snapshot/snapshot_json/from_snapshot`（变量/原始行/筛选/重编码历史/输出/计数/版本/撤销重做栈/labelDisplay/viewMode；诊断 traceSeq 不入快照）。
   - `__init__.py`、`README.md`。
5. 新增 `tests/statistics/run_tests.py` 薄入口（仅 `__future__/os/subprocess/sys/pathlib`，无第一方导入）+ `tests/statistics/README.md`；`tools/statistics/run_statistics_tests.py` 24 断言（B01–B08、W01–W03、I01_01–03、I02_01–04、Q04_01–04、C01–C02）：在全新 `--workdir/fixtures/q04-variable.json` 写合成 Q04 夹具，检查 SHA-256/字节/未加载第三方 GUI 模块；直接测试 `workers.statistics` 确定性/缺失/标签/错误 Schema；`StatisticsSession` I01/I02/Q04 逐条断言、PACT ErrorResponse Schema 校验、快照重开（去 sessionId 一致）与继续操作；输出 JSON `02-statistics-tests.json` 与场景 `03-i01-variable-dictionary.json`、`04-i02-data-preparation.json`、`05-i03-q04-output.json`、`06-capabilities.json`、`07-external-unverified.json`。
6. 未修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、`tests/demo01`/`tests/demo02`、既有测试、旧证据、正式应用源码、夹具；未下载/安装依赖；未启动 GUI/SPSS；未提交/推送。

## 2. 自测失败与修正（保留记录，未削弱验收）

1. **`StatisticsSession.recode_history` 属性/方法同名冲突**：初版同时定义内部列表 `self.recode_history = []` 与公开方法 `def recode_history(self)`，实例属性遮蔽方法，I02 调用 `s.recode_history()` 报 `TypeError: 'list' object is not callable`。将内部存储统一改名 `self.recode_log`（快照键 `recodeHistory` 保留，方法 `recode_history()` 返回副本与计数不变），全部调用恢复。
2. **初版 `recode_to_new_variable` 闭包结构错误**：重组方法时验证逻辑未包在 `mutate()` 闭包内且误写了 `except` 分支；重构为 `def mutate(): ...` 全部验证/计算在 `_commit("recode_variable:...", mutate)` 内执行，任何 SessionError 均由 `_commit` 恢复提交前模型快照并返回 PACT ErrorResponse，不烧变量 ID、不留历史/部分值；之后 11 类非法重编码与首个合法 `var-0002` 断言全部通过。
3. **W01 标签显示断言口径错误**：初版把开启标签显示后的 `99（用户缺失）`期望在 `validCategories` 中，但 99 仍受用户缺失规则约束，应位于 `missingCategories` 且 `display="用户缺失"`、`value=99`。修正断言为 `validCategories [(1,低),(3,高)]` + `missingCategories [(99,用户缺失)]`；缺失分类语义/输出结构未放宽。
4. **W02 有效/缺失数期望错误**：`[90,95,100,50,null]` 无用户缺失时应为有效 4（非 5）、缺失 1；字符串 `["a","b","NA","a",null]` 以 `"NA"` 为用户缺失时应为有效 3（a2+b1）、缺失 2（NA1+原生缺失1），初版误写 2/3。按实际缺失语义修正断言，引擎未改。
5. **快照包含诊断 `traceSeq` 导致错误路径快照比较误报**：初版 `to_snapshot()` 保存 `traceSeq`，非法操作返回 ErrorResponse 时 `_trace()` 递增该诊断计数，导致“非法操作后快照与操作前逐字段相等”断言失败（模型实际未变）。将 `traceSeq` 从 `to_snapshot` 必需字段恢复中移除（诊断计数器不属于模型状态；重开从 0 开始），错误路径“无部分修改”比较恢复严格逐字段一致。
6. **I01_03 连续撤销后的状态期望次序**：撤销栈顺序为 add→update→set_value_labels→set_user_missing；连续两次 undo 回退缺失规则与标签替换、保留中间 update（measure=ordinal/decimals=2/label 更新），重开后第一次 redo 重做标签替换。初版误期望两次 undo 后标签仍为“新低”；按栈语义修正断言（撤销/重做行为未改）。
7. **I02_02 表级原始摘要包含新变量**：重编码新增 `var-0002` 后整表 `raw_values_digest` 自然变化（摘要覆盖全部变量 ID+原始值），初版错误要求整表摘要等于重编码前。改为断言源变量记录与源变量逐行原始值不变、源值摘要不变（新变量值另断言），未放宽对原变量保留的要求。
8. **I01_02 视图/标签断言**：初版把切换标签后的行对象与切换前整行相等比较，与 display 必然变化矛盾；改为逐行核对 `rowId`/`values` 不变且 display 等于标签，同时核对变量视图、`rawValuesDigest`、切回后 display 恢复原始编码。
9. **README 断言计数**：初版测试 README 写 23 条，实际按 B8+W3+I01 3+I02 4+Q04 4+C2=24 修正为 24，最终套件输出一致。

修正后 `tests/statistics`：**24 PASS / 0 FAIL**，exit 0；A/B 新临时目录去 `ranAt` 后 02 JSON 一致、03–07 场景 JSON 一致。

## 3. 最终结果（以 `09-final-check.txt` 为准）

- `tests/statistics/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-I pass=24 fail=0 contractVersion=1.0.0`；A/B 两次全新目录一致（02 去 `ranAt`、03–07 场景 JSON 规范化一致）。
- `tests/m1/run_m1.py`：exit 0，6/6、215 断言。
- 既有回归：`tests/document` 47/0、`tests/grid` 56/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0 均 exit 0（既有代码/断言未改）。
- `tools/arch/check_deps.py`：exit 0、0 违规（233 文件/135 py/1 JS-TS、586 imports、162 解析边；layers adapters=33, contracts=51, core=11, editors=58, hosts=10, shell=7, tests=49, workers=14）。
- `check.py --sync`/无参/`--baseline`：均 0（`OK 34 tasks, 104 cases, current MOD-I`；`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；prestate 1312 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无 GUI/SPSS/FlowJo/Origin/Office/WPS/Java/ImageJHelper 残留进程。
- Q04 实测：99 用户缺失 → 有效 2、缺失 2（用户 1/系统 1）、均值 2.0、和 4.0、中位 2.0、方差 2.0、标准差 1.4142135623730951；解除规则后原始 `[1,3,null,99]` 保留 → 有效 3、缺失 1、均值 34.333333333333336（103/3）、和 103.0、中位 3.0；输出 out-0001/out-0002/out-0003/out-0004 与反查参数完整；标签显示仅变 display。
- 证据 14 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-statistics-tests.json`、`02-statistics-tests.txt`、`03-i01-variable-dictionary.json`、`04-i02-data-preparation.json`、`05-i03-q04-output.json`、`06-capabilities.json`、`07-external-unverified.json`、`08-boundary-static.json`、`09-final-check.txt`、`ADR-10-spss-statistics-workspace.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 真实 IBM SPSS Statistics 桌面软件、原生 `.sav/.zsav/.spv` 读写/输出查看器、交叉表与检验（I04）、线性/逻辑回归（I05）、SPSS 语法生成/重放（I06）、权重/分组/重复测量（I07）、SAV/ZSAV/输出格式交换（I08）、加权统计/分位数/置信区间/标准误/偏度峰度/流式大文件、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）均未验；未下载/安装/启动 SPSS 或任何 GUI，未读取/写入用户真实数据/语法/输出/配置。
- 描述统计仅数值变量；用户缺失规则仅离散值与数值范围（无字符串范围/复合缺失）；`else_rule` 字符串关键字 `error/copy/system_missing` 保留为控制词；筛选只存隐藏行 ID 并随缺失规则更新重算；输出为追加分析记录不随撤销删除；`labelDisplay` 为会话级视图偏好（不入撤销栈）；快照 JSON 由调用方保存，不新建存储层；所有数值计算纯 Python 浮点，容差 1e-9。

## 5. 交接与回退

- `tasks.json`：MOD-I 置 REVIEW（owner 我，工单 MOD-I-build-01，evidence 14 项，reviewer 空，current 保持 MOD-I），不置 DONE；既有 DONE 未改；`HANDOFF.md` 顶部已加 MOD-I 条目；`STATUS.md` 经 `check.py --sync`。
- 复核：全新临时目录串行运行 `tests/statistics/run_tests.py`（预期 24/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、既有回归 document/grid/slides/image/wps/references/plots/events/demo01/demo02、`tools/arch/check_deps.py`（0 违规）、`check.py` 三模式；抽查 03–09、ADR-10、README/WORKLOG；确认无残留进程/外部依赖/GUI/SPSS 且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除新增 `editors/statistics/`、`workers/statistics/`、`tests/statistics/`、`tools/statistics/`、`docs/workstation/evidence/MOD-I/`；恢复 `tasks.json` MOD-I 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先定义变量字典和标签显示策略」），删除 HANDOFF 顶部 MOD-I 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
