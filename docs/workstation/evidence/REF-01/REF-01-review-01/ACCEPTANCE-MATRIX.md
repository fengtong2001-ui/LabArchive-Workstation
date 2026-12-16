# REF-01 独立验收矩阵

| 项 | 值 |
|---|---|
| 任务号 | REF-01（冻结参考样本与范围） |
| 验收工单 | REF-01-review-01 |
| 日期 | 2026-12-15（复核执行 2026-12-14T18:19Z–18:34Z） |
| 验收员 | CodeBuddy M4 xhigh c4e97dd7-f0aa-48e5-99ab-b5768b3cc738 |
| 被验对象 | REF-01-build-01，负责人 CodeBuddy M4 xhigh b66fdc8e-a1ab-429a-9012-a4c9b34f1850 |
| 系统 | macOS 27.2.1（26B131）arm64 |
| 工具链 | Python 3.9.6、scipy 1.13.1、openpyxl 3.1.5；未使用 Xcode、未使用 dotnet |
| 分支与 HEAD | main，c0ee3e87c45be45500082f1d0c4c0ff4e912d3d0（落后 origin/main 2 个提交） |
| 工作副本散列 | catalog.tsv `0ece6bac…56e88fe`；PLAN.md `7e149095…f11710`；check.py `f96e86c7…24d8b05`；验收前 tasks.json `a9e7b39c…594a5e7a` |
| 参考应用 | 未启动任何参考软件；仅静态读取包内信息 |
| 结论 | **通过（DONE）**，附 4 项 S3 级缺陷候选 |

## 1 必过条件逐条结果

