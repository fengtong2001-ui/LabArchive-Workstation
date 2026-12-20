# tools/arch/ — ARCH-01 依赖方向检查与边界规则

仅使用 Python 3.9 标准库。对新建工作台目录按规划第 06/12 节建立**导入白名单 + 循环检查**；旧版目录只作为显式例外列举，不搬动旧文件，不修改任何被测模块。

## 文件

| 文件 | 作用 |
|---|---|
| `arch-rules.json` | 可审阅规则配置：扫描根、层级导入白名单、标准库白名单、禁止外部模块、违规码说明、旧代码例外清单（路径/原因/责任/退出计划）。 |
| `check_deps.py` | 检查器：解析 Python AST 的 import（含相对导入解析）与 JS/TS 静态 import/export 语句，构建文件级导入图，校验分层白名单、编辑器互引、核心跨域、旧版导入、外部/标准库白名单与循环；输出文本与可选 JSON 报告。 |
| `README.md` | 本说明。 |

## 运行

```sh
# 在仓库根检查当前工作台（不写文件；退出码 0=通过，1=发现违规，2=配置/用法错误）
python3 tools/arch/check_deps.py
# 指定其他根或保存结构化报告（负测/证据用）
python3 tools/arch/check_deps.py --root <dir> --config tools/arch/arch-rules.json --json-out <report.json>
```

## 扫描范围与分层白名单（PLAN 第 06 节）

扫描根：`contracts/`、`core/`、`shell/`、`hosts/`、`editors/`、`adapters/`、`workers/`、`tests/`（不存在的根在报告中列为 `absentRoots`，规则仍预置，新增目录立即受检）。

| 层 | 允许的第一方导入 | 允许的标准库 | 禁止/说明 |
|---|---|---|---|
| `contracts/` | 仅 `contracts` 内部 | `__future__, collections, dataclasses, enum, hashlib, json, re, typing` | 禁止 UI/数据库/平台对象与其他层；只做版本化数据结构与错误码。 |
| `core/<domain>/` | `contracts`、`$self`（同一领域，如 `core.project` 自身） | 全局标准库白名单 | 禁止导入 `shell/hosts/editors/adapters/workers/tests` 与旧版代码；`core/<a>` 导入 `core/<b>` 报 `CORE_DOMAIN_IMPORT`。 |
| `editors/<id>/` | `contracts`、`$self`（本编辑器） | 全局标准库白名单 | 任何 `editors/<a>` → `editors/<b>`（含 `editors` 根包或其他编辑器）报 `EDITOR_CROSS_IMPORT`；不得导入 core/shell/hosts 等。 |
| `shell/` | `shell` 内部、`contracts` | `__future__, collections, dataclasses, enum, functools, itertools, math, typing` | 禁止导入 `hosts/core/editors/adapters/workers` 及文件系统/序列化标准库（如 `os`/`pathlib` 报 `STDLIB_NOT_WHITELISTED`）。 |
| `hosts/<host>/` | `hosts` 内部、`shell`、`contracts` | 全局标准库白名单 | 禁止反向依赖 `core/editors/adapters/workers`。 |
| `adapters/<engine>/` | `contracts`、`$self` | 全局标准库白名单 | 禁止其他适配器与业务层。 |
| `workers/<domain>/` | `contracts`、`$self` | 全局标准库白名单 | 禁止 UI/宿主/适配器。 |
| `tests/` | `contracts/core/shell/hosts/editors/adapters/workers/tests` | 全局标准库白名单 | 允许测试导入各工作台层与测试辅助模块；禁止导入旧版目录与未知外部包。 |

- 全局标准库白名单见 `arch-rules.json` 的 `stdlibWhitelist`；`allowedExternal` 当前为空（任何第三方包导入报 `EXTERNAL_NOT_WHITELISTED`），`forbiddenExternal` 列出 GUI/网络/数据库/办公引擎（报 `EXTERNAL_FORBIDDEN`）。
- 相对导入（Python `from . import x` / `from ..pkg import y`）按文件所在包解析为目标文件；JS/TS 相对导入解析 `.ts/.tsx/.js/...` 与 `index.*`。未解析的相对/第一方导入报 `UNRESOLVED_IMPORT`。
- 循环检查：把扫描根内解析出的所有 Python/TS 文件作为节点、导入关系作为有向边，用强连通分量找环并输出一条**具体循环路径**（`IMPORT_CYCLE`，含 `cycle` 文件列表与消息 `a -> b -> a`）。

## 违规码

`LAYER_NOT_WHITELISTED`、`EDITOR_CROSS_IMPORT`、`CORE_DOMAIN_IMPORT`、`LEGACY_IMPORT`、`IMPORT_CYCLE`、`STDLIB_NOT_WHITELISTED`、`EXTERNAL_FORBIDDEN`、`EXTERNAL_NOT_WHITELISTED`、`UNRESOLVED_IMPORT`、`PARSE_ERROR`（说明见 `arch-rules.json` 的 `violations`）。报告字段：`code/file/line/target/import/message/cycle`，排序确定。

## 旧代码例外（列举，不按新层白名单检查）

| 路径 | 现状 | 原因 | 责任/退出计划 |
|---|---|---|---|
| `mac/` | 既有 macOS Swift/AppKit 应用 + DeskPrototype | 旧版单目录混合宿主/界面/存储，BASE-01 基线 | 新宿主替换完成后随旧版退役评估（M5/M6、WIN-01/REL-01），不一次性搬迁 |
| `win/` | 旧版 .NET/WinUI 源码与测试 | 既有 Windows 实现，未实机验证 | 随旧版 Windows 退役评估（WIN-01/REL-01） |
| `qa/` | 旧版构建/复验脚本与 Swift/Java 测试辅助 | 旧应用工程工具 | 由 QA-01 接入新工作台检查后逐步替换，不搬旧文件 |
| `experiments/` | ADR-01 / ADR-02 独立试验与证据脚本 | 一次性研究代码，不属于正式分层 | 保留研究证据、不纳入正式构建 |

报告每次列出所有旧代码例外的路径、是否存在、文件数、Python 文件数、原因、责任与计划；新工作台代码导入这些目录（`mac/win/qa/experiments`）会报 `LEGACY_IMPORT`。

## 边界与限制

- 规则只检查**目录与导入关系**，不判断科学结论、运行行为或视觉质量；不运行应用/测试（QA-01 接入 CI 时再扩展）。
- 当前以 Python AST 与 JS/TS 静态 import 为主；动态 `importlib`/`eval`/`getattr(__import__)` 不会被静态解析（需代码审查或后续规则扩展）。
- `contracts/` 含 JSON/示例等非代码文件，计入 `layerFileCounts` 与扫描文件数；仅 `.py/.ts/.js` 解析导入。
- 本卡不修改 `contracts/`、`core/project/`、`core/links/`、`shell/`、`hosts/`、正式应用、旧证据、分支与索引；旧代码不搬迁。
