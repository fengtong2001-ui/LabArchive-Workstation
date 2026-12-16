# MOD-E-build-01 证据入口（Origin 科学绘图与确定性线性拟合）

工单：MOD-E「Origin 科学绘图」（M4，role 绘图，depends DEMO-02；scope「editors/plots、拟合计算包」；accept「E01–E03 通过，字段交换不影响图层映射」；resume「先实现确定性线性拟合样例」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-16，工单 MOD-E-build-01）。

路线：新增 `editors/plots/`（纯标准库无头 Origin 风格绘图会话）+ `workers/plots/`（纯标准库确定性线性拟合计算包，经注入 `fit_engine` 端口调用，不新建存储层、不复制图形状态）+ `tests/plots/run_tests.py` 薄入口与 README + `tools/plots/run_plots_tests.py`（22 断言）；证据 14 文件。设计/能力差异/限制/回退见 [ADR-08-plots-linear-fit.md](ADR-08-plots-linear-fit.md)，施工及自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行；本机内存偏紧）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/work-plots" --out-dir "$TMP/out-plots"
# 预期 exit 0；SUMMARY MOD-E pass=22 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"          # 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"     # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"       # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"         # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"        # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"          # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"   # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"         # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"         # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                       # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

无额外资产/依赖需要准备：绘图与拟合纯标准库、无文件/GUI/网络；`image`/`demo02` 回归使用仓库隔离 `构建/imagej/` 既有 headless 资产并关闭 helper，不下载/不安装/不启动 Origin 或任何 GUI。测试只写 `--workdir`/`--out-dir` 全新临时目录。

## 交付位置

- `editors/plots/`：`envelope.py`、`model.py`（角色/数值/样式/轴校验）、`profiles.py`（角色声明、9 项能力差异、外部未验）、`session.py`（`PlotSession`：字段稳定 ID/角色/重排、轴/层/曲线样式、独立 undo/redo、`linear_fit` 端口编排/不可变拟合记录/拟合曲线、`curve_series`、`summary`/快照重开）、`__init__.py`、`README.md`。
- `workers/plots/`：`envelope.py`、`linear_fit.py`（`linear_least_squares`、`LinearFitEngine` 端口：加权/普通 OLS、闭区间、排除原因、残差表、`inputDigest`/`paramsDigest`/错误）、`__init__.py`、`README.md`。
- `tests/plots/run_tests.py`（仅标准库薄入口，无第一方导入）+ `tests/plots/README.md`；`tools/plots/run_plots_tests.py`（22 断言：B01–B07、E01_01–03、E02_01–03、E03_01–06、P01、C01–C02）。
- 证据目录本文件所在 `docs/workstation/evidence/MOD-E/MOD-E-build-01/`（14 文件，见下表）；交接 `tasks.json`（MOD-E REVIEW/owner/evidence 14 项/reviewer 空，current=MOD-E）、`HANDOFF.md` 顶部 MOD-E 条目、`STATUS.md`（`check.py --sync`）。

## 验收映射

