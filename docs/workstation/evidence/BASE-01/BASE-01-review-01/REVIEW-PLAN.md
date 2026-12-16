# BASE-01-review-01　独立验收判定标准（先于执行写入）

- 工单：BASE-01-review-01　角色：独立验收员
- 负责人：CodeBuddy M4 xhigh 67636ec5-c5e4-413b-ae50-f91d355a8bb5
- 日期：2026-12-15
- 说明：本文件在执行任何核验之前写入，固定本会话的判定口径。施工报告仅作定位线索，结论以本会话独立重算为准。
- 被验对象只读：不修改快照、施工证据、源码、任务原表历史条目与校验器。

## 0. 总体判定规则

1. 必过条件逐条判定，全部通过才置 DONE。
2. 「清单未解释差异为零」与「两套 Mac 构建必须通过」是硬门槛，任一不满足即 ROUTE=REWORK。
3. 环境缺口（无 Xcode、无 Windows 实机）单列，不计为本卡施工缺陷，但不得假报。
4. 已知历史失败（MAC-01/MAC-02 两条自检）属其他卡，本卡不复现也不得据此判通过或失败。
5. 出现数据安全风险或原件变化 → 立即停全部，ROUTE=STOP。

## 1. 断言与判定口径

| 编号 | 断言 | 判定方式（独立） | 必过 |
|---|---|---|---|
| A1 | 看板校验通过 | `python3 docs/workstation/check.py` 退出码 0 | 是 |
| A2 | 立项日清单与磁盘一致 | `check.py --baseline` 退出码 0 且输出 `BASELINE MATCH 122 listed files` | 是 |
| A3 | 工具链可用 | `swiftc --version`、`xcrun --find swiftc`、`codesign`、dotnet 可执行路径实测 | 是 |
| B1 | 归档整体哈希可信 | 用系统 `shasum -a 256` 独立计算归档，与 `snapshot.sha256` 比对 | 是 |
| B2 | 归档成员安全 | 自写脚本枚举 tar 成员：数量、路径全集、无绝对路径与 `..`、无链接/非常规成员、无 setuid/setgid、uid/gid 归零 | 是 |
| B3 | 两份清单互相一致 | `manifest-sha256.txt` 与 `manifest-detail.tsv` 的路径集合、散列逐项交叉比对 | 是 |
| B4 | 快照源码集合等于立项日清单 | manifest 中 122 条源码路径集合 == `evidence/baseline.json` 键集合，且散列逐项相等；根级说明 7 条单独列 | 是 |
| C1 | 可从归档恢复 | 用交付的 `restore_snapshot.py` 恢复到本会话新建的全新空目录，退出码 0 | 是 |
| C2 | 恢复副本与原工作副本逐项一致 | **自写独立比对脚本**（不调用施工的 verify 脚本）：路径全集、数量、SHA-256、权限位、大小；missing/extra/mismatch 均为 0 | 是 |
| C3 | 清单散列系统工具复核 | 恢复副本内 `shasum -a 256 -c manifest-sha256.txt` 退出码 0 | 是 |
| C4 | 结构无异常 | 恢复副本内无符号链接、无清单外目录、无空目录差异 | 是 |
| C5 | 权限位实测 | 可执行位条目数量与清单一致（逐条列出），其余为 0644 | 是 |
| D1 | 内容篡改可检出 | 自建临时副本改内容 → 我的比对脚本与施工 verify 脚本均须报差异 | 是 |
| D2 | 缺件可检出 | 自建临时副本删文件 → 两套工具均须报缺失 | 是 |
| D3 | 权限位变化可检出 | 自建临时副本 chmod → 两套工具均须报权限不符 | 是 |
| D4 | 多余文件可检出 | 自建临时副本加文件 → 两套工具均须报多余 | 是 |
| D5 | 非空目标被拒绝 | restore 到非空目录 → 退出码非 0 且不覆盖 | 是 |
| D6 | 被改动归档被拒绝 | 临时副本归档改 1 字节 → restore 退出码非 0 | 是 |
| D7 | 路径穿越被拒绝 | 自造含 `../` 成员的临时归档 → restore 拒绝且目标目录外无逃逸文件 | 是 |
| E1 | 构建输入完整 | 恢复副本上 `qa/build-mac-candidate.py --check-layout` 退出码 0 | 是 |
| E2 | Classic 构建通过 | 恢复副本独立构建，退出码 0，产物为 Mach-O arm64 可执行文件 | 是 |
| E3 | Classic 产物可复现 | 本会话构建产物 SHA-256 与施工记录的 `9a80151f…` 比较；不等则需判定为构建不确定性还是缺陷并单独记录 | 是（需解释） |
| E4 | Classic 版本与签名 | 版本 1.0.5 / 110；签名方式实测；`codesign --verify --strict` 退出码 0 | 是 |
| E5 | Room --qa 构建通过 | 恢复副本独立构建，退出码 0，产物存在 | 是 |
| E6 | Room 产物可复现与版本签名 | SHA-256 与施工记录的 `70cfd887…` 比较；版本 0.23 / 23；`codesign --verify --strict` 退出码 0 | 是（需解释） |
| E7 | 可移植核心复跑 | 恢复副本上离线还原并 `dotnet test` 单项目：失败 0、跳过 0、通过数实测、退出码 0 | 是 |
| E8 | 不假报 WinUI | 本卡不运行 WinUI，证据中必须显式记为未验 | 是 |
| F1 | 分支/HEAD 未变 | 与本会话 pre 记录逐行相同 | 是 |
| F2 | 索引未变 | `git ls-files -s` 与 pre 逐行相同 | 是 |
| F3 | 工作树源码未变 | `git status` 差异仅为本会话新增证据目录；`--baseline` 仍 MATCH | 是 |
| F4 | 原树对清单无未解释差异 | 自写脚本比对原工作副本与 manifest；allow-extra 前缀由本会话独立列出并逐条说明 | 是 |
| G1 | 任务原表状态正确 | BASE-01 state=REVIEW、owner 为施工员、evidence 路径全部存在 | 是 |
| G2 | 看板同步 | `--sync` 后无参检查退出码 0 | 是 |
| G3 | 交接含未验范围 | HANDOFF 条目记录未测项与回退 | 是 |
| G4 | 校验器未被改 | `check.py` 散列与 mtime 在本会话 pre/post 相同 | 是 |

## 2. 允许变化的产物（本会话）

- `docs/workstation/evidence/BASE-01/BASE-01-review-01/`（本会话证据）
- `docs/workstation/tasks.json`（仅 BASE-01 的 state/owner/reviewer/resume/evidence 与 current）
- `docs/workstation/STATUS.md`（由 `--sync` 生成）
- `docs/workstation/HANDOFF.md`（追加本会话条目）

不得改动：源码、原型、夹具、快照目录、施工证据、校验器、其他任务卡、`.git` 分支与索引。

## 3. 本会话不判定的事项

- MAC-01 `--folder-self-test`、MAC-02 `--preview-copy-self-test`（不在本卡范围）。
- Windows 实机与 WinUI。
- 快照能否重建分支历史（已知不含 `.git`）。
- 规划书内容质量。
