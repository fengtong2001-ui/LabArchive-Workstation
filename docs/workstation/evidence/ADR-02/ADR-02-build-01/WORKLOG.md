# ADR-02-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：ADR-02 办公引擎比较（存在前置 REF-01、ADR-01 均 DONE；接手时 `current=ADR-02`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：只新增 `experiments/ADR-02/`、`docs/workstation/evidence/ADR-02/ADR-02-build-01/`，并按工单更新 `docs/workstation/tasks.json`、`HANDOFF.md`、`STATUS.md`（由 check.py --sync 重建）。临时依赖/测试工作目录均在仓库外 scratch；未改正式应用源码、夹具、旧证据、校验器、分支与索引；未提交、未推送、未发布、未删除仓库文件；未启动任何 GUI 窗口/应用。

## 1. 接手盘点（只读）

1. 读 `tasks.json` ADR-02 卡（scope「独立适配器样例与许可记录」、accept「两版样例比较选择、读写、回退、资源和准入条件；选定或明确有限降级」、resume「用相同的三件套夹具验证选择和重开」）、`PLAN.md` 第 03/05/06/08/09/11/12/14/15/20/21/28/29 节、REF-01 施工/验收证据与 ADR-01 决策/交接。
2. `docs/workstation/check.py` 接手前退出 0；分支 `main...origin/main [behind 2]`，工作副本既有修改 `mac/ArchiveApp.swift`、`mac/SpecialistFormats.swift` 与未跟踪 `AGENTS.md`、`docs/`、`experiments/`、`mac/DeskPrototype/`（均保持原样，未触碰）。
3. 环境：macOS 27.2.1 (26B131) arm64，Mac16,12，M4，16 GB；Python 3.9.6、Node v24.22.3、npm 11.19.1；无 LibreOffice/ONLYOFFICE/Univer、无 Docker/brew/Java 运行时；已装 WPS 12.1.25205（1.4 GB）、Numbers/Pages/Keynote 14.4，未启动。
4. 只读检查三件套 `fixtures/复制预览.{xlsx,docx,pptx}`：SHA-256 与内容清单见 04；xlsx 13 部件/A2 文本 `0007`/B2 `=18+95`/1 图；docx 18 部件/3 段/1 图；pptx 41 部件/演示顺序 2 页（第乙页+2 图、第甲页）。
5. 网络只读元数据盘点（未下载大包）：Univer 开源 npm 版本 1.0.4（Apache-2.0）；Pro exchange-node 1.6.3 锁定树元数据 107 包/456.5 MiB/25 包商业许可（未安装）；LibreOffice 26.8.3 aarch64 dmg HTTP Content-Length 300,731,117 B（MPL-2.0）；ONLYOFFICE v10.0.0 arm dmg 324.4 MB（AGPL-3.0）；WPS/iWork 已装 GUI 专有。
6. 写 `experiments/ADR-02/00-CANDIDATES.md` 与 `spec/adr02-spec-v1.md`（比较方案、准入、退出策略与断言口径）。

## 2. 实现（独立适配器样例与测试）

- 路线 A（`experiments/ADR-02/adapters/univer-headless/`）：`package.json`/`package-lock.json` 锁定 `@univerjs/presets@1.0.4`、`@univerjs/preset-sheets-node-core@1.0.4`、`@univerjs/preset-docs-node-core@1.0.4`（81 包）；`adapter.mjs` 实现内存 Sheets 会话（选择/读值/读公式/改写/undo/redo/保存与重开快照）、原生 OOXML 打开明确返回 `unsupported_format`（说明无开源交换包且 Pro 为商业许可）、Docs/Slides 能力探测；`test_adapter.mjs` 验证同一夹具 SHA、原生 I/O 阻塞、Sheets 断言、Docs 报错与 Slides 缺失（16 断言）。
- 路线 B（`experiments/ADR-02/adapters/ooxml-python/`）：`adapter.py` 实现 `DocumentSession`（打开副本记录 SHA-256、按定位符选择/读取、草稿改写、`prepare()` 同目录候选+独立回读+ZIP 部件比对、`commit()` 备份+原子 `os.replace`+幂等键、`undo()` 备份恢复+重新加载）；`test_adapter.py` 对三格式做选择/读写/无效定位符/草稿/候选/提交/新会话重开/undo 逐字节还原/重复 undo `no_revision`/外部改写 `fingerprint_mismatch` 共 46 断言；`requirements.txt` + `requirements.lock.txt` 固定版本。
- 工具：`tools/adr02_verify.py`（全新 workdir/out-dir 安装依赖→sandbox-exec deny network* 下跑两路线→夹具/许可/资源审计→脱敏写入）、`tools/adr02_license_scan.py`、`tools/adr02_fixture_manifest.py`。

## 3. 首轮失败与修正（保留原文证据，未放宽断言）