| 验收项 | 实测结果 | 证据 |
|---|---|---|
| **E01 列角色与稳定字段 ID** | 真实 MOD-A `GridSession` Raw 表 `Time/Signal/Err` 三列经公开 `cell_value` 读取（MOD-A 快照未变）注入 `PlotSession`；角色 x/y/error/ignore 声明与含义；字段稳定 ID `field-0001/0002/0003`；曲线只保存 `xFieldId/yFieldId/yerrFieldId` 并 `curve_series` 返回 x=[0,1,2]、y=[1,3,5]、err=[0.1,0.2,0.3]；`reorder_fields` 反序、`move_field` 后字段 ID/角色/数据/曲线绑定完全不变；被曲线绑定字段改不兼容角色返回 `validation_failed/role_in_use`；快照重开（去 sessionId）逐字段一致、重开新增字段为 `field-0004`；未知角色/重复 ID/负误差/缺字段/角色不匹配/长度不匹配/非法顺序返回 PACT `ErrorResponse`（Schema 合法）且无部分状态。 | `03-e01-column-roles.json`、E01_01–03、B07 |
| **E02 轴/曲线/图层编辑与独立撤销** | 默认/新增坐标轴：`update_axis` 改范围(-0.5..2.5)、主/次刻度(0.5/0.25)、单位 s、标题 Time、位置 top 后 y 轴/原始字段/曲线数据不变；轴撤销回默认并重做；轴编辑→曲线样式/图例编辑→撤销曲线仅曲线回原（轴保留）→再撤销轴回默认；非法轴范围/刻度/属性、曲线颜色/线型/线宽/符号/误差条/图例、图层属性共 16 类错误全部 PACT Schema 合法且状态不变；多轴/多图层基础容器：4 轴/2 层/2 曲线，图层 2 轴范围/曲线样式/图例在图层 1 编辑后不变，图层 2 属性更新可撤销恢复且图层 1 保留。E04 共享轴联动未实现显式登记。 | `04-e02-layer-axis-editing.json`、E02_01–03、C01 |
| **E03 线性拟合、隔离与拟合记录** | `[0,1,2]/[1,3,5]` → slope=2.0、intercept=1.0、R²=1.0、SSE=0、n=3/df=1、残差全≈0、fitted=[1,3,5]；拟合记录含 curveId/fieldXId/fieldYId、使用点 [0,1,2]、无排除、参数 `weighted=false/xRange=null/inclusive=true`、`inputDigest=sha256:…`（71 字符）、引擎名/版本、拟合曲线 ID 与版本；自动 fit 曲线 `kind=fit` 线点 `[0,2]→[1,5]`，原始字段不变；CountingFitEngine 验证样式/图例/轴编辑与三次撤销/重做期间调用次数=1、拟合记录逐字段相等、第二图层轴/曲线不变；加权噪声手算：未加权 slope=1.5/intercept=5/6/SSE=1/6，权重 [1,1,4] slope=11/7/intercept=17/21/SSE=4/21、残差 [4/21,-8/21,1/21]（容差内）；范围/权重/缺失排除（`invalid_weight`/`out_of_range`/`missing_value`）与残差表/使用点/区间参数/`fitRecord` 正确；无引擎/未知曲线/拟合曲线再拟合/非法区间/不足点/重复 fitId/权重长度/零 x 方差 8 类错误全部 PACT Schema 合法且不增加拟合记录；含拟合/拟合曲线样式/多轴快照重开内容一致、版本 `r8→r10` 单调、新拟合 `fit-0002`/`fit-curve-0003`。 | `05-e03-linear-fit.json`、E03_01–06、P01、B07 |
| **拟合端口与能力差异/外部未验** | `LinearFitEngine.fit` 直接调用 `inputDigest` 与 canonical JSON SHA-256 手动复算一致、6 个 outputs、残差/拟合记录/引擎/参数摘要齐备；版本 2→`unsupported_version`、未知方法→`unsupported_operation`、坏输入 Schema→`invalid_request`（PACT ErrorResponse 合法）且不计入成功调用。能力差异 9 项：supported=3（E01/E02/E03）、limited_degradation=1（E06 仅线性权重/区间/排除/残差表）、unsupported=4（E04/E05/E07/E08）、unverified_external=1（真实 Origin 桌面/原生 .opj/.opju 交换）；角色声明 x/y/error/ignore；外部报告 `verified=false`，策略不启动/不下载/不安装 Origin、不读写用户工程数据，原生格式未解析/未写回。 | `06-capabilities-fit-controls.json`、`07-external-unverified.json`、P01、C01–C02 |
| **边界/静态/回归与 ADR-08** | 冻结 contracts 56 文件 0 差异；prestate 1255 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；`editors/plots` 仅标准库白名单与同目录模块（5 个 py 文件）、无其他层/文件 IO/GUI/网络/数据库 token；`workers/plots` 仅标准库与同目录（3 个 py）、无第三方数值库/IO；薄入口仅标准库（`__future__/os/subprocess/sys/pathlib`）；无外部依赖/下载/GUI/Origin 启动；`tests/plots` 22/0 A/B 一致；`tests/m1` 6/6 215 断言；既有回归 document/grid/slides/image/wps/references/demo01/demo02 全部退出 0；ARCH-01 0 违规（实际计数见 09）；`check.py` 三模式 0；ADR-08 记录缺口/有限降级/未验/回退。 | `08-boundary-static.json`、`09-final-check.txt`、B01–B07、ADR-08、README/WORKLOG |

