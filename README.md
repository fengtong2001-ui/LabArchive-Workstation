# 实验档案科研工作站

在同一工作区编辑数据表、统计图和论文。首个验收场景是修改一个单元格，图表和正文中的动态字段同步刷新，冻结的结果保持原样。

[阅读规划书](docs/workstation/PLAN.md)　[查看开发进度](docs/workstation/STATUS.md)　[Agent 接手入口](AGENTS.md)

![工作台目标布局，使用合成数据](docs/workstation/figures/layout.png)

上图是设计示意。仓库初始版本包含规划与开发交接资料，应用工程和旧版源码另行管理。

## 下载与查阅

- [36 页项目规划书 PDF](docs/workstation/实验档案科研工作站项目规划书.pdf)
- [规划与 Agent 交接包 v1.0](docs/实验档案科研工作站-规划与Agent交接包-v1.0.zip)
- [任务表](docs/workstation/tasks.json) 与 [对标用例](docs/workstation/catalog.tsv)
- [交接日志](docs/workstation/HANDOFF.md) 与 [复验记录](docs/workstation/evidence/README.md)

## 接手开发

从仓库根目录执行以下命令检查任务、依赖和看板一致性。

```sh
python3 docs/workstation/check.py
```

以任务表中的 current 和最新交接日志为准。基线日的源码散列来自 [LabArchive](https://github.com/fengtong2001-ui/LabArchive) 的 c0ee3e8 及当时尚未提交的工作副本。执行 BASE-01 或附加的 --baseline 检查时需要取得那份完整源码，在源码根目录配合交接资料进行复验。仅检出本仓库无法执行旧版应用测试。
