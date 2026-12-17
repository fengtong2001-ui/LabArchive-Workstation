# ADR-25　PowerPoint 主题、母版、版式与占位符（EXT-G04）

- 工单：EXT-G04「PowerPoint 主题、母版、版式与占位符（G04 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G04-build-01，2026-12-17）
- 范围：`editors/slides`（新增 `design.py`；最小修改 `session.py`/`README.md`）；`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、旧证据、旧测试断言未改；19 个受影响的既有守卫 runner 仅追加最小透明 `ext_g04_scope` 段（见 §D10）。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

GAP-01 子卡 `GAP-EXT-powerpoint-G04-macos-arm64`（catalogId `G04`，P1，weight 3）要求“更换主题、版式和占位符；局部覆盖样式和页面比例保留”。MOD-G 现有 `editors/slides` 只有固定默认 `master1`/`layout1` 与单页占位符实例化，缺主题库/切换、多母版/版式 CRUD、版式切换占位符映射、局部覆盖样式与显式页面尺寸。本卡在纯标准库、无头、无真实 PowerPoint/WPS/GUI 条件下增量实现这些能力，保持 `tests/slides` 57/0、`demo02`/`demo03` 与旧快照/PPTX 适配器兼容，并给出严格 `design` 快照、撤销/重做、PACT 原子错误、能力差异/外部未验报告。

## 2. 关键决定

### D1. 可选 G04 状态与旧形状兼容

- 会话新增 `self.g04=None`；首次任意 G04 写操作激活 `{"schema":"slides.design.v1","themeId":"theme1","themes":[],"slideThemes":{},"counters":{"master":..,"layout":..,"placeholderDef":..}}`。未使用 G04 时 `to_snapshot()` 仍恰为旧 15 键（`schema/sessionId/presentationId/title/slideWidth/slideHeight/version/masters/layouts/slides/sources/sourceHistory/idSeed/selection/selectionSlideId`），母版/版式/占位符/形状记录不增 G04 字段；首次 G04 后仅追加可选 `design` 键并按需扩展母版/版式/形状字段（向后兼容扩展）。`export_snapshot()` 保持去掉 `sessionId/selection/selectionSlideId`，G04 使用时保留 `design`；旧快照可读。`_state`/`_restore` 纳入 `g04` 与页面尺寸，G04 写操作入既有 undo/redo。

### D2. 主题模型与继承

- 内置主题 `theme1`（实验档案，沿用旧默认四色，新增 heading/body 字体 `Aptos Display`/`Aptos`）与 `theme2`（高对比，`#111827/#F9FAFB/#38BDF8/#FBBF24`，`PingFang SC Semibold`/`PingFang SC`）。主题对象严格键 `themeId/name/colors/fonts`：`themeId` 稳定标识 `[A-Za-z][A-Za-z0-9_-]{0,63}`；`name` Unicode 去空白非空 ≤100；`colors` 必填 `background1/text1/accent1/accent2`、可选 `background2/text2/accent3..6`，值 `#RRGGBB` 规范化为大写；`fonts` 恰含 `heading/body` 非空去空白 ≤120。缺/多余字段、坏标识/名称/颜色/字体返回稳定 PACT 错误且原子。
- `register_theme(theme)` 只登记自定义主题（重复内置/自定义 `duplicate_theme_id`）；`apply_theme(theme, slide_id=None)` 接受主题 ID 或主题对象（新对象自动登记；同 ID 不同内容 `theme_id_conflict`）；`slide_id=None`/`"all"` 为演示级切换并清空按页覆盖，指定 slideId 仅对该页生效。为便利还支持无歧义的 `apply_theme(slide_id_or_all, theme)` 参数顺序。`get_theme`/`list_themes` 只读。
- 继承规则：演示级主题写入各母版 `theme` 与母版/版式占位符定义的 `color/fontFamily` 角色；占位符有效基础样式 = 主题默认（`text1` 颜色 + `heading/body` 字体 + 标题 32 加粗/正文 18）叠加母版/版式定义的 `fontSize/bold/italic/alignment`（颜色/字体始终由主题角色决定）；形状 `localOverrides` 最后覆盖。非占位文本形状（`g04Managed`）继承主题 `text1`/`body` 字体，已有/显式样式差异在首次 G04 激活或 `add_shape`/`set_shape_paragraphs` 时转录为本地覆盖。切换主题时只有未覆盖属性变化，覆盖值保留。

