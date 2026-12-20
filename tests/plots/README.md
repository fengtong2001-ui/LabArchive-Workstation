# tests/plots/ — MOD-E 科学绘图与线性拟合测试入口

`tests/plots/run_tests.py` 是仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/plots/run_plots_tests.py`。纯 Python 3.9 标准库 + 既有 MOD-A `GridSession` 公开接口 + 新增 `editors/plots`/`workers/plots`；无 GUI/Origin/Tk/Qt，无网络，无下载/安装/第三方数值库；不读写文件系统/数据库/用户数据，只写 `--workdir`/`--out-dir` 指定的全新临时目录。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/plots/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY MOD-E pass=22 fail=0 contractVersion=1.0.0
```

输出：

- `02-plots-tests.json`：22 条断言结果与摘要
- `03-e01-column-roles.json`：MOD-A 工作表列包装、字段稳定 ID/角色、列重排后曲线映射/数据一致、快照重开
- `04-e02-layer-axis-editing.json`：轴范围/刻度/单位编辑、曲线样式/图例编辑独立撤销、多图层/多轴基础隔离
- `05-e03-linear-fit.json`：确定性线性拟合夹具、样式不重拟合/不影响他层轴范围、加权/区间/缺失排除残差表、错误边界与快照重开
- `06-capabilities-fit-controls.json`：角色声明/能力差异、拟合端口明细
- `07-external-unverified.json`：真实 Origin 桌面/原生 `.opj/.opju` 未验报告

## 覆盖（22 条断言）

- **B01–B07 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；MOD-E prestate 受保护旧文件与参考夹具 0 变化；`editors/plots` 仅标准库白名单+同目录模块、无其他编辑器/`workers`/核心/文件 IO/GUI/网络/数据库 token；`workers/plots` 仅标准库+同目录、无第三方数值库/IO；薄入口仅标准库且 README 齐备；代表性错误信封（`no_fit_engine`/`invalid_role`/`invalid_axis_range`/`invalid_line_width`）通过冻结 PACT `ErrorResponse` Schema。
- **E01_01–03**：用真实 MOD-A `GridSession` 构造 `Time/Signal/Err` 三列并经公开 `cell_value` 读取到 `PlotSession` 字段（不改 MOD-A，快照前后一致）；角色 X/Y/误差；稳定字段 ID `field-0001/2/3`；曲线/拟合记录只存 `xFieldId/yFieldId/yerrFieldId`；`reorder_fields`/`move_field` 后字段 ID、角色、数据与曲线映射不变；`curve_series` 数据/误差顺序一致；快照重开（去 `sessionId`）一致且下一个自动 ID 为 `field-0004`；绑定字段改不兼容角色返回 `role_in_use`；未知角色/重复字段 ID/负误差/缺字段/角色不匹配/长度不匹配/非法顺序返回 PACT 错误且无部分状态。
- **E02_01–03**：`update_axis` 修改范围/主次刻度/单位/标题/位置后 y 轴与字段原始数据不变，轴与曲线样式分别独立 undo/redo（先撤销曲线样式轴编辑保留，再撤销轴复原）；非法轴范围/刻度/属性、曲线颜色/线型/线宽/符号/误差条/图例、图层属性返回 PACT 错误且状态不变；第二组轴/图层/曲线基础容器：图层 2 轴范围与曲线样式在图层 1 编辑后不变，更新图层名称/可见性/图例开关后撤销恢复且图层 1 保持更改；轴数 4/层数 2/曲线数 2。
- **E03_01–06**：夹具 `x=[0,1,2], y=[1,3,5]` → slope=2、intercept=1、R²=1、SSE=0、df=1、三个残差≈0、fitted=[1,3,5]；拟合记录含曲线/字段 ID、使用点 `[0,1,2]`、无排除、参数 `weighted=false/xRange=null/inclusive=true`、`inputDigest=sha256:…`（71 字符）、引擎版本、拟合曲线 ID 与版本；绑定 fit 曲线 `kind=fit` 线点 `[0,2]→[1,5]`，原始字段不变；CountingFitEngine 验证样式/图例/轴编辑与三次 undo/redo 期间拟合调用次数恒为 1、拟合记录逐字段相等、第二图层轴范围与曲线不变；加权噪声点 `[0,1,2]/[1,2,4]` 权重 `[1,1,4]` 手算 slope=11/7、intercept=17/21、SSE=4/21、残差 `[4/21,-8/21,1/21]`，未加权 slope=3/2、intercept=5/6、SSE=1/6；`weights[2]=0` + `xRange[0,3]` 排除 `invalid_weight`/`out_of_range`，残差表仅 `[0,1,3]` 且 slope=2/intercept=1；缺失值排除 `missing_value`；无引擎/未知曲线/拟合曲线再拟合/非法区间/不足点/重复 fitId/权重长度不匹配/零 x 方差返回 PACT 错误且不产生部分拟合记录；含拟合/拟合曲线样式/多轴/历史快照重开内容一致、计数器不回退、可继续新拟合（fit-0002/fit-curve-0003）。
- **P01**：直接调用 `LinearFitEngine.fit` 校验 `inputDigest` 等于 `plots.fit-input.v1` canonical JSON SHA-256、输出/残差/拟合记录/引擎信息、正常输出 Schema 字段；契约主版本 2、未知方法、非法输入 Schema 分别返回 `unsupported_version`/`unsupported_operation`/`invalid_request` 且 ErrorResponse Schema 合法；失败请求不增加成功调用次数。
- **C01–C02**：能力差异 9 项 `supported=3`（E01/E02/E03）、`limited_degradation=1`（E06 线性子集）、`unsupported=4`（E04/E05/E07/E08）、`unverified_external=1`（Origin 桌面/原生 OPJ/OPJU）、角色 x/y/error/ignore 与公共接口/说明齐备、深拷贝隔离；外部未验 `verified=false`，策略不启动 Origin/不下载/不读写用户工程，原生 `.opj/.opju` 未解析/写回。

## 未验

真实 Origin/OriginPro 桌面重开、原生 OPJ/OPJU 读写往返、导出保真、GUI/输入法/录屏、Windows/Linux、并发/性能门槛；E04–E08 未实现项已在能力差异显式登记；未下载/安装/启动任何 GUI/Origin 软件，未读取/修改用户 Origin 工程、数据或配置。
