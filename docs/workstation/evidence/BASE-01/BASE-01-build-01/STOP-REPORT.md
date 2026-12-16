# BASE-01-build-01　中止报告（权限阻塞）

- 工单：BASE-01-build-01
- 任务：BASE-01 恢复源码基线
- 角色：施工员（CodeBuddy M4 xhigh，负责人标识 da2c68a4-a9df-426f-bc41-cf61e03da6a0）
- 日期：2026-12-15
- 结论：无法开展施工，停在只读前置核对之后，未产生任何快照、清单或构建产物
- 路由：ROUTE=STOP

## 1. 最小阻碍（原文摘要）

本会话的命令执行工具（Bash）被权限策略拒绝，错误原文摘要：

> Permission to use Bash has been denied because this tool requires approval but permission prompts are not available in non-interactive mode.

两次不同命令（`git status --short --branch` 与目录列举）均返回同一拒绝，说明是工具级整体拒绝，不是单条命令被拦。

本卡第 1–4 步全部依赖命令执行，以下均无法进行：

- `python3 docs/workstation/check.py` 与 `--baseline`（前置校验与立项日清单比对）
- `git status --short --branch`、`git rev-parse HEAD`、索引内容快照
- 快照前清单的分支/HEAD/索引/已跟踪与未跟踪判定
- 显式白名单收集与独立归档（tar/zip）、SHA-256 清单与快照整体哈希
- 空目录恢复、逐文件散列与权限位比对
- `--check-layout`、Classic 独立构建与签名/版本核对、Room `--qa` 构建
- .NET 可移植核心离线复跑
- 结束时原树未变化的复核

因此没有实测值、退出码、失败原文可记录。**未伪造任何结果，未改校验器，未降级门槛，未跳过失败。**

## 2. 本次已完成的独立部分（仅只读）

全部通过文件读取与路径匹配完成，未打开任何用户实验、凭据或个人配置。

已读文档（相对仓库根）：

- `AGENTS.md`
- `docs/workstation/STATUS.md`
- `docs/workstation/HANDOFF.md`
- `docs/workstation/PLAN.md` 第 01、02、06–12、13、14、29、30、31、32、33、34 节
- `docs/workstation/TEMPLATES.md`
- `docs/workstation/tasks.json`
- `docs/workstation/check.py`
- `docs/workstation/evidence/README.md`
- `docs/workstation/evidence/baseline.json`
- `docs/workstation/evidence/mac.txt`
- `docs/workstation/evidence/room.txt`
- `docs/workstation/evidence/dotnet.txt`

立项日证据已核对的事实（引自证据原文，非本次实测）：

- `evidence/README.md`：立项日环境 macOS 27.2.1 arm64、Swift 6.4、.NET SDK 8.0.428，Git main / c0ee3e8，另有两处本地 Swift 变更与 29 个未跟踪原型文件。
- `evidence/mac.txt`：`layout=0`、`build=0`，两条自检 `folder=2`、`preview=2`，失败原文为“无法协调原文件的写入，未覆盖”与“剪贴板未保留原始 PNG 字节”。
- `evidence/room.txt`：`qa-build=0`。
- `evidence/dotnet.txt`：单项目离线重跑，失败 0、通过 55、跳过 0、总计 55，`status=0`，未覆盖 WinUI。
- `evidence/baseline.json`：共 122 条路径散列，覆盖 `.github`、`fixtures`、`mac`、`qa`、`win`。

工作副本目录清单与 `baseline.json` 键集合的**数量**对照（仅路径匹配工具列出的可见文件，**不含散列、权限位、跟踪状态、隐藏文件**）：

| 目录 | 磁盘可见文件数 | baseline.json 对应条目数 |
|---|---|---|
| `mac/`（含 `mac/DeskPrototype/`） | 60 | 60 |
| `qa/` | 25 | 25 |
| `fixtures/` | 3 | 3 |
| `win/` | 33 | 33 |
| `.github/` | 1 | 1 |
| 合计 | 122 | 122 |