| 编号 | 条件 | 判定 | 实测与证据 |
|---|---|---|---|
| MC-01 | 13 个配置逐项登记版本、平台、样本或缺口；WPS 三组件分项 | 通过（含 1 项 S3 缺陷） | 独立检索系统与用户应用目录：Excel、Word、PowerPoint、Fiji、Origin、FlowJo、SPSS、EndNote、Illustrator 共 9 个未命中；Prism 9.app、ImageJ.app、Zotero.app、wpsoffice.app 共 4 个已安装。独立读取 `Info.plist`：Prism `com.GraphPad.Prism` 9.5.1/90528、本地化 Base/en/zh-Hans；ImageJ 1.53（无 CFBundleVersion）；Zotero `org.zotero.zotero` 10.0.9；WPS `com.kingsoft.wpsoffice.mac` 12.1.25205/25205、本地化 Base/en/ja/zh-Hans/zh-Hant。registry 16 行 = 13 个唯一 profile_id + WPS 文字/表格/演示 3 行。`07-app-inventory-independent.txt` |
| MC-02 | A/C/F 主场景有操作基准，S2 补充段齐备 | 通过 | 四份基准均含九类要素：适用范围与参考环境、夹具与散列引用、操作序列（步、操作、选区、拟定键位、预期、断言）、冻结条件、故意错误输入与判别值、与原软件对照空白表、未验范围。S2 覆盖换图（S2-3）、追加（S2-2/S2-4）、关闭条带（S2-5）、同表交给 Prism（S2-6）、反查 ROI（S2-7）、同名干扰（S2-9） |
| MC-03 | 三段操作基准充足（不足则阻塞） | 通过，不阻塞 | 四份基准可独立重放：本会话用自建夹具重放 A-0…A-10、C-3/C-4、F-1/F-4/F-7/F-8 与 S2-1…S2-9 的数据层关键路径，32 项断言全部通过（`06-own-fixture-replay.txt`）。键位与菜单名均标注「拟定（未核验）」，不冒充实机行为 |
| MC-04 | 未验不计通过；不签「真实产品已验」 | 通过 | 独立重算：seed-coverage 104 行状态全为 UNTESTED；case-map 478 行状态全为 UNTESTED；results-v1.tsv 478 行四个维度全为 UNTESTED；counts-v1.tsv 已验种子数与通过权重全为 0。施工证据与基准文件均明示不签真实产品比对 |
| MC-05 | 不覆盖、不稀释 104 条种子；权重不变；ImageJ/Fiji、EndNote/Zotero 独立计数；Office 与 WPS 不混同 | 通过 | 独立解析 catalog.tsv：104 条、P0 39 / P1 39 / P2 26、权重和 338；seed-coverage 覆盖全部 104 条且无重复；catalog.tsv 散列与 mtime（2026-12-14T05:03:07Z）均早于施工会话；catalog 中 D01–D08、J01–J08 的 ImageJ/Fiji、EndNote/Zotero 各占独立行，case-map 按 profile 分别计数；WPS 在 counts 中只计 8 条种子，未因三组件分项重复计入分母 |
| MC-06 | 映射可判定：操作与断言基句为原文逐字子串；拟定单列；无重复 case_id | 通过 | 自写审计：478 个子项的操作全部为 catalog 操作原文的逐字子串；断言基句全部为通过条件原文的逐字子串；拟定补充全部以「拟定：」开头且与断言列一致；case_id 478 个唯一；子项 ID 列表与 case-map 完全一致（`02-manifest-audit.txt`） |
| MC-07 | 夹具为可重建的合成数据，未使用真实工作簿 | 通过 | 在验收员目录重跑施工生成程序，17 个文件（含清单）与施工证据快照、施工构建目录三方 SHA-256 全部相同（`03-fixture-determinism.txt`）。独立回读 43 项断言全部通过（`04-fixture-independent-readback.txt`），内容为 Raw!B2:B4=1,2,3、C2:C4=4,5,6、E2 文本 `0007`、F2 日期、G2 公式与缓存值、H2 空、干扰工作簿 B=10,20,30/C=40,50,60、8×4 灰阶条带图与 ROI 标定，均为合成数据 |
| MC-08 | 数值来源可核对，与规划第 04/26 节参考值在容差内一致 | 通过 | 独立三法复核 38 项全部通过（`05-stats-independent.txt`）：df=4 与 df=3 用初等闭式（与施工的自写不完全贝塔、scipy、Simpson 三法均不同）、scipy、自写数值积分。r1 t=-3.6742346141747673、P=0.021311641128756387；r2 t=-1.2247448713915889、P=0.28786413472669059；与规划参考值差 2.3e-13 / 1.2e-12，远小于容差 1e-10+1e-8×|参考值|。expected-values-v1.tsv 的 p_own、p_scipy、p_simpson 与 95% 区间均与本会话闭式值在容差内一致。数值来源在基准文件中明示为「本卡独立计算值，不是任何参考软件输出」 |
| MC-09 | 冻结条件可验证 | 通过 | 独立解析两份 DOCX：冻结字段两段（值段与标记段）改数前后逐字相同；冻结图 `word/media/chart-r1-frozen.png` 改数前后逐字节相同；动态字段由 `P = 0.02131164113` / `rev=r1` 变为 `P = 0.28786413473` / `rev=r2`；动态图由 `chart-r1.png` 换为 `chart-r2.png`；两份文档的图片关系均可解析到实际部件 |
| MC-10 | 故意错误输入的判别值可检出 | 通过 | 自建夹具构造 13 项反向用例全部检出（`06-own-fixture-replay.txt`）：误连同名干扰工作簿（t/P 与 r1 相同，仅身份与均值可检出）、单侧冒充双侧、r2 下 Welch 冒充等方差、排除 B4 后仍按 n=3、文本 6 被当作 0、选错范围 B2:C4、冻结字段被改写为 r2、冻结图被替换、过期值冒充新值、悬空图片引用、反查 ROI 指向干扰图、标定缺失 |
| MC-11 | 覆盖集合无漏项、无重复计数 | 通过（含 2 项 S3 缺陷） | 种子层无漏项、无重复；478 个子项无完全重复行；counts-v1.tsv 逐行独立重算与 catalog、case-map 一致，macOS 合计 104 / 338 / 478。子项层字符级覆盖检查发现 2 处文本级缺口（见 DEF-REF01-R03），不影响分母与种子层覆盖 |
| MC-12 | 未改动被验对象与既有产物 | 通过 | `check.py`、`--sync`、`--baseline` 均退出 0，`BASELINE MATCH 122 listed files`；已跟踪改动仍只有 `mac/ArchiveApp.swift`（mtime 2026-12-10T14:57:05Z）与 `mac/SpecialistFormats.swift`（2026-12-13T06:27:07Z），均早于施工会话；索引无变化；catalog.tsv、PLAN.md、check.py 散列未变 |
| MC-13 | 脱敏与数据安全 | 通过 | 独立扫描施工证据：个人绝对路径命中 0；密钥字样仅命中自检文件中的 `secret_hits=0` 一行；无任何录制或照片文件（mov/mp4/mkv/avi/m4v/webm/gif/tiff/bmp/jpg 命中 0），PNG 仅 5 个合成夹具图（77–196 字节）。本会话自身证据中的两处个人路径已在归档前替换为占位符 |
| MC-14 | 交接与看板一致 | 通过 | `check.py` 输出 `OK 32 tasks, 104 cases, current REF-01`；REF-01 为 REVIEW、owner 为施工负责人、evidence 14 条相对路径均存在；HANDOFF 顶部为 REF-01 施工交接 |

