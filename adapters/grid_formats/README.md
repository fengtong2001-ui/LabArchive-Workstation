# adapters/grid_formats/ — 表格格式适配器（纯标准库有限子集）

仅使用 Python 3.9 标准库（`zipfile`、`re`、`csv`、`io`、`hashlib`、`json`），不导入 `editors/`、`core/`、`shell/`、`hosts/` 或任何第三方/Office SDK；不写磁盘、不处理原件路径：输入 bytes → 中性 `grid.workbook.v1` 快照，或快照 → bytes。原件写入仍关闭（`originalWriteEnabled=false`）。

## 接口

```python
from adapters.grid_formats import open_bytes, serialize_snapshot, capabilities
res = open_bytes(data_bytes, "xlsx", display_name="G1.xlsx")   # PACT 1.0.0 信封 {ok,...} / {ok:false,error}
ser = serialize_snapshot(snapshot, "xlsx")                     # {ok:true, bytes, sha256, ...}
```

| 格式 | 支持 | 显式拒绝（不静默丢数据） |
|---|---|---|
| `xlsx` | 简化 OOXML 子集：工作表、内联/共享字符串、数字、布尔、ISO 日期、普通公式文本 + 缓存值；写出确定性 ZIP | 宏（`vbaProject.bin`）、样式（`s=`/styles）、绘图/图片/图表/批注/合并/筛选/校验/透视等未知部件或工作表特性、共享/数组公式、未知单元格类型 → `unsupported_capability`（details 指明 feature/part/ref）；zip 损坏/格式缺失 → `invalid_request`/`validation_failed` |
| `csv` / `tsv` | UTF-8 文本，所有非空单元格为 `text`（`0007` 保持文本）；RFC 风格引号 | 含数字/日期/布尔/公式的有类型工作簿导出、多工作表 → `unsupported_capability`（不会把类型/公式静默降级为文本） |
| 其他格式（`docx`/`xls`/`ods`/`pdf`/未知） | — | `unsupported_format`（recoverable=false, actions=["none"]，details.supported 列出支持格式） |

## 边界

- 这是内部往返与显式降级适配器，不是完整 OOXML/Office 实现：未验证 Microsoft Excel/WPS 打开本子集写出文件，不保留样式/列宽/图片/批注/合并/公式引用样式；真实复杂夹具 `fixtures/复制预览.xlsx` 因含 `docProps/app.xml` 等部件被显式 `unsupported_capability` 拒绝，不静默降级。
- 与 ADR-02 路线 B（openpyxl 等外部依赖）不同：本适配器零第三方依赖、`allowedExternal=[]` 不新增引擎依赖；若后续需完整读写/保真，按 ADR-02 的批准流程另卡评估完整引擎。
