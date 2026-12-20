# MAC-APP-01 — V2.5 macOS 工作站交付记录

日期：2026-12-19　　执行目录：`/Users/fengtong/Documents/实验档案项目开发`

## 结果

已在原目录新增本地 Swift/AppKit/WKWebView 宿主、Python JSON Lines 后台组合入口、V2.5 页面接线和无头集成验收，并生成 [`实验档案工作站.app`](../../../../构建/mac-app/实验档案工作站.app)。离线构建、严格签名核验、真实 Python 子进程工作流、ImageJ1 PNG/TIFF 测量、XLSX/DOCX/文献会话、外部修改保护和进程清理均通过。没有启动 `.app`、弹出系统面板或打开浏览器。

## 后续补丁复核（task_477d578d2bdc）

改前证据在 [`02-before-patch.json`](02-before-patch.json)，同时保留了上一包的旧页面脚本 [`02-before-app.js`](02-before-app.js)。Node 在旧脚本中复现：无项目启动显示欢迎页但产生 1 个错误 Toast；论文场景 `stats.view` 调用数为 0；数据场景切到 WB 不读取 `grid.view(role=wb)`，WB 展示实验组表，测量后 `state.grid` 被灰度表替换。修复后的 Node 路径还验证空灰度表清空 WB 视图，跨项目后返回数据场景加载目标项目实验表。

补丁仅改 `hosts/mac/web/app.js`、`hosts/mac/HostApp.swift`、新增 `hosts/mac/JSONLineReader.swift`，以及必要的 `tests/mac_app/`/本 evidence；`runtime/` 与之前 362 个保护文件均未改。纸面场景现在请求统计；冷启动用原始 `request("project.summary")` 静默探测 `project_not_open` 并显示欢迎页，其他异常仍显示；WB 使用独立 `state.wbGrid`，每次进 WB 拉 `grid.view({role:"wb"})`，测量只更新 WB 表，切项目清空两种表状态。

Swift `PythonBridge` 已改用共享 `JSONLineReader`：16 KiB `Darwin.read` 增量读取、LF 分帧保留余量、增量扫描、32 MiB 单行上限、空 EOF/半行 EOF 错误、创建新 bridge 时清空缓冲。独立无窗口 Pipe harness 用实际 reader 验证短帧、粘包、跨块、空行、EOF、正好 32 MiB、超限、reset。

同一条件的最终性能对照见 `01-run-tests.json`：1 MiB LF 终止 JSON 行，写端每块 64 KiB，本机 macOS pipe；逐字节旧循环为 **1,048,577 次 read / 1,693.71 ms**，分块 reader 为 **65 次 read / 7.46 ms**，增量扫描 1,048,577 字节。短帧写入端保持 pipe 打开时约 0.15 ms 返回，说明不会等待填满 16 KiB 缓冲块；耗时是单次本机测量，read 次数是本次条件下实测值。

| 复核命令 | 退出码 | 数量/结果 |
|---|---:|---|
| `python3 tests/mac_app/run_tests.py` | 0 | 472 项 Python require 断言；Node 4 项旧问题复现、修复路径和空 WB 表切换；Swift 无窗 pipe harness 全通过。 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | 最终 `.app` 严格签名核验通过。 |
| `python3 tools/arch/check_deps.py` | 0 | `RESULT: ARCH CHECK PASS`，违规 0。 |
| `node --check hosts/mac/web/app.js` | 0 | 当前 UI 脚本语法通过；打包 runner 另对 Node bridge harness 和页面内联脚本检查。 |
| `python3 docs/workstation/check.py` | 0 | `OK 47 tasks, 104 cases, current WIN-01`。 |

差异文件：`hosts/mac/web/app.js`、`hosts/mac/HostApp.swift`、`hosts/mac/JSONLineReader.swift`、`hosts/mac/build-app.sh`、`tests/mac_app/run_tests.py`、`tests/mac_app/node_ui_harness.js`、`tests/mac_app/line_reader_harness.swift`、`docs/workstation/evidence/MAC-APP-01/02-before-app.js`、`02-before-patch.json`、更新后的 `01-run-tests.json/.txt` 和本 README；另重建指定 `.app`。无任务范围外文件变更。

## 实施前状态与边界

