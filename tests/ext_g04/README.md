# tests/ext_g04（EXT-G04 PowerPoint 主题、母版、版式与占位符扩展测试入口）

薄入口 `tests/ext_g04/run_tests.py` 只调用 `tools/ext_g04/run_ext_g04_tests.py`，自身不导入第一方模块（保持既有 ARCH-01 复制工作区测试通过）。纯 Python 3.9 标准库、无头、无网络、无 GUI/Office/外部桌面软件；测试只写 `--workdir`/`--out-dir` 指定的全新临时目录，不触碰原始夹具、正式应用或真实用户文档/配置。

## 运行

```sh
cd <仓库根>
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_g04/run_tests.py --workdir <fresh>/w --out-dir <fresh>/o
# 预期：exit 0；SUMMARY EXT-G04 pass=26 fail=0 contractVersion=1.0.0
```

`--workdir` 与 `--out-dir` 必须不存在或为空目录。输出：
- `02-ext-g04-tests.json`：26 个断言结果、摘要与范围；
- `03-g04-themes-inheritance.json`、`04-g04-masters-layouts.json`、`05-g04-layout-switch-placeholders.json`、`06-g04-local-overrides-page-ratio.json`、`07-g04-snapshot-undo-compat.json`、`08-g04-unicode-boundary-errors.json`、`09-g04-capabilities-external.json`、`10-boundary-guard.json`：场景明细（供证据归档与独立复核 A/B 比对）。

## 覆盖（26 断言）

| 编号 | 覆盖 | 主要断言 |
|---|---|---|
| B01–B04 | 边界/静态 | PACT 1.0.0；冻结 contracts 56 文件 0 差异；EXT-G04 prestate 1614 个受保护旧文件 0 变化、2 个允许 slides 文件实际变更、19 个授权守卫 runner（`authorizedRegressionGuardOriginalHashes`）实际变更且逐 prestate 计算 `ext_g04_scope` 闭包、7 个参考夹具/ contracts / catalog SHA `0ece6bac…` 104 行 0 变化、gap 子卡 `GAP-EXT-powerpoint-G04-macos-arm64`、新路径改前不存在；`editors/slides` 纯标准库/相对导入/无禁用 token/无文件系统 `open`；薄入口与 README |
| T01–T03 | 主题 | 内置 `theme1`/`theme2` + 自定义 Unicode 主题注册/查询/重复/冲突/非法字段原子 PACT 错误；主题全局/按页切换更新母版/版式/占位符/形状继承颜色与字体；已有/新增本地覆盖样式不被主题覆盖；未覆盖类在主题切换时跟随；显式覆盖与清除恢复 |
| M01–M03 | 多母版/多版式/页面尺寸 | `create/clone/update/delete/list/get_master` 与 `create/clone/update/delete/list/get_layout`；稳定自动/自定义 ID、计数器不复用、占位符定义类型/几何/样式校验、默认 `master1`/`layout1` 保护、在用母版/版式删除拒绝；默认结构与 16:9/4:3 页面尺寸在切换中保留 |
| L01–L03 | 版式切换/占位符 | 按类型+idx、再按类型映射保持 shapeId/placeholderId/paragraphId/文本；新占位符实例化（新 ID）；缺少占位符不丢内容并标 `orphan=true/orphanReason`，切回自动重挂接；多页内容互不串页；本地覆盖跨版式保留；孤儿重置拒绝 |
| P01–P03 | 占位符/本地覆盖 | 编辑占位符文本保留段落 ID、局部几何/字体/字号/粗斜/颜色/对齐/填充/线；`get_shape_style`/`get_effective_style` 区分 inherited/localOverrides/effective；局部重置与全部重置恢复版式/主题默认；title/body/picture 多占位符多页独立；越界/类型/未知字段分类错误原子 |
| R01–R02 | 页面比例 | 主题/母版/版式切换保持 16:9；显式 `set_slide_size(9144000,6858000)` 得 4:3 并保留；快照/导出/结构反映；`undo`/`redo` 精确恢复；非法尺寸（0/负/bool/float/字符串/上下界）原子 PACT 错误 |
| S01–S04 | 快照/重开/撤销 | 未用 G04 快照精确 15 键无 `design`、旧母版/版式/形状不变；首次 G04 后追加 `design`（`slides.design.v1`）；`export_snapshot` 去掉 sessionId/selection；富 G04 文档（自定义/按页主题、多母版/版式、覆盖、孤儿、4:3、备注/文本框）重开逐项一致并可继续操作；40+ 类畸形 design/母版/版式/页/占位符/孤儿/覆盖结构一律 `ValueError` 且输入不变；所有 G04 写操作逐步 undo/redo 精确恢复、错误原子 |
| U01–U02 | Unicode/边界/错误语料 | 中文/emoji 主题名、字体、母版/版式/占位符/文本；ID/key 64、font 120、name 100、idx 1000、占位符帧/颜色/覆盖属性边界接受/拒绝；`U02` 审计额外错误并汇总全部记录错误：全部 PACT 1.0.0 `ErrorResponse` Schema 合法、JSON clean、状态/版本/撤销栈原子不变 |
| A01–A02 | 能力/外部未验/PPTX 降级 | `g04_capability_report()` profile `powerpoint-theme-master-layout-g04-headless`、11 项（supported=6/limited_degradation=2/unsupported=1/unverified_external=2）、`unsupportedCodes`、copy 隔离；`g04_unverified_external_report()` `verified=false` 8 features 全 false、未下载/安装/启动声明；含 G04 快照 `serialize_snapshot` 确定性成功写出最小多母版/多版式/主题部件与渲染后有效形状，`open_bytes` 重开无 `design` 的旧形状快照可读（降级登记，不冒充真实 PowerPoint 往返） |

## 未验

真实 Microsoft PowerPoint/WPS/LibreOffice/ONLYOFFICE 主题/母版/版式/占位符交互与渲染、完整原生 OOXML 主题/母版/版式/占位符部件回写、字体嵌入/复杂主题效果、GUI/目视验收、Windows/Linux/并发/大文件性能门槛；PPTX 适配器最小部件与 `design`/`localOverrides` 区分不往返；外部报告 `verified=false`。