### D3. 多母版、多版式与稳定 ID

- 新增/克隆/更新/删除/查询：`create_master(name, placeholders=None, master_id=None)`、`clone_master(master_id, name=None, new_master_id=None)`、`update_master(master_id, name=None, placeholders=None)`、`delete_master(master_id)`、`list_masters()`、`get_master(master_id)`；`create_layout(name, master_id="master1", placeholders=None, layout_id=None)`、`clone_layout(layout_id, name=None, new_layout_id=None, master_id=None)`、`update_layout(layout_id, name=None, master_id=None, placeholders=None)`、`delete_layout(layout_id)`、`list_layouts(master_id=None)`、`get_layout(layout_id)`。
- 自动 ID 规则：`masterN`/`layoutN`/`ph-def-N`，计数器保存在 `design.counters` 单调递增、删除不复用；显式 ID 需稳定标识且唯一（`duplicate_master_id`/`duplicate_layout_id`/`duplicate_placeholder_id`）。母版/版式名称 Unicode 去空白非空 ≤100。占位符定义支持类型 `title/body/picture`、`idx` 正整数且容器内唯一、`x/y` 非负整数 EMU、`width/height` 正整数 ≤100000000、`style`（可选 `fontSize 1..400/bold/italic/color/fontFamily ≤120`）、`name`、`alignment`（`left/center/right/justify`）；未知字段/非法值稳定拒绝。默认 `master1`/`layout1` 不可删除（`default_master_protected`/`default_layout_protected`），被版式引用的母版 `master_in_use`、被页引用的版式 `layout_in_use` 拒绝删除；新建母版/版式默认沿用当前活动主题与模板占位符并生成新 ID。

### D4. 版式切换与占位符映射/孤儿规则

- `set_slide_layout(slide_id, layout_id)`：先在目标版式中按 `placeholderType+idx`、再按同 `placeholderType` 匹配未占用定义；映射保留原形状 `shapeId/placeholderId/段落ID/文本/本地覆盖`，更新 `idx` 与继承几何/样式；目标版式多余占位符以新 `shN/phN/paraN` 实例化（空文本）；目标版式缺少对应定义时**不丢内容**，保留既有占位符并标 `orphan=true`、`orphanReason="layout_placeholder_missing"`，切回含匹配定义的版式时自动清除孤儿标记并重新挂接。占位符实例 ID（`phN`）与定义 ID（`m-ph-*`/`l-ph-*`/`ph-def-N`）分属不同命名空间；各页独立，不跨页串内容；`slide.layoutId/masterId` 同步更新，备注/图形/图表/组合不受影响。孤儿占位符无版式默认，`reset_local_override` 拒绝 `placeholder_not_in_layout`。
- 占位符文本编辑 `set_placeholder_text(slide_id, placeholder_id, text)` 保留首段 `paragraphId`；查询 `get_placeholder`。

### D5. 本地覆盖与有效样式查询/重置

- 形状可选 `localOverrides`（键严格限于 `frame{x,y,width,height}`、`style{fontSize,bold,italic,color,fontFamily}`、`alignment`、`fill`、`line`）；`set_local_override(shape_id, x/y/width/height/style/alignment/fill/line)` 记录部分覆盖并即时生效；旧 `move_shape`/对齐/分布对占位符或受管形状平移时由 `_translate_shape` 自动把 `x/y` 写入覆盖；首次 G04 激活会扫描旧版已移动/已改样式的占位符与文本形状差异并转录为覆盖，避免丢失预置本地修改。`get_shape_style`/`get_effective_style` 返回 `inherited`、`localOverrides`、`effective`（frame/style/alignment/fill/line）、`placeholderType`/`placeholderId`/`idx`/`orphan`/`themeId`，明确区分继承与覆盖。`reset_local_override(shape_id, properties=None)` 清除全部或指定类别并同步回版式/主题默认；非占位受管形状回到主题默认；`fill/line` 恢复 `None`。

### D6. 页面尺寸/比例