## 2 独立复核明细

### 2.1 清单与映射（`02-manifest-audit.txt`，41 项，39 通过）

通过项包括：种子数与唯一性、优先级分布与权重和、seed-coverage 与 catalog 逐字段一致、状态全 UNTESTED、子项数与 case-map 一致（478）、case_id 唯一、profile/优先级/权重/模块/功能族与 catalog 一致、操作与断言基句逐字子串、拟定单列、交互路径取值限于五条、异常路径说明与撤销重开代码非空、缺口代码全部有定义且含最小补证条件、counts 逐行重算、results 表头符合 TEMPLATES 第 3 节且全 UNTESTED、scope-boundary 覆盖插件/宏/云协作/私有格式/外部一键打开。

未通过 2 项，均为子项文本级覆盖缺口（DEF-REF01-R03），非分母层漏项。

信息项：同一断言基句在同一种子内被多个子项引用 127 组；成功路径与交互路径在 478 行中完全相同，成功路径与异常路径在 410 行中相同（异常路径另由「异常路径说明」列给出具体异常场景）。

### 2.2 参考配置登记（`07-app-inventory-independent.txt`）

| 配置 | 本机 | 独立读取结果 | 与 registry 一致 |
|---|---|---|---|
| Prism | 已安装 | 9.5.1 / 90528 / com.GraphPad.Prism / Base,en,zh-Hans / PlugIns 0 / 声明扩展名 16 个 | 一致 |
| ImageJ | 已安装 | 1.53 / 无 CFBundleVersion / ij.jar 条目 513、`ij/plugin/*.class` 266、`macros/` 27、`plugins/*.class` 0 | 一致 |
| Zotero | 已安装 | 10.0.9 / org.zotero.zotero / PlugIns 2 / 声明扩展名 13 个 | 一致 |
| WPS | 已安装 | 12.1.25205 / 25205 / com.kingsoft.wpsoffice.mac / Base,en,ja,zh-Hans,zh-Hant / PlugIns 9 / 声明扩展名 49 个 | 39 项一致，**登记只列 40 个（DEF-REF01-R01）** |
| 其余 9 个 | 未安装 | 候选包名全部未命中 | 一致 |

WPS 三组件的包内资源标记 `office6/res/{wps,et,wpp}{entries,common}.kuip` 独立确认全部存在。

### 2.3 夹具与数值

- 可重建性：验收员目录重跑、施工证据快照、施工构建目录三方 17 个文件散列全部相同。
- 独立回读 43 项全部通过，含 PNG 自写解码器（zlib + 逐行反滤波）与 DOCX 关系解析。
- 数值：38 项全部通过。关键判别值复核结果：r2 Welch df=2.56、P=0.32134185504319662；r1 单侧 P=0.010655820564378193；排除 B4 后 df=3、t=-4.2、P=0.024632078176939354；文本 6 当作 0 时 mean_B=1.0、t=-4.8989794855663558、P=0.0080498931008377017；干扰工作簿 t=-3.6742346141747677、P=0.021311641128756609（与 r1 在双精度舍入范围内相同，均值 20/50 不同）。
- 施工程序在验收员重生成夹具上重跑：`ref01_verify_fixtures.py --negative` 49 项通过退出 0；`ref01_stats_baseline.py` 退出 0；`ref01_verify.py` 35 项通过退出 0（`09-rerun-build-programs.txt`）。
- 清单可重建性：用施工构建器 + catalog.tsv + 施工 app-inventory-v1.json 重新生成到验收员目录，8 个清单文件与交付件 SHA-256 全部相同；`expected-values-v1.tsv` 与 `app-inventory-v1.json` 另行重跑亦逐字节相同（`10-manifest-reproducibility.txt`）。

