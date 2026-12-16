# 实验档案科研工作站

在同一工作区编辑数据表、统计图和论文。首个验收场景是修改一个单元格，图表和正文中的动态字段同步刷新，冻结的结果保持原样。

[阅读规划书](docs/workstation/PLAN.md)　[查看开发进度](docs/workstation/STATUS.md)　[Agent 接手入口](AGENTS.md)

## 全新 UI 方案与设计规范（V1）

原规划中的界面设计已全部废弃，重做后的全新 UI 方案与设计规范见：

- [UI 方案（双轨档案台 · Archival Bench）](docs/workstation/ui/UI-PROPOSAL.md)
- [工程设计规范](docs/workstation/ui/DESIGN-SPEC.md) · [设计 Token（JSON）](docs/workstation/ui/design-tokens.json)
- [离线交互原型](docs/workstation/ui/prototype/index.html)（克隆或下载仓库后，用桌面浏览器直接打开 `docs/workstation/ui/prototype/index.html`；零外链、合成数据）
- [交付索引与旧设计废弃声明](docs/workstation/ui/README.md)

原 v1.1 交互样稿 `docs/workstation/工作台.html`、`docs/workstation/figures/` 与 `docs/workstation/evidence/UI-WB/` 中的旧界面设计仅作历史记录保留，已被新方案取代。

## 下载与查阅

- [38 页项目规划书 PDF](docs/workstation/实验档案科研工作站项目规划书.pdf)
- [下载规划与 Agent 交接包 v1.1](docs/实验档案科研工作站-规划与Agent交接包-v1.1.zip?raw=true) · [历史版本 v1.0](docs/实验档案科研工作站-规划与Agent交接包-v1.0.zip?raw=true)
- [任务表](docs/workstation/tasks.json) 与 [对标用例](docs/workstation/catalog.tsv)
- [交接日志](docs/workstation/HANDOFF.md) 与 [复验记录](docs/workstation/evidence/README.md)

## 接手开发

从仓库根目录执行以下命令检查任务、依赖和看板一致性。

```sh
python3 docs/workstation/check.py
```

以任务表中的 current 和最新交接日志为准。基线日的源码散列来自 [LabArchive](https://github.com/fengtong2001-ui/LabArchive) 的 c0ee3e8 及当时尚未提交的工作副本。执行 BASE-01 或附加的 --baseline 检查时需要取得那份完整源码，在源码根目录配合交接资料进行复验。仅检出本仓库无法执行旧版应用测试。