- `slideWidth/slideHeight` 为演示级属性；`get_slide_size()`（别名 `get_page_size`）返回宽高与约分 `aspectRatio` 字符串（默认 12192000×6858000 = `16:9`）；`set_slide_size(width,height)`（别名 `set_page_size`）仅接受 100000..100000000 的非 bool 整数，否则 `invalid_slide_size`；显式变更入 undo/redo，并反映在快照/导出。主题、母版、版式切换只重排布局/样式，不改页面尺寸/比例。

### D7. 快照/重开/严格校验/撤销

- G04 使用后 `to_snapshot()` 追加 `design`；`from_snapshot` 含 `design` 时调用 `validate_g04_snapshot` 严格校验：`design` 恰为 5 键且 schema 匹配、自定义主题已规范化/唯一/不覆盖内置、活动/按页主题与 slide 引用存在、`counters` 恰 3 键非负整数且不小于内容中 `masterN/layoutN/ph-def-N` 最大序号；母版非空、ID 合法唯一、名称有效、`theme` 已规范化且等于活动主题、占位符定义逐一合法且 ID/idx 唯一；版式非空、ID 合法唯一、`masterId` 存在、占位符合法；幻灯片 `layoutId` 存在、`masterId` 匹配版式、`shapeId` 唯一、帧合法、占位符类型/idx/ID/段落有效、孤儿标记与版式匹配一致（孤儿不得匹配且必须带固定 `orphanReason`，非孤儿必须匹配且不得带 `orphanReason`，非占位符不得有孤儿标记）、`localOverrides` 严格合法、组子形状递归校验；任何非法抛 `ValueError` 且不修改输入。重开后 `design`、主题库/按页主题、多母版/版式、占位符文本/本地覆盖/孤儿、页面尺寸、备注/形状/图表/组合与版本一致，可继续操作；`_seed_counters_from_content` 扫描既有对象 ID 防冲突。`S04` 证明 15 步 G04 写操作逐步 undo/redo 精确恢复内容（版本按既有规则递增、ID 计数器不回退属既有语义），错误操作快照/版本/撤销栈不变。

### D8. 能力差异与外部未验

- `g04_capability_report()`：profile `powerpoint-theme-master-layout-g04-headless`、task `EXT-G04`、catalogId `G04`、gapCardId `GAP-EXT-powerpoint-G04-macos-arm64`、`notRealDesktopAcceptance=true`；11 项 summary `supported=6`（主题注册/应用/继承；多母版/版式管理；版式切换映射/孤儿/新占位符；本地覆盖/有效样式/重置；页面尺寸/比例保留；可选 design 快照/严格校验/重开/撤销/旧兼容）、`limited_degradation=2`（有限文本样式/简化主题，无复杂效果/字体嵌入；PPTX 适配器最小部件且设计状态不回写）、`unsupported=1`（真实 PowerPoint/WPS/GUI 主题/母版/版式/占位符交互与完整原生部件）、`unverified_external=2`（真实 PowerPoint/WPS 重开/呈现对拍；真实 GUI/目视验收）。
- `g04_unverified_external_report()`：`verified=false`，8 features 全 false，声明未下载/安装/启动 PowerPoint/WPS/LibreOffice/GUI，未读写真实演示文稿/配置。

### D9. PPTX 适配器降级边界

- `adapters/slide_formats` 未改：旧最小 `master1/layout1/theme1` 部件与旧快照往返保持；对含 G04 的快照 `serialize_snapshot` 可确定性写出（含多母版/版式的最小 `slideMasterN/slideLayoutN` 部件与 `theme1.xml`，形状按同步后的有效几何/样式写入），但 `design` 主题库/按页主题/`localOverrides` 区分/孤儿标记/`fontFamily` 不进入 OOXML 往返；`open_bytes` 重开得到无 `design` 的旧形状快照且可由 `SlidesSession.from_snapshot` 读取（A02 验证确定性字节、最小多母版/版式部件、有效形状 x/颜色/文本保留与降级缺省）。真实 PowerPoint/WPS 重开/完整原生主题/母版/版式部件写盘未验，不冒充。

### D10. 守卫透明同步闭包（19 个 runner）