1. 路线 B 首轮 `pass=45 fail=1`（`07-ooxml-python-first-run-failure.txt`）：`D4_prepare_parts` 报 `added=["word/footer1.xml","word/header1.xml"]`、`changed=["[Content_Types].xml","word/_rels/document.xml.rels","word/document.xml"]`。根因：`adapter.describe()` 读取 `section.header.paragraphs`/`footer.paragraphs` 导致 python-docx 在保存时物化缺失页眉页脚部件。修正仅改适配器读取路径，不再解引用 header/footer；测试保留「docx 仅 word/document.xml 变化、无增删部件」的严格部件断言。另修正自写测试资源字段把 KB 写入 `max_rss_mb` 的命名问题。
2. 路线 A 首轮 `pass=14 fail=2`（`05-univer-first-run-failure.txt`）：`A6_undo`/`A6_redo` 失败，因 facade 级 `univerAPI.undo()/redo()` 返回 false；工作簿级 `wb.undo()/wb.redo()` 可正确恢复/重做。修正仅改适配器改用工作簿级接口；另把 check 详情对象改为 JSON 文本输出。未修改任何 Univer 包。
3. 另有早期探索脚本因非法坐标 `样例!A` 使 openpyxl 抛 TypeError，已在适配器 `_bounds` 校验后返回 `invalid_selector`（正式测试 X2 覆盖）。

## 4. 最终干净验收（全新 workdir/out-dir，证据文件已复制入本目录）

命令：`python3 experiments/ADR-02/tools/adr02_verify.py --workdir <fresh>/work --out-dir <fresh>/out`，退出 0。

- 沙箱断网探针：`sandbox-exec -p '(version 1)(allow default)(deny network*)' node -e fetch(...)` → `CONNECT_BLOCKED ENOTFOUND`（rc=1）；两路线测试均在同一沙箱内运行并 exit 0（测试阶段不联网）。
- 路线 A：`npm ci --ignore-scripts --no-audit --no-fund` exit 0（热缓存 0.95 s；首次冷安装探索阶段约 13.3 s）；测试 `pass=16 fail=0`，墙钟 279.0 ms，RSS 155.41 MiB；`node_modules` 文件 103.73 MiB（du 128,172 KiB），81 包，许可 32 Apache-2.0/29 MIT/10 BSD-3/9 ISC/1 0BSD；原生三件套 OOXML 打开均 `unsupported_format`（Pro exchange 商业许可，未安装）。
- 路线 B：venv + `pip install -r requirements.lock.txt` exit 0（4.90 s，联网安装）；测试 `pass=46 fail=0`，墙钟 277.8 ms，RSS 88.53 MiB；venv 文件 44.27 MiB（du 48,304 KiB），10 分发（8 运行锁包），许可 MIT/BSD-2/BSD-3/MIT-CMU/PSF-2.0（setuptools 元数据 UNKNOWN 但 classifier MIT）。
- 三格式部件差异（无删除/无新增）：xlsx 13→13（改 3：docProps/core.xml、xl/drawings/drawing1.xml、xl/worksheets/sheet1.xml）；docx 18→18（改 1：word/document.xml）；pptx 41→41（改 5：presentation.xml.rels、slide1.xml.rels、slide2.xml.rels、slide1.xml、slide2.xml）。
- 三格式 undo 后目标文件 SHA-256 均逐字节等于原始夹具 SHA-256；外部改写冲突均拒绝且不覆盖；无效定位符零写入。
- 未启动任何 GUI；未下载/安装 LibreOffice、ONLYOFFICE 或任何 >500MB 依赖；未触碰 WPS/iWork（仅静态检查存在与体积）。

## 5. 决策与任务状态

- 决策记录 `experiments/ADR-02/ADR-02-DECISION.md`：**建议（明确有限降级）——选定路线 B 轻量 OOXML 适配器；不选 Univer 开源为三件套引擎；LibreOffice headless 待批准后补测作为完整引擎升级/对照；ONLYOFFICE 待批准+法务；WPS/iWork 排除。** 不宣称完整还原/发布放行。
- `tasks.json`：ADR-02 由 TODO 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 ADR-02-build-01，2026-12-16）」），登记 evidence；不置 DONE；`current` 保持 ADR-02（REVIEW 仍为可推进/待复核项），不虚报完成。
- 追加 HANDOFF 条目；运行 `check.py --sync` 与无参数 `check.py`、`--baseline` 均退出 0（见 12-final-check.txt）。

## 6. 失败与未验 / 解除条件

- 未验：LibreOffice/ONLYOFFICE 未下载/未安装/未运行（需主人/肥鱼批准 >500MB 并做法务/来源确认）；Univer Pro 未安装未运行（商业许可）；WPS/iWork 未启动（GUI 硬边界）；路线 B 无排版/分页渲染、WYSIWYG、中文输入法、图表/母版/批注/修订/宏、公式计算；xlsx 保存丢公式缓存值；真实 Microsoft Office/WPS 重开、Windows、规划第 27 节性能门槛未验。
- 首轮失败均为本卡自写适配器/测试问题并已记录、修复、复跑通过；未修改应用源码或既有断言。
- 解除条件：若复核要求完整排版引擎，需批准 LibreOffice 下载/安装后在独立证据卡补测；若独立复核发现证据/断言问题，退回 ACTIVE 修正。

## 7. 下一步第一个动作与回滚

- 下一步：复核者按 `experiments/ADR-02/README.md` 在全新目录重跑 `adr02_verify.py`，核对 16/0、46/0、沙箱断网、许可/体积/RSS/部件差异与边界；签署复核意见；主人/肥鱼决定是否批准 LibreOffice 升级补测。
- 回退：删除新增 `experiments/ADR-02/` 与 `docs/workstation/evidence/ADR-02/ADR-02-build-01/`；把 `tasks.json` 中 ADR-02 恢复 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加；运行 `python3 docs/workstation/check.py --sync` 与无参数检查。既有应用/旧证据/夹具未改，无需其他还原；临时 working 目录在仓库外可保留/由主人决定清理。
