# ADR-02-build-01 证据入口

工单：ADR-02 办公引擎比较（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：建议（明确有限降级）——REVIEW，待独立复核；非 DONE、非产品放行。
决策记录：`experiments/ADR-02/ADR-02-DECISION.md`；候选盘点：`experiments/ADR-02/00-CANDIDATES.md`；规格：`experiments/ADR-02/spec/adr02-spec-v1.md`；复验命令：`experiments/ADR-02/README.md`。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 修改前分支/HEAD/工作副本状态、check.py 输出、夹具与文档原始散列、磁盘/内存/工具版本 |
| `01-env-inventory.txt` | macOS/硬件/工具/已装应用存在性与缺失项（无 GUI 启动） |
| `02-candidate-inventory.tsv` | 9 个候选的安装状态、版本、来源、许可、体积、无头状态、准入与证据 |
| `03-resource-needs.txt` | 已执行两路线资源占用与待批准候选（LibreOffice/ONLYOFFICE/Pro）大小、来源、许可 |
| `04-fixtures-hashes.txt` / `04-fixture-manifest.json` | 同一三件套夹具的 SHA-256 与独立回读对象清单 |
| `05-univer-first-run-failure.txt` | 路线 A 首轮失败（facade undo/redo 返回 false 与详情格式化）原始记录 |
| `05-univer-install.log` / `05-univer-headless-run.txt` / `05-univer-run.json` | 路线 A 干净锁定安装、断网沙箱测试输出（16 PASS / 0 FAIL）与资源/能力 JSON |
| `06-univer-license-audit.txt` / `.json` | 路线 A 81 个 npm 包许可与字节分布（全宽松） |
| `06-univer-pro-registry-audit.txt` | Pro exchange-node 仅元数据审计（未安装）：107 包/456.5 MiB/25 包商业许可 |
| `07-ooxml-python-first-run-failure.txt` | 路线 B 首轮失败（python-docx 访问 header/footer 物化部件；RSS 字段命名）原始记录 |
| `07-ooxml-python-install.log` / `07-ooxml-python-run.txt` / `07-ooxml-python-run.json` | 路线 B 干净锁文件安装、断网沙箱测试输出（46 PASS / 0 FAIL）、部件差异、限制与资源 JSON |
| `08-ooxml-license-audit.txt` / `.json` | 路线 B Python 分发许可与版本清单 |
| `09-capability-matrix.tsv` | 路线 × 格式 × 维度（选择/读写/提交/回退/重开/资源/许可）长表与未测/排除候选 |
| `10-resource-measurements.json` | 安装耗时、体积、RSS、步骤耗时、沙箱断网探针与两路线汇总 |
| `11-comparison-summary.md` | 一页比较摘要与结论 |
| `12-final-check.txt` | 收尾校验：check.py --sync/无参数/--baseline、git status、证据清单与脱敏检查 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 复验方法

在仓库根用全新临时目录运行：

```sh
TMPBASE=$(mktemp -d)
python3 experiments/ADR-02/tools/adr02_verify.py --workdir "$TMPBASE/work" --out-dir "$TMPBASE/out"
```

预期 `ok=true`、路线 A `16/0`、路线 B `46/0`、`sandbox_blocked=true`、退出 0；`out/` 会重新生成上述对应编号文件（不覆盖本目录）。复核时请另行核对许可数值、体积/RSS、部件差异、首轮失败原因与边界（未启动 GUI、未下载 >500MB、未改正式源码/旧证据/夹具）。

## 未验 / 待批准

LibreOffice 与 ONLYOFFICE 未下载未测试；路线 B 无排版/渲染/输入法/公式重算；性能为单次冒烟非第 27 节门槛；真实 Office/WPS 重开与 Windows 未验。