- 改代码/守卫前捕获 `00-pre-state.json`：`protectedTreeFileCount=1614`（排除任务文档 `tasks.json/HANDOFF.md/STATUS.md`、新证据 `docs/workstation/evidence/EXT-G04`、允许修改的既有 `editors/slides/{README.md,session.py}` 及 19 个授权守卫 runner；不排除任何其他旧守卫 runner），`allowedScopeOriginalHashes` 2 文件原散列，`authorizedRegressionGuardOriginalHashes` 19 文件原散列，参考夹具 7、contracts 56、catalog SHA `0ece6bac…`/104 行、F06→G04 任务 45/current EXT-G04/DONE40、gapCard `GAP-EXT-powerpoint-G04-macos-arm64`、新路径 `design.py`/`tests/ext_g04`/`tools/ext_g04` 改前不存在。
- 闭包（以实际 prestate 扫描为准）：`tools/{demo02,demo03,events,ext_a04,ext_a05,ext_a06,ext_c04,ext_c05,ext_c06,ext_f04,ext_f05,ext_f06,gap,migrate,plots,references,statistics,vector,wps}/run_*tests.py` 共 19 个。每个 runner 保留全部既有断言 ID/计数/逻辑与旧 scope 计算，仅在 prestate 读取后追加 `ext_g04_scope` 段：按“本 runner 自身 prestate 保护散列 ∩ 本次最终实际变更集合（2 slides 文件 + 19 授权守卫 runner）”减去该 runner 既有 `*_scope` 已覆盖文件计算（不硬编码漏项；17 个 runner 为 2 个 slides 文件，`ext_f05` 为 19 个、`ext_f06` 为 20 个），读取当前真实散列确认每个授权文件相对该 prestate 确实变化，并在内存中刷新该 prestate 副本对应条目，使既有通用保护扫描对恰好这些授权文件不报 diff，其余所有 prestate 文件必须保持原散列。`ext_g04_ok` 断言实际变化集合与 scope 完全一致；`B03` 独立重新解析 19 个 runner 的 scope 并验证闭包无漏项。未改 `tools/slides` runner 本身（其 MOD-G prestate 未包含 slides 文件，无需豁免）。

## 3. 备选方案与否决理由

1. **把主题/母版/版式直接塞进旧默认 `master1/layout1` 并始终扩字段**：否决。未用 G04 的旧快照/对象形状必须不变；采用可选 `design` 键 + 懒激活/按需扩展。
2. **版式缺占位符时显式拒绝或删除内容**：否决。拒绝会阻碍常见“图文版式→纯文字版式”切换；删除会丢内容。采用保留内容 + `orphan=true` 明确标记 + 可逆重挂接。
3. **主题切换只改主题查询、不改形状段落缓存**：否决。既有 DOCX/PPTX 适配器与 `get_slide` 直接消费形状几何/段落样式；同步写回有效值并保留 `localOverrides` 区分，才能保证导出兼容与覆盖保留。
4. **占位符定义颜色/字体独立于主题**：否决。不能满足“无本地覆盖继承主题并随之更新”；定义只保留字号/粗斜/对齐，颜色/字体角色统一由主题给出，形状覆盖优先。
5. **新增独立主题/母版/版式存储层或改 PPTX 适配器**：否决。范围/ARCH 与旧兼容要求限制在 `editors/slides`；PPTX 最小部件降级并明确登记 `design` 不回写、真实重开未验。

## 4. 后果与限制

- 正面：纯标准库、确定性 JSON、旧测试/旧快照/旧导出兼容；主题/多母版/多版式/占位符编辑/本地覆盖/尺寸/撤销/严格快照/错误原子形成闭环；透明守卫同步可审计且不改行为断言。
- 限制：仅无头内部模型；文本样式仅 `fontSize/bold/italic/color/fontFamily`；占位符类型固定 `title/body/picture`，无复杂主题效果/字体嵌入/母版继承链/智能版式/动画；孤儿仅保留标记不做版式重排；单页占位符无嵌套组；PPTX 适配器不写 `design/localOverrides` 区分/`fontFamily`；真实 PowerPoint/WPS/GUI 未验。
- 回退：删除 `editors/slides/design.py`、`tests/ext_g04/`、`tools/ext_g04/`、`docs/workstation/evidence/EXT-G04/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 19 个守卫 runner（原散列可由 `00-pre-state.json` 记录核对或从改动前版本恢复；若已提交/备份则恢复原文件），恢复 `tasks.json` EXT-G04 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/44 项任务未改。
