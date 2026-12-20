# tests/statistics/ — MOD-I SPSS 风格统计工作区测试入口

`tests/statistics/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 复制工作区夹具与 M1 回归），实际套件位于 `tools/statistics/run_statistics_tests.py`。纯 Python 3.9 标准库 + 新增 `editors/statistics` + `workers/statistics`；无 GUI/SPSS/Tk/Qt、无网络、无下载/安装/第三方依赖（无 numpy/pandas/scipy）；不读写用户真实 SPSS 数据/语法/输出/配置，合成 Q04 夹具仅在 `--workdir`/`--out-dir` 全新临时目录生成。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY MOD-I pass=24 fail=0 contractVersion=1.0.0
```

## 覆盖（24 条断言）

- **B01–B08 边界/静态**：契约 1.0.0；冻结 contracts 56 文件 0 差异；MOD-I prestate 受保护旧文件（1312）与参考夹具 7 文件 0 变化；`editors/statistics` 仅标准库白名单（copy/hashlib/json/math）+同目录（无 adapters/workers/core/shell/hosts/其他编辑器、无文件 IO/GUI/网络/数据库 token）；`workers/statistics` 仅标准库+同目录；薄入口仅标准库且 3 个 README 齐备；代表性错误信封通过 PACT `ErrorResponse` Schema；workdir 合成 Q04 夹具 SHA-256 稳定且未加载 numpy/pandas/scipy/tkinter/PyQt/PySide。
- **W01–W03 统计计算包**：`workers.statistics.StatisticsEngine` 纯确定性频数/描述统计；Q04 `[1,3,null,99]` 用户缺失 99 → 有效 2/缺失 2/均值 2，移除规则 → 有效 3/缺失 1/均值 103/3，标签显示只改 `display`；范围用户缺失、有效 N=1 方差/标准差 null、N=0 空表、字符串离散缺失；10 类非法请求/版本/方法/类型/缺失规则错误 PACT Schema 合法（`unsupported_version`/`unsupported_operation`/`type_mismatch`/`validation_failed`）。
- **I01_01–03 变量字典**：变量元数据（名称/数值或字符串/measure/decimals/width/label）、值标签、离散/范围用户缺失、稳定 `var-0001`/`dict-0001`；14 类非法字典/重复名（含大小写）/坏标签/坏缺失规则/改保护属性错误 PACT Schema 合法且快照逐字段不变（无部分修改、不烧 ID）；值标签显示切换只改 `display` 文本（`低/高/./用户缺失` ↔ `1/3/./99`），原始值/摘要/变量视图均不变；数据视图↔变量视图共享底层行；元数据更新/标签/缺失规则撤销重做与快照重开、重开后继续撤销重做。
- **I02_01–04 数据准备**：条件筛选（`ge`、`is_system_missing`、`is_user_missing`、`is_valid`、`or` + `in` 组合）只记录隐藏行不删底层行，清筛选恢复全部行且原始值不变，非法条件不改变状态；重编码到新变量保留原变量及原始值，新变量 `var-0002` 带规范化映射/else/来源/摘要/计数 provenance，隐藏行同样重编码，`recode_history` 可追溯；11 类非法重编码（未知来源、重名、区间重叠、重复来源、目标类型、非法 else、未匹配、copy 类型、坏 mapping、坏区间、坏标签）错误 Schema 合法、快照不变、随后首个合法变量为 `var-0002`；筛选+重编码快照重开一致（去 `sessionId`），重开后按筛选统计、撤销重做、清除筛选与撤销清除均可继续。
- **Q04_01–04 固定夹具统计输出**：列 `[1, 3, null, 99]` 指定 99 为用户缺失 → 有效 2、缺失 2（用户 1/系统 1）、均值 2、和 4、中位 2、样本方差 2、标准差 √2、频数类别 1/3 各 1、用户缺失类别 99 计 1、系统缺失 1；移除 99 缺失规则后底层仍保留 99（原始值/摘要不变）→ 有效 3、缺失 1、均值 103/3≈34.3333、和 103、中位 3、频数 1/3/99 各 1；输出树 4 节点含 variableId/parameters/missingRules/validN/missingN/mean/engine/runId/inputDigest，可 `locate_output` 反查变量与参数；值标签显示开启后频数 `display` 为 `低/高/用户缺失` 而 raw `value` 仍 1/3/99，关闭恢复 `1/3/99`，原始值摘要不变；99 缺失规则切换的 undo/redo、输出保留、快照重开一致及重开后新输出/撤销继续。
- **C01–C02 能力差异/外部未验**：10 项能力 `supported=3`（I01/I02/I03）、`limited_degradation=1`（基础统计与缺失子集）、`unsupported=5`（I04 交叉表、I05 回归、I06 语法重放、I07 复杂设计、I08 SAV/ZSAV/输出交换）、`unverified_external=1`（真实 SPSS 桌面/原生 SAV/ZSAV/SPV）；`spss-style` 内部参考配置、深拷贝隔离；外部报告 `verified=false`，不启动/下载/安装 SPSS、不读写用户数据/语法/输出/配置、原生文件未验。

## 未验

真实 IBM SPSS Statistics 桌面软件、原生 `.sav/.zsav/.spv` 读写/输出查看器、交叉表检验（I04）、回归（I05）、语法生成/重放（I06）、权重/分组/重复测量（I07）、SAV/ZSAV/输出格式交换（I08）、加权/分位数/置信区间/标准误/偏度峰度、GUI/输入法/录屏、Windows/Linux、并发/性能门槛；本卡未下载/安装/启动任何 GUI/SPSS，未读取/修改用户真实数据/语法/输出/配置。
