# V0.4.3-EXPORT-FIX · 2026-12-23

## 变更与复验边界

主仓 main，构建 `构建/mac-app/实验档案工作站.app`，从 Info.plist 读取 0.4.3 / 34。未提交、推送或发布。原有工作区改动保留。首轮未改总测。后续获准更新总测脚本和本目录证据，任务原表和交接日志保持原状。

- `runtime/export_assets.py` 与 `runtime/prism_svg.py` 共用独占写入。固定 exports 目录描述符，拒绝软链，使用 O_WRONLY、O_CREAT、O_EXCL、O_NOFOLLOW 和 0600。并发重名递增，flush 后 fsync，仅忽略 fsync 的 EINVAL 或 ENOTSUP。写入异常按设备与 inode 核对后清理本次文件。直接创建期间其他读取者可能看到尚未完成的文件。
- 标题内连续点改为下划线，过滤路径分隔符，按 UTF-8 截取至多 160 字节后追加 DPI、重名序号及扩展名。SVG 保留原 savedPath，提供 path 别名和 relativePath。前端 revealExport 传项目内相对路径。
- `runtime/mac_bridge.py` 在写入前检查 exports。错误返回中文原因、detail 和 errno 符号，stderr 仅记录固定标记与 errno。app.js 和 prism.js 共用去重提示。对照备份确认 15 条工作台 prism 路由未改，未改信封或引擎。
- `hosts/mac/build-app.sh`、`hosts/mac/web/app.html` 更新版本及重建白名单。包由脚本本地临时签名，未做公证。

## 首轮专项与指定命令

在仓库根执行。未设置真实图、系统剪贴板测试或旧应用对比环境变量。仅用隔离合成夹具。下表数字为退出码。

| 命令 | 结果 |
|---|---|
| `PYTHONPATH=. python3 tests/mac_app/export_fix_checks.py` | 0，5 组通过 |
| `EDGE_SHOT_DIR=/tmp/labarchive-backup-pre-0.4.3/shots python3 tests/mac_app/run_tests.py` | 1，原脚本第 3420 行固定要求 0.4.2 / 33，构建后即停止。其自动写入的旧版两份报告已从备份恢复并用 cmp 核对 |
| `PYTHONPATH=. python3 tests/mac_app/imagej_v2_checks.py` | 0，ImageJ 1.54p |
| `PYTHONPATH=. python3 tests/mac_app/authoritative_checks.py` | 0 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 |
| `python3 tools/arch/check_deps.py` | 0，新增测试初次报 3 个依赖违规，改用 threading、已有 PNG 夹具和导出模块的 errno 后复查 0 违规 |
| `python3 docs/workstation/check.py --sync` 和 `python3 docs/workstation/check.py` | 各 0，52 tasks / 104 cases，WIN-01 不变 |
| `node --check` 分别检查 `hosts/mac/web/app.js`、`hosts/mac/web/prism.js`、`tests/mac_app/node_ui_harness.js`、`tests/mac_app/edge_headless_verify.js` | 各 0 |

专项实际用图表标题覆盖斜杠、连续点、空格、全角括号、长汉字和四字节 emoji。禁用 os.link 并断言未调用，三种格式均检查文件头、路径、旧内容及 -2/-3。24 线程写入各自内容，目标和目录软链均拒绝。普通文件冲突与 chmod 0555 目录分别返回 ENOTDIR、EACCES。注入 EACCES、EPERM、ENOSPC、EROFS、ENAMETOOLONG 验证消息、脱敏及清理，注入 EINVAL、ENOTSUP 验证 fsync 兼容。Node 执行提示与定位代码片段，模拟宿主调用。未实际打开 Finder、可见窗口或系统剪贴板，未连接实体网络盘，未用私有原图。

独立运行原脚本 check_baseline_unchanged 核对 362 项，改动和缺失均为 0。另按备份 SHA-256 检查两份指定 CSS、runtime/imagej_v2 内文件及 runtime/authoritative_stats.py，全部一致。

## 首轮补充回归

**原样总测 FAIL（1），补充总测 PARTIAL（2）。** 在备份目录创建 adjusted.py，仅更新旧任务标签、版本与构建号预期、报告目录及打印路径。第一次遇到上述架构违规，修复测试后又因临时报告不在仓库内，打印 relative_to(ROOT) 抛错。改为打印报告名后完整重跑。保留原有行为断言、时限和退出条件。临时副本在原脚本路径上下文执行，便于正确定位仓库。