- 实际根目录为 `/Users/fengtong/Documents/实验档案项目开发`，HEAD 为 `c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0`，分支 `main` 当时落后 `origin/main` 两个提交。初始工作区已有 `mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift` 修改，以及 `adapters/`、`contracts/`、`core/`、`editors/`、`hosts/`、`tests/` 等未跟踪既有目录；完整快照见 [`00-preflight.json`](00-preflight.json)。
- 在首次新增前记录的 362 个保护文件（包括 `core/`、`editors/`、`adapters/`、`contracts/`、`workers/`、`shell/`、`hosts/fileio/`、`demo/s1..s3/`、原 `tests/` 和 `mac/`）最终散列全部匹配，缺失 0。外部正式 UI 路径只读；其 `UI-PROPOSAL-V2.5.md`、`DESIGN-SPEC-V2.5.md`、`design-tokens.json` 的副本与原件逐字节相同，SHA-256 分别为 `f1b355e0…`、`47558347…`、`7df2ec4f…`。`app.html` 先复制到 `hosts/mac/web/`，再仅在复制件中接入本地界面逻辑。
- 初始确认 `runtime/`、`hosts/mac/`、`tests/mac_app/`、本 evidence 目录和指定 `.app` 均不存在；既有工作未挪动。构建和集成测试只在上述允许范围新增文件及指定构建产物。

## 新增内容

- `runtime/mac_bridge.py`、`runtime/__init__.py`：单项目/会话组合入口，负责安全路径、项目文件索引、真实格式加载、编辑器会话、结果联动和三步归档。
- `hosts/mac/HostApp.swift`：AppKit 菜单、NSOpenPanel、WKWebView、本机 Python 子进程、主帧消息校验、双向 RPC、窗口关闭和 Java/Python 清理。
- `hosts/mac/build-app.sh`：离线构建脚本，默认输出指定 `.app`，并支持第一个参数指定输出位置。脚本只允许替换带本工单 provenance 的既有候选。
- `hosts/mac/web/`：V2.5 页面、脚本、样式、设计规范和 tokens 副本。界面中的工作簿、图像、统计、论文和文献内容从后台会话读取；已去掉 V2.5 原稿中的硬编码科研样本与模拟运算。
- `tests/mac_app/run_tests.py`：打包桥无头 JSON-RPC 集成测试、原件冲突/恢复测试、Node/CSS/架构/基线检查。
- `01-run-tests.json`、`01-run-tests.txt`：命令结果、RPC 实测值、签名和回退场景摘要。

## 架构与数据边界

Swift 宿主只承载 AppKit、WebKit、Foundation、CryptoKit 能力；唯一 Python 后台入口为包内 `AppRuntime/runtime/mac_bridge.py`。RPC 经 stdin/stdout 逐行 UTF-8 JSON 传输，每条请求含 `id`、`method`、`params`，每条响应回传相同 `id` 及 `ok`、`result`、`error`；错误日志走 stderr，不监听网络端口。WKWebView 仅接受主帧消息，网页只能加载包内 `Web/` 文件；打开项目的绝对路径只能由原生 NSOpenPanel 提供，Python 文件访问再限定在该目录内并拒绝符号链接和路径逃逸，测试已实际提交 `../outside.xlsx` 并收到 `permission_denied`。项目文件被当作数据读取，不会执行其中代码。

| 后台模块 | 工作站用途 |
|---|---|
| `core/project` | 在项目隐藏侧车中记录文件 locator、SHA-256 和会话；原件写入门保持关闭。 |
| `editors/grid` + `adapters/grid_formats` | 读取真实 XLSX、保持文本编号、编辑会话和独立撤销栈、生成灰度记录工作簿。 |
| `editors/prism` + `workers/stats` | 从实验组/对照组工作簿实际单元格重算双样本 t 检验、Welch df、均值/SD 和 P 值。 |
| `adapters/imagej` + `editors/image` | 按包内 ImageJ 1.54p/JRE 21 无头读取 PNG/TIFF、ROI 测量并传回像素均值/积分密度。 |
| `editors/document` + `core/links` | 动态字段跟随统计版本；冻结字段保持固定，显式升级时生成新快照。 |
| `editors/references` + `CitationPort` | RIS/BibTeX 导入、重复检查、可撤销合并、附件存在性及正文引文/样式/书目更新。 |
| `hosts/fileio` | 草稿和确认版写入项目侧车；第三步用一次 `commit_batch` 先校验全部原件指纹，再备份并原子替换，避免批次部分写入。 |

示例项目每次创建到新目录，不覆盖同名项目。应用包内自带上述 Python 模块、ImageJ JRE、JAR 与 helper class，子进程从 `Bundle.main.resourceURL` 定位资源，不读取 Finder 启动 cwd。运行测试时从无关临时 cwd 直接启动包内 bridge 成功。