## 文件清单（14 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手前平台/时间/git/check/baseline/tasks（MOD-E TODO、current=MOD-E、DONE 23/34）、冻结 contracts 56 核对 0 差异、1255 个受保护既有文件散列、参考夹具 7 文件散列、新目录起始不存在 |
| `01-env-and-files.txt` | 平台/Python/工具路径、本轮新增 `editors/plots`、`workers/plots`、`tests/plots`、`tools/plots` 全部代码/README SHA-256/大小、无下载/新依赖/GUI/Origin 启动说明 |
| `02-plots-tests.json` / `02-plots-tests.txt` | 最终全新 workdir/out-dir 套件完整输出与结果（**22 PASS / 0 FAIL**）；A/B 去 `ranAt` 一致 |
| `03-e01-column-roles.json` | MOD-A 工作表列包装、字段角色/稳定 ID、列重排/移动后曲线映射与数据、错误边界与快照重开 |
| `04-e02-layer-axis-editing.json` | 轴范围/刻度/单位编辑、曲线样式/图例独立撤销、16 类校验错误、多轴/多图层基础隔离 |
| `05-e03-linear-fit.json` | 夹具拟合、残差表、拟合曲线/记录、样式不重拟合/他层隔离、加权手算、权重/范围/缺失排除、错误边界、快照重开 |
| `06-capabilities-fit-controls.json` | 能力差异 9 项/角色声明/配置信息、拟合端口直调明细 |
| `07-external-unverified.json` | 真实 Origin 桌面重开/原生 `.opj/.opju`/GUI 未验报告 |
| `08-boundary-static.json` | B01–B07 边界静态结果 + prestate/保护文件/参考夹具/契约/ARCH 计数/回归摘要 |
| `09-final-check.txt` | 最终校验：tests/plots A/B 22/0、M1 6/6 215、既有回归 document/grid/slides/image/wps/references/demo01/demo02、ARCH 0 违规、check.py 三模式 0、git/index、契约/受保护/夹具 0 差异、pycache/进程/脱敏扫描、01 一致性、证据散列与范围确认 |
| `ADR-08-plots-linear-fit.md` | ADR-08「Origin 风格科学绘图模块与线性拟合计算包」（决定/缺口/有限降级/未验/回退） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（实现、自测失败与修正、最终结果、未验与交接回退） |

## 关键结果、未验与交接

- `tests/plots` **22/0 exit 0**（A/B 新目录去 `ranAt` 一致、03–07 场景 JSON 一致）；prestate 1255 受保护旧文件、契约 56、参考夹具 7 文件均 0 变化；未提交/推送；git index 空；无 `__pycache__`/仓库残留；无 GUI/Origin/子进程残留（本卡不启动任何外部进程/GUI，除既有 image/demo02 回归 helper 由既有测试关闭）。
- **未验**：真实 Origin/OriginPro 桌面软件重开/导出/模板/三维/OPJ/OPJU 原生往返、GUI/输入法/录屏、Windows/Linux、并发与性能门槛（PLAN 26–30）；E04 共享轴联动/多图叠加、E05 矩阵热图/等高线、E07 模板批图、E08 三维与原生工程交换未实现并已登记；E06 仅线性最小二乘子集（权重/闭区间/排除原因/残差表）；真实 Origin 未下载/未安装/未启动，未读取/写入任何用户 Origin 工程、数据或配置。
- 交接：`tasks.json` MOD-E = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 MOD-E-build-01，evidence 14 项，reviewer 空），不置 DONE，current 保持 MOD-E；既有 DONE 未改。复核建议在新临时目录串行运行上方命令，抽查 03–09、ADR-08、README/WORKLOG，确认无外部依赖/GUI/Origin/残留进程且受保护文件/夹具未变；通过后置 DONE，失败退回 ACTIVE。回退：删除新增 `editors/plots/`、`workers/plots/`、`tests/plots/`、`tools/plots/`、`docs/workstation/evidence/MOD-E/`；恢复 MOD-E TODO/owner/evidence/reviewer/blocker 与原 resume「先实现确定性线性拟合样例」，删除 HANDOFF 顶部 MOD-E 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
