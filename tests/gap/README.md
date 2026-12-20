# tests/gap/ — GAP-01 差距登记测试入口

`tests/gap/run_tests.py` 为仅标准库薄入口（不导入第一方模块，保持 ARCH-01 与 M1 回归）；实际套件位于 `tools/gap/run_gap_tests.py`（16 断言 B01–B05、G01–G11）。纯 Python 3.9 标准库 + `tools/gap`；只读既有证据与 `docs/workstation/catalog.tsv`/`tasks.json`，不修改仓库证据/任务/夹具；合成畸形 catalog 只在全新 `--workdir` 生成；03–07 场景 JSON/Markdown 写入全新 `--out-dir`。无 GUI/网络/下载/安装/第三方依赖、不启动任何外部桌面程序、不读取真实用户数据/库。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
# 预期：exit 0；SUMMARY GAP-01 pass=16 fail=0 contractVersion=1.0.0
```

输出：
- `02-gap-tests.json`：16 条断言结果与关键汇总计数；
- `03-gap-matrix.json`：104 catalog 行 × 2 平台逐项矩阵；
- `04-summary-by-profile-platform.json/.md`：按配置×平台/模块/优先级汇总与免责声明；
- `05-gaps-and-p0-blockers.json/.md`：全量差距与 P0 阻断清单；
- `06-p1p2-extension-cards.json/.md`：128 张 P1/P2 独立扩展子卡；
- `07-external-unverified-and-platforms.json/.md`：14 项外部软件未验与平台差距登记。

## 覆盖（16 条断言）

- **B01–B05**：契约 1.0.0 与冻结 contracts 56 文件 0 差异；GAP-01 prestate 1412 个受保护旧文件/参考夹具 7 文件/catalog 散列 0 变化；`tools/gap` 仅标准库+相对导入、薄入口仅标准库、README 齐备、无 GUI/网络/第三方 token；7 类代表性错误（缺 catalog、坏表头、103 行、重复 ID、评估缺键、证据路径缺失、绝对路径）返回 PACT 1.0.0 `ErrorResponse` Schema 合法；workdir 合成 catalog 副本只读且源 catalog/无第三方模块/拒绝仓库外证据路径。
- **G01–G02**：catalog 104 行/13 配置/ID 唯一/优先级 39-39-26/总权重 338/catalog sha；矩阵 104 行 208 平台条目，逐字段等于 catalog、状态词汇合法、权重/得分/计数一致、引用证据路径真实存在、03 JSON 落盘一致。
- **G03–G04**：macOS 状态精确分类（通过 33、partial 20、not_implemented 50、unverified 1、blocked 0；通过集/部分集/未验集逐 ID 断言），Windows 104 条全部 unverified/0 分/WIN-01；独立按 5/3/1 重算每平台权重 338、得分 161 vs 0、加权 47.6331% vs 0%、条目通过 31.7308%、状态权重和 338，未验/未实现/有限降级均计 0。
- **G05**：按 13 配置×2 平台（26 记录）、按模块（11 模块，D/J 各 16 条/权重 52）、按优先级（P0 39/195/155、P1 39/117/6、P2 26/26/0）重算一致；macOS 配置得分序列 `[15,5,10,15,0,15,15,15,15,15,13,13,15]`，Windows 全 0；免责声明“不是对整体还原百分比的宣称”、阈值与 04 MD/JSON 一致。
- **G06**：全量差距 175 条=208−33；P0 阻断 47（macOS 8 个明确 ID：B02/B03/C02/D01-Fiji/D02-Fiji/D03-Fiji/J02-EndNote/J02-Zotero；Windows 39 个全部 P0）；P1 未达标 76（macOS 37/Windows 39）、P2 未达标 52（26/26）；状态分布、证据路径、05 JSON/MD 一致。
- **G07**：P1/P2 子卡 128 张（macOS 63/Windows 65；P1 76/P2 52）与所有未达标 P1/P2 条目逐一双向对应、稳定 ID `GAP-EXT-<profileSlug>-<catalogId>-<platform>` 唯一；通过项（如 J04 EndNote/Zotero）无子卡；每卡字段/证据/依赖（Windows 含 WIN-01）/建议验收/未验项齐全；06 JSON/MD 含全部 ID。
- **G08**：外部软件未验 14 项覆盖全部 13 配置及 MIG-01 真实旧版 LabArchive，全部 verified=false/unverified、引用证据存在、所需验证条件明确；Windows 平台 allRowsUnverified/score 0/WIN-01 TODO/338 权重；5 项全局未验（Windows、GUI/IME、真实桌面重开、原生格式、性能并发恢复）；07 JSON/MD 一致。
- **G09–G11**：03–07 九文件输出确定性 A/B 字节一致且与 `--out-dir` 一致、JSON 可重载等于报告对象、Markdown 非空、无绝对临时路径/用户目录 token；畸形 catalog（坏优先级/未知配置/多列）与失败 `generate_files` 均 PACT Schema 合法且不创建部分输出目录；工具运行前后 `tasks.json`/`catalog.tsv`/prestate 散列不变、34 任务/current=GAP-01/DONE 29 保持。
