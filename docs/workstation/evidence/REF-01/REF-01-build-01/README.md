# REF-01-build-01 复验入口

工单 REF-01-build-01　日期 2026-12-15　负责人 CodeBuddy M4 xhigh b66fdc8e-a1ab-429a-9012-a4c9b34f1850

本目录是 REF-01 的施工证据。所有命令从仓库根执行，路径为仓库相对路径。
夹具为可重建的合成数据，不含任何真实实验内容、凭据或个人配置。

## 1 目录

| 路径 | 内容 |
|---|---|
| `00-pre-state.txt` | 领取前状态：分支、HEAD、索引、工作副本、未跟踪清单、check.py 输出、任务原表、种子分布 |
| `01-env-and-toolchain.txt` | 系统、Python、Swift、工具链版本与 catalog.tsv 散列及修改时间 |
| `02-app-inventory.txt` | 13 个配置的静态登记摘要（含 WPS 三组件分项） |
| `03-fixtures-generate-and-verify.txt` | 夹具生成、可重建性比较、独立回读校验与负测 |
| `04-stats-baseline.txt` | 独立数值基准（三方法交叉）与故意错误输入的判别值 |
| `05-manifests-build-and-verify.txt` | 清单构建与总校验 |
| `06-fixture-snapshot-consistency.txt` | 证据目录夹具快照与构建目录逐字节一致性 |
| `07-reference-env-negative.md` | 参考环境缺失与未启动的负面证据 |
| `08-worktree-unchanged.txt` | 收尾时工作副本与本卡目录状态 |
| `09-first-run-failures.txt` | 本卡首轮失败的原始输出（未覆盖修正后的日志） |
| `10-final-selfcheck.txt` | 最终自检：全部命令、退出码、脱敏终检与工作副本状态 |
| `WORKLOG.md` | 施工记录 |
| `programs/` | 可复跑程序 |
| `manifests/` | 版本化清单 v1 |
| `baselines/` | A/C/F 三段与 S2 补充操作基准 |
| `fixtures/` | 夹具快照（与构建目录逐字节相同） |

## 2 复验命令

```sh
# 1 生成夹具（任意目录重跑逐字节相同）
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_make_fixtures.py \
  --out 构建/工作站-M0/REF-01/REF-01-build-01/fixtures

# 2 独立回读校验与负测
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_verify_fixtures.py \
  --fixtures 构建/工作站-M0/REF-01/REF-01-build-01/fixtures --negative

# 3 独立数值基准
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_stats_baseline.py \
  --fixtures 构建/工作站-M0/REF-01/REF-01-build-01/fixtures \
  --tsv docs/workstation/evidence/REF-01/REF-01-build-01/manifests/expected-values-v1.tsv

# 4 静态登记参考配置（只读，不启动应用）
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_app_inventory.py \
  > docs/workstation/evidence/REF-01/REF-01-build-01/manifests/app-inventory-v1.json

# 5 构建版本化清单
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_build_manifests.py \
  --catalog docs/workstation/catalog.tsv \
  --inventory docs/workstation/evidence/REF-01/REF-01-build-01/manifests/app-inventory-v1.json \
  --outdir docs/workstation/evidence/REF-01/REF-01-build-01/manifests

# 6 总校验（覆盖、映射、计数、缺口、结果表、夹具散列）
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_verify.py \
  --catalog docs/workstation/catalog.tsv \
  --manifests docs/workstation/evidence/REF-01/REF-01-build-01/manifests \
  --fixtures 构建/工作站-M0/REF-01/REF-01-build-01/fixtures
```

## 3 本次实测结果

| 命令 | 退出码 | 结果 |
|---|---|---|
| 夹具生成 | 0 | 16 个文件 |
| 可重建性比较 | 0 | 16 项散列全部相同 |
| 独立回读校验 | 0 | 43 项断言全部通过 |
| 负测 | 0 | 49 项（含 6 项负测）全部通过 |
| 数值基准 | 0 | 三方法一致，与规划第 04/26 节参考值在容差内一致 |
| 清单构建 | 0 | 104 种子、权重 338、478 子项、16 行配置登记 |
| 总校验 | 0 | 35 项断言全部通过 |

## 4 独立验收建议

1. 另建临时目录重跑第 2、3、6 条命令，不得复用本卡夹具目录与本卡输出。
2. 另建夹具重放 A/C/F 关键路径，并故意给出各操作基准第 5 节列出的错误输入。
3. 核对数值来源：本卡数值为独立计算值，不是任何参考软件输出。
4. 核对冻结条件：改数、撤销、重开后冻结字段与冻结图不变。
5. 核对 `02-app-inventory.txt` 与 `07-reference-env-negative.md`：本卡未启动任何参考软件。

## 5 未验

参考软件版本、语言、授权、插件集（用户目录部分）、真实键位与显示、真实录制、
原软件重开与往返、Windows 平台、16 位灰阶样本（D01）。
全部 104 条种子与 478 个子项状态为 UNTESTED，未验不计通过。
