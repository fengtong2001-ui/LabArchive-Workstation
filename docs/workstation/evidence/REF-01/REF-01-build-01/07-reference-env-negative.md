# 参考环境负面证据与未验说明

工单 REF-01-build-01　日期 2026-12-15

本文件记录「参考环境缺失或未核验」这一负面结论的可复核依据。
**本卡不签「真实产品已验」**：全部 104 条种子与 478 个子项的状态均为 UNTESTED。

## 1 检索方法

- 范围：系统应用目录与用户应用目录，只按应用包名匹配。
- 工具：`programs/ref01_app_inventory.py`，输出 `manifests/app-inventory-v1.json` 与 `02-app-inventory.txt`。
- 只读取包内 `Info.plist`、`Contents/Resources` 下的本地化目录名、包内插件目录名与 jar 条目名。
- 未枚举用户数据目录，未读取最近文档、偏好设置、许可文件与收据内容。

## 2 未安装的参考配置（9 个）

| 配置 | 检索候选名 | 结果 |
|---|---|---|
| Excel | Microsoft Excel.app | 未命中 |
| Word | Microsoft Word.app | 未命中 |
| PowerPoint | Microsoft PowerPoint.app | 未命中 |
| Fiji | Fiji.app、Fiji-nojre.app | 未命中 |
| Origin | Origin.app、OriginPro.app | 未命中 |
| FlowJo | FlowJo.app | 未命中 |
| SPSS | IBM SPSS Statistics.app、SPSS Statistics.app | 未命中 |
| EndNote | EndNote.app、EndNote 21.app | 未命中 |
| Illustrator | Adobe Illustrator 2025.app、Adobe Illustrator.app | 未命中 |

A 段（Excel）与 F 段（Word）的参考环境完全缺失，因此这两段只交付可重放的操作基准，
不构成任何真实产品比对。

## 3 已安装但未启动的参考配置（4 个）

| 配置 | 包内声明版本 | 未启动原因 |
|---|---|---|
| Prism | 9.5.1（构建 90528） | 见下方共同原因 |
| ImageJ | 1.53 | 同上 |
| Zotero | 10.0.9 | 同上 |
| WPS Office | 12.1.25205（构建 25205） | 同上 |

共同原因（本工单约束）：

1. 禁止读取个人最近文档与个人配置；启动应用可能自动恢复上次会话并打开最近文档。
2. 禁止登录、购买与联网；启动可能触发授权校验与联网请求。
3. 禁止录制桌面与用户信息；在未确认隔离窗口前不录制。
4. 本卡只授权静态登记与合成夹具，不授权实机操作与外部对照。

因此上述配置的运行时版本、界面语言、授权可用性、插件集（用户目录部分）与真实行为均未核验。

## 4 未取得的证据

- 无任何参考软件的操作录屏（工单要求仅录隔离测试窗口，本卡未启动应用，故无录制）。
- 无参考软件的实际输出；`expected-values-v1.tsv` 中的数值是本卡独立计算值，不是参考软件输出。
- 无原软件重开验证；`textutil` 读取 DOCX 只证明结构可读，不等于 Word 重开通过。

## 5 最小补证条件

| 缺口 | 最小补证条件 |
|---|---|
| GAP-ENV-MISSING | 在具备合法授权的环境安装指定版本，记录版本、构建号、界面语言与插件集后按本卡操作基准重放 |
| GAP-ENV-UNVERIFIED | 用户授权后启动一次，只打开本卡合成夹具，记录版本、界面语言、授权状态与隔离窗口录屏 |
| GAP-LANG | 授权读取系统语言设置或由用户确认 |
| GAP-LICENSE | 用户确认授权状态（本卡不登录、不读取许可文件） |
| GAP-PLUGIN | 授权后枚举用户插件目录并记录名称与版本 |
| GAP-REC | 在隔离测试窗口录制操作，须含实际点击与键盘输入 |
| GAP-SAMPLE | 按本卡夹具生成程序的确定性要求补生成样本并记录散列 |
| GAP-WIN | WIN-01 提供 Windows 实机并按同一操作基准重放 |
| GAP-FREQ | 用户书面提供使用频次或授权读取使用统计 |
| GAP-IMPL | 对应 MOD 任务交付并按本卡用例逐项验收 |

## 6 结论

- 13 个配置已逐项登记版本、平台、语言、授权可用性、插件集、输入输出与样本来源，缺口已登记。
- A/C/F 三段与 S2 补充的操作基准已交付，可独立重放。
- 参考环境未验，**不得据此签署任何真实产品比对结论**。