```sh
unset MAC_APP_03_REAL_IMAGE LABARCHIVE_TEST_ISOLATED_PASTEBOARD MAC_APP_05A_PREVIOUS_APP
EDGE_SHOT_DIR=/tmp/labarchive-backup-pre-0.4.3/shots PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:tests/mac_app python3 -c 'from pathlib import Path; __file__="tests/mac_app/run_tests.py"; exec(compile(Path("/tmp/labarchive-backup-pre-0.4.3/adjusted.py").read_text(),__file__,"exec"))'
```

补充回归通过 6717 项 Python 断言、102 项无头 Edge 检查、42/42 热态门限。graph.render、graph.update_style、graph.export_svg 中位数分别为 2.816、2.769、2.362 ms，各限 60 ms。合成图限定与 NSPasteboard 跳过使结果为 PARTIAL。包内 3 个改动的 Python 文件及 app.html、app.js、prism.js 与源码逐字节相同，回归后严格签名仍通过。临时报告在备份目录 adjusted-evidence/，14 张合成场景截图在 shots/。

下方正式复验已替代临时副本作为本版总测依据。

## 首轮撤回

备份根为 `/tmp/labarchive-backup-pre-0.4.3/`。先比对当前文件与本次结果，保留后续修改。按相对路径恢复上述 7 个源码文件和原构建包，移出本次新增的 tests/mac_app/export_fix_checks.py 与本页，再核验签名和文档。无需迁移项目或删除用户导出文件。

## 2026-12-23 正式复验 · V0.4.3-EXPORT-FIX

**原生总测 PARTIAL（退出 2）**。主仓 main，macOS 27.2.1，Python 3.9.6。Orca worker-show 的 runtime 为 `gpt-6.3-astra / medium`。原生入口直接重建并验签 0.4.3 / 34，校验 Info.plist、任务及 UI 来源。成功与失败均写入本目录的 [JSON](01-run-tests.json) 和 [文本](01-run-tests.txt)。保留原有时限和退出规则。

```sh
unset MAC_APP_03_REAL_IMAGE LABARCHIVE_TEST_ISOLATED_PASTEBOARD MAC_APP_05A_PREVIOUS_APP
EDGE_SHOT_DIR=/tmp/v043-retest.yinOvmYj/shots PYTHONDONTWRITEBYTECODE=1 python3 tests/mac_app/run_tests.py
```

| 检查 | 退出码 | 本轮结果 |
|---|---:|---|
| 原生入口 | 2 | 构建 0，6718 项 Python 断言，102 项无头 Edge 检查，42/42 热态门限通过。保护清单 362 项，变化 0，缺失 0 |
| 入口调用 `tests/mac_app/export_fix_checks.py` | 0 | 5 组通过，详见 JSON 的 exportFix。子进程非零退出将使总测失败 |
| `python3 tools/arch/check_deps.py` | 0 | 独立运行及总测内均通过，违规 0 |
| `codesign --verify --strict 构建/mac-app/实验档案工作站.app` | 0 | 包内桥接调用前后及总测结束后独立验签均通过 |
| `python3 docs/workstation/check.py --sync` | 0 | 仅在临时 docs/workstation 副本运行，生成的 STATUS.md 与主仓 cmp 退出 0 |
| `python3 docs/workstation/check.py` | 0 | 主仓 52 任务、104 用例，当前 WIN-01 |

导出专项使用源码与临时合成项目，覆盖 SVG、PNG、PDF 文件头和重名保护、长标题、24 线程并发、软链、目录冲突、写入故障清理、脱敏及 Node 模拟定位。日志中的 ENOTDIR 和 EACCES 是预期错误场景。包内 Prism 桥接通过 105 项 Node 事件、53 项数值、38 项 XML 检查。graph.render、graph.update_style、graph.export_svg 热态中位数依次为 2.704、2.799、2.384 ms，门限各 60 ms。

仅合成图且跳过 NSPasteboard，故保留 PARTIAL。未做真实图、实体网络盘、Finder、可见 WKWebView、硬件输入法、旧包对照、外部 Prism 对拍、印刷版式及极端尾部分布复核。下一步在另获授权后补验真实图和隔离剪贴板，再单列实机验证。

施工前只读备份位于 `/tmp/v043-retest.yinOvmYj/`，两份文件均经 cmp 核对，目录内 shots 留存 14 张合成截图。撤回本轮时先核对后续修改，将 run_tests.py 和 README.md 分别恢复到 tests/mac_app 和本目录，移出本轮新增的两份 01-run-tests 报告。未修改保护清单、任务表或交接日志，未提交或推送。
