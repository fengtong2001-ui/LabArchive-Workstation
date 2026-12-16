# REF-01 版本化清单 v1

生成日期 2026-12-15　工单 REF-01-build-01　构建器 programs/ref01_build_manifests.py

## 计数口径

- 分母为 catalog.tsv 的 104 条种子，catalog.tsv 未被修改。
- 权重 P0=5、P1=3、P2=1，分母权重和 338。
- 复合项拆分为子项只改变判定粒度，不改变分母与权重；每条种子至少映射到一个可单独失败的子项。
- 子项总数 478，其中每条种子的子项数见 seed-coverage-v1.tsv。
- 未验一律计 0，不计入通过；本卡全部条目状态为 UNTESTED。
- ImageJ 与 Fiji、EndNote 与 Zotero 按各自参考配置独立计数，不合并为同一应用。
- WPS 三组件在 profile-registry-v1.tsv 中分项登记，但种子仍按 catalog.tsv 的 WPS 一行计数，不重复计入分母。

## 文件

| 文件 | 内容 |
|---|---|
| seed-coverage-v1.tsv | 104 条种子的覆盖、拆分理由与状态 |
| case-map-v1.tsv | 子项明细：操作、断言、路径标签、撤销重开、夹具、缺口 |
| profile-registry-v1.tsv | 13 个配置登记，WPS 三组件分项 |
| gaps-v1.tsv | 缺口代码、影响范围与最小补证条件 |
| scope-boundary-v1.tsv | 插件、宏、云协作、私有格式的范围登记 |
| counts-v1.tsv | 分平台分产品计数 |
| results-v1.tsv | 按 TEMPLATES 第 3 节表头的对标结果长表 |
| app-inventory-v1.json | 静态登记实测原始数据 |
| expected-values-v1.tsv | S1 数值基准（三方法交叉） |

## 图例

交互路径取值限于规划第 03 节的五条：菜单、上下文菜单、快捷键、属性面板、文件格式。
路径标签来源为种子级人工标注，并按下列关键词补充派生，派生规则写在构建器中：
- 含 撤销/重做/恢复 → 追加「快捷键」
- 含 双击/右键/上下文 → 追加「上下文菜单」
- 含 导出/保存/另存/导入/打开/重开/往返/写回/迁移/打印/PDF/SVG → 追加「文件格式」
- 含 属性/面板/设置/选项/对话框 → 追加「属性面板」
- 含 菜单/工具区 → 追加「菜单」

撤销重开代码：
- U0　不涉及撤销或重开
- U1　需撤销并核对恢复
- U2　需撤销并关闭重开核对
- U3　需关闭重开核对
- U4　需撤销、重做与重开

断言列中以「拟定：」开头的部分为本卡拟定判定，不是参考软件行为，也未在参考环境中核验。

## 复核入口

```sh
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_build_manifests.py \
  --catalog docs/workstation/catalog.tsv \
  --inventory docs/workstation/evidence/REF-01/REF-01-build-01/manifests/app-inventory-v1.json \
  --outdir docs/workstation/evidence/REF-01/REF-01-build-01/manifests
python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_verify.py \
  --catalog docs/workstation/catalog.tsv \
  --manifests docs/workstation/evidence/REF-01/REF-01-build-01/manifests \
  --fixtures 构建/工作站-M0/REF-01/REF-01-build-01/fixtures
```