### 2.4 录制来源

施工证据目录内无任何录制或照片文件；`07-reference-env-negative.md` 明示未启动任何参考软件、因此无录制。基准文件的「与原软件对照」表全部为「待补证」空表。本会话未发现任何以模拟实验冒充真实产品比对的表述。

### 2.5 工作副本与产物

`git status --short --branch` 与验收前一致（2 处已跟踪改动、3 处未跟踪路径）；索引无变化；未提交、未推送、未发布；`构建/` 被 `.gitignore` 忽略。本会话只新增 `docs/workstation/evidence/REF-01/REF-01-review-01/` 与 `构建/工作站-M0/REF-01/REF-01-review-01/`，未修改任何施工产物。

## 3 本会话自身的失败（保留原文）

1. `ref01r_audit.py` 首版按中文逗号/顿号切分子句，把「粘贴矩形并撤销」「冻结窗格及分页」「题名和标识符保留」等由并/及/和连接的复合子句判为未覆盖，产生 4 条假阳性；改为字符级覆盖判定后仅剩 2 条真实缺口。判定标准未放宽：字符级覆盖要求子项操作覆盖原句全部非连词字符。
2. `ref01r_audit.py` 首版把 WPS 分项期望写成 3 行，实际为「整包 1 行 + 文字/表格/演示 3 行」共 4 行；属本会话期望错误，已改为按实际结构判定并单独核对 WPS 未重复计入分母。
3. `ref01r_readback.py` 首版期望文档中动态字段与冻结字段各 1 段，实际各 2 段（值段 + 标记段）；属本会话期望错误。
4. `ref01r_replay.py` 首轮两处自身缺陷：双侧 P 未取绝对值导致 P>1（A-3、A-6 误判失败）；反向用例 N10 未真正制造悬空引用（构建时部件名与关系目标同名）。首轮输出保留于 `06a-own-replay-first-run.txt`，修正后 32/32 通过、13/13 检出。修正只改验收员自写程序，未改任何被验对象。

## 4 缺陷候选（均为 S3，不阻塞本卡）

### DEF-REF01-R01　WPS 输入格式登记被静默截断

- 等级 S3；发现于 REF-01-review-01；影响版本：清单 v1。
- 最小复现：读取 `manifests/app-inventory-v1.json` 中 WPS 的 `doc_types` 扩展名集合（49 个）与 `manifests/profile-registry-v1.tsv` 的「输入格式」列（40 个）作差。
- 期望：登记的输入格式与包内声明一致，或在登记中标注截断。
- 实际：缺少 `7z、eml、htm、html、msg、rar、txt、xhtml、zip` 共 9 个，登记表与 MANIFEST-v1.md 均无截断说明；根因为 `programs/ref01_build_manifests.py` 第 247 行 `doc_exts[:40]`。原始 JSON 保留完整列表，信息未丢失。
- 允许修改范围：`ref01_build_manifests.py` 的截断与登记文案、`profile-registry-v1.tsv`（由构建器重新生成）；不得改 catalog.tsv 与 app-inventory-v1.json 的实测数据。
- 复测要求：重跑构建器与 `ref01_verify.py`，并重做本验收的 2.2 节扩展名比对。

### DEF-REF01-R02　10 个子项的「上下文菜单」标签来自「双击」关键词派生

- 等级 S3；最小复现：统计 case-map-v1.tsv 中交互路径含「上下文菜单」且操作/标题含「双击」而不含「右键/上下文」的行。
- 期望：交互路径标签与操作实际路径一致。
- 实际：478 行中恰有 10 行（A01-1、C03-1、C03-4、E02-1、E02-5、F02-3 等，涉及 A01、C03、E02、F02、I03 五个种子）被标为「上下文菜单」；catalog.tsv 全部 104 条种子原文均未出现「右键」或「上下文」。派生规则已在 MANIFEST-v1.md 图例中披露，属保守多标，不影响分母与状态。
- 允许修改范围：派生规则或该 10 行的标注；不得改动 catalog.tsv。
- 复测要求：重跑构建器与本验收 2.1 节路径标签统计。