`mac/` 下可见 Swift 源文件：顶层 `mac/*.swift` 22 个（与 `mac.txt` 中“22 Swift sources”一致），`mac/DeskPrototype/` 下 7 个（`App.swift`、`Verification.swift`、`Room/` 下 `App.swift`、`Check.swift`、`Files.swift`、`Notebook.swift`、`Prism.swift`）。

**该对照只是数量层面的必要条件，不构成散列一致、权限一致或清单无差异的结论。** 第 3 步要求的 SHA-256、可执行位、符号链接、路径穿越与密钥审查全部未执行。

`构建/工作站-M0/` 目录当前不存在（未创建）。

## 3. 未测范围

- 看板校验、`--baseline` 清单比对结果
- 分支、HEAD、索引内容与快照前清单
- 已跟踪/未跟踪判定（含两处 Swift 改动与 29 个未跟踪原型文件的实际归属）
- 独立快照、SHA-256 清单、快照整体哈希、恢复说明
- 空目录恢复比对、缺失与多余项、权限位
- `--check-layout`、Classic 构建、签名方式与版本、Room `--qa` 构建
- .NET 可移植核心复跑的通过/失败/跳过总数
- 原树未变化的复核
- 篡改/缺件临时副本的检出负测

## 4. 解除方法

需要为执行本卡的会话开放命令执行权限，二选一：

1. 以 `codebuddy -p -y "<本工单>"` 或 `codebuddy -p --permission-mode bypassPermissions "<本工单>"` 重新运行；
2. 在设置中把 `Bash` 加入 `permissions.allow`。

解除后无需改变任何前置条件，直接从下方第 5 节第一条命令开始。

## 5. 复验入口（解除后按序执行，均从仓库根）

前置：只读源码；不得用 `git archive HEAD` 充当全量工作副本；不得覆盖已有产物、切换或重置分支、改索引、提交、推送。

```sh
python3 docs/workstation/check.py
python3 docs/workstation/check.py --baseline
git status --short --branch
git rev-parse HEAD
git ls-files -s
```

快照与复建（`构建/工作站-M0/BASE-01/` 下新建版本子目录，显式白名单收集 `mac`、`qa`、`fixtures`、`win`、`.github` 与构建说明及必要资源，排除 `.git`、构建输出、`bin`、`obj`、依赖缓存）：

```sh
tmp=$(mktemp -d)
python3 qa/build-mac-candidate.py --check-layout
python3 qa/build-mac-candidate.py --output "$tmp/Classic.app"
app="$tmp/Classic.app/Contents/MacOS/LabArchive"
"$app" --folder-self-test
"$app" --preview-copy-self-test "$PWD/fixtures"
DESK_QA_DIRECTORY="$tmp/room" bash mac/DeskPrototype/Room/build.sh --qa
(cd win && dotnet test tests/LabArchive.Core.Tests/LabArchive.Core.Tests.csproj --no-restore --nologo -m:1 -p:UseSharedCompilation=false -nodeReuse:false)
```

记录要求：每个命令记录精确命令、工具链版本、实测输出、退出码；两条 Mac 自检的已知失败保留给 MAC-01/MAC-02，不得为通过修改断言；不得假报 WinUI。

## 6. 回退与清理范围

- 本次未修改任何源码、原型、夹具、构建产物、`tasks.json`、`HANDOFF.md`、`STATUS.md` 与校验器。
- 本次唯一新增为本报告文件，位于本卡授权的证据目录，未覆盖任何已有产物。
- 无需回退；删除本报告即可完全恢复本会话前的仓库状态（该删除应由用户或后续会话决定，本次不执行）。
- 未创建 `构建/工作站-M0/BASE-01/`，因此不存在需要保留或清理的快照。

## 7. 下一步

1. 开放命令执行权限后重跑本卡，从第 5 节第一条命令开始。
2. 本次未更新 `tasks.json` 的 `state`/`owner`，也未运行 `--sync`：看板 `STATUS.md` 由 `check.py` 生成，无法执行 `--sync` 时手改会造成看板与任务原表不一致，故保持原状（BASE-01 仍为 READY、current 仍为 BASE-01）。
3. 施工完成后按第 29 节置 REVIEW，由独立验收会话从同一快照恢复至另一空目录复验。
