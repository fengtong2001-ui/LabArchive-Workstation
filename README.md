# 实验档案科研工作站

在同一工作区编辑数据表、统计图和论文。首个验收场景是修改一个单元格，图表和正文中的动态字段同步刷新，冻结的结果保持原样。

[阅读规划书](docs/workstation/PLAN.md)　[查看开发进度](docs/workstation/STATUS.md)　[Agent 接手入口](AGENTS.md)

## 试用 v1.1 工作台

[下载交互样稿](docs/workstation/工作台.html?raw=true)，保存后用桌面浏览器打开。样稿使用合成图片，可离线操作。ImageJ、Excel 和 Prism 窗格用来演示操作流程，尚未接入这三款软件。

1. 在中间的 ImageJ 窗格框选 WB 条带，按 `M` 追加测量结果。按 `N` 换图，再按 `M`，两次结果会保存在右侧同一张表里。
2. 关闭左侧条带窗格，点顶部的 Prism，查看按图片分组的统计结果。点击表格行可找回原图和选框，也可将记录导出为 `.xlsx`。

![切换 WB 条带，在 ImageJ 中框选并向同一张表追加测量结果](docs/workstation/figures/layout.png)

[查看 Prism 分析布局](docs/workstation/figures/prism.png) · [试用步骤与复验记录](docs/workstation/evidence/UI-WB/README.md)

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