### DEF-REF01-R03　两处子项文本级覆盖缺口

- 等级 S3；最小复现：本验收 `02-manifest-audit.txt` 的字符级覆盖检查。
- 期望：每条种子的操作与通过条件原文子句均被至少一个子项覆盖。
- 实际：① A05-1 的操作写作「边框」，丢失原文「调整边框」的动词「调整」；② J01-EndNote 与 J01-Zotero 的通过条件子句「题名和标识符保留」中的「题名」只出现在 J01-4 的拟定补充（「拟定：年份与题名同时核对」），无子项以原文基句承载。种子层原文在 seed-coverage-v1.tsv 完整保留，分母与种子层覆盖不受影响。
- 允许修改范围：`programs/case_defs_*.py` 的拆分定义与重新生成的清单；不得改 catalog.tsv。
- 复测要求：重跑构建器、`ref01_verify.py` 与本验收的字符级覆盖检查。

### DEF-REF01-R04　首轮失败与收尾计数的证据表述不准确

- 等级 S3；最小复现：对照 `09-first-run-failures.txt`、`WORKLOG.md` 第 4 节与 `HANDOFF.md` 顶部条目。
- 期望：交接所述 4 次首轮失败均有原始输出留证；收尾记录的文件计数与最终状态一致。
- 实际：① `09-first-run-failures.txt` 标题与正文只保留 3 次失败，第 4 次（S2 band-01 全图均值误写 55.0，正确 57.5）无原始输出留证，而 HANDOFF 写「原始输出保留」；② `08-worktree-unchanged.txt`（18:17:19Z）记录证据目录 53 个文件，最终目录为 54 个（其后重新生成清单并新增 `10-final-selfcheck.txt`、`README.md`、`02-app-inventory.stderr.txt`）。第 4 次失败的实质已由本会话独立解码 PNG 复核（57.5 正确），不影响结论。
- 允许修改范围：仅 `09-first-run-failures.txt` 与 `08-worktree-unchanged.txt` 的补充说明；不得删除或改写既有原始输出。
- 复测要求：核对补充说明与实际文件计数、失败条目一致。

## 5 未验范围

- 全部 104 条种子与 478 个子项仍为 UNTESTED；本卡不构成任何「真实产品已验」结论。
- A 段（Excel）与 F 段（Word）参考环境完全缺失；Prism、ImageJ、Zotero、WPS 已安装但未启动，运行时版本、界面语言、授权、用户插件集与真实行为未核验。
- 无真实操作录制、无参考软件输出、无原软件重开与往返；Windows 平台全部未核验；16 位灰阶样本（D01）未生成；实际使用频次未核验。
- 本会话未启动图形界面，未覆盖工作台界面、窗格补位、焦点与快捷键的真实行为；未验证 `工作台.html` 样稿（施工证据亦未引用该样稿）。
- 规划第 27 节性能与稳定性门槛、第 28 节发布标准不在本卡范围。

## 6 结论与签署

任务原表 REF-01 的两项必过条件（13 个配置逐项登记版本、平台、样本或缺口；A/C/F 主场景有操作基准）均已由独立复核逐条满足；
工单规定的阻塞条件（三段操作基准不足）不成立；参考环境未验，未签任何真实产品比对结论。
第 4 节 4 项缺陷均为 S3 级登记与证据表述精度问题，不影响分母、状态、基准可重放性与数值正确性，建议由后续维护卡或下一次触及清单的会话修复，不作为本卡返工条件。

**签署**　独立验收员 CodeBuddy M4 xhigh c4e97dd7-f0aa-48e5-99ab-b5768b3cc738（工单 REF-01-review-01，2026-12-15）

## 7 接续

REF-01 置 DONE，`current` 指向 ADR-01（前置 BASE-01 已 DONE）。ADR-02 仍需 ADR-01。