## 构建与验证

依赖均来自本机：`/usr/bin/swiftc` Apple Swift 6.4、`/usr/bin/python3` 3.9.6、`构建/imagej/jre-21`、`构建/imagej/ij-1.54p.jar` 和现有 `ImageJHelper.class`。未联网、未安装依赖、未启动 GUI。

| 命令 | 退出码 | 实测 |
|---|---:|---|
| `hosts/mac/build-app.sh 构建/mac-app/实验档案工作站.app`（由测试 runner 调用） | 0 | 生成 arm64 `.app`；包大小约 157 MiB。 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | 严格验证通过；当前为本机 ad-hoc 签名。 |
| 同一严格签名核验（打包 bridge 完整运行后） | 0 | Python 导入未改变包内已签资源。 |
| `python3 tests/mac_app/run_tests.py` | 0 | 构建并调用打包 Python bridge；完整 JSON-RPC 场景通过。 |
| `node --check hosts/mac/web/app.js` 及所有内联脚本 | 0 | JS 正常；页面有 0 个内联脚本块。 |
| `python3 tools/arch/check_deps.py` | 0 | `RESULT: ARCH CHECK PASS`，违规 0。 |
| `python3 docs/workstation/check.py` | 0 | `OK 47 tasks, 104 cases, current WIN-01`。 |

端到端实测：PNG 与真实 8-bit TIFF 合成图 ROI `(2,1,4,2)` 均由 ImageJ1 返回均值 `200.0`、积分密度 `1600.0`；结果经 GridSession 追加到 `gray_records.xlsx`。样本编号 `0007` 在加载、编辑、保存、重开后仍为文本。初始双样本 P 值 `0.02131164112875673`，实验组编辑后 `0.01613008990009254`，对照组编辑后 `0.01323559956368269`；Welch 分析返回 df `2.56`、P `0.03267194339994188`。动态文档字段跟随真实修改，冻结值在显式升级前不变。RIS/BibTeX DOI 重复合并可撤销；文献单独存为工作站侧车版本时，源 RIS/BibTeX 字节保持不变。

三步流程验证：步骤 1、2 前后所有测试源文件 SHA-256 均不变；步骤 3 批量自动备份并替换成功，重开可读。随后外部修改一个 XLSX，第三步返回 `fingerprint_mismatch`，另一目标仍保持原散列（部分写入 0）；另存安全副本和放弃草稿重载均成功。测试关闭后 Python PID 退出，ImageJ Java helper PID 不存活。全部受保护基线 362/362 散列一致。

## 已知范围与未验

- V2.5 页面的 `[hidden] { display: none !important; }`、四阶段导航、轻引导收起、IME composition hooks、四路独立会话撤销入口和可收起 QA 面板均静态核验；真实中文输入法交互尚未验。
- 界面/后端支持的 XLSX 和 DOCX 是仓库公开适配器所声明的子集。遇到工作表样式、图形、宏、复杂字段或活动修订等不支持部件会报错/显示格式限制，不会假装完整保真；未用任意用户文件做测试。RIS/BibTeX 合并写入工作站内部版本侧车，不重写原始文献文件。
- DOCX 导出以文档适配器的可见文本格式保存；动态字段的链接/版本元数据由工作站侧车恢复。用外部 Word 打开时不能把侧车动态绑定当作 Word 原生字段。
- `ImageJSession` 将一条测量拆成工作簿各单元格编辑，WB 撤销需要按单元格逐次回退；完整行级单动作撤销没有现成公开 Grid API，本工单未改既有接口。
- `.app` 未双击或实际启动；NSOpenPanel 操作、开窗目视、点击体验、外部 Word/Excel 重开和 macOS Gatekeeper/公证状态均未验，留给主人按需实机验收。签名是本机 ad-hoc 签名，不是 Developer ID/公证签名。

## 回退与下一步

本工单新增路径在开始时均不存在。完整回退可删除 `runtime/`、`hosts/mac/`、`tests/mac_app/`、`docs/workstation/evidence/MAC-APP-01/` 和单个产物 `构建/mac-app/实验档案工作站.app`；不删除 `构建/mac-app/` 里的其他内容。之后由主人在本机双击并完成目视、NSOpenPanel 和中文 IME 操作验收。

本次没有修改 `docs/workstation/tasks.json`、`HANDOFF.md` 或 `STATUS.md`，因为工单限定只写本 evidence 目录，禁止触碰其余既有文件；最终无参数看板检查通过，当前看板任务仍是 WIN-01。
