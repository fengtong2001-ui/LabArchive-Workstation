# tools/ext_a06/ — EXT-A06 测试套件实现

`run_ext_a06_tests.py` 为 EXT-A06（Excel A06 按组汇总透视表、关联图表系列引用、追加样本显式刷新）的 23 断言套件实现，纯标准库 + `editors.grid` 公开接口；只读 contracts/prestate/旧证据，不修改仓库证据/任务/夹具；无 GUI/Excel/WPS/网络/第三方依赖/外部桌面软件；合成数据只在内存，场景 JSON 只写全新 `--out-dir`。测试分组：B01–B05 边界/守卫静态/错误 Schema；P01–P05 透视分组/多键/类型排序/公式缓存/校验/幂等；C01–C03 关联图表系列/类别/数值/总计一致与校验；R01–R03 追加样本/编辑→stale→显式刷新/幂等与确定性；S01–S03 快照可选键/重开/撤销重做/PACT 信封；U01–U02 Unicode/0007/日期布尔空值/边界；A01–A02 能力 profile 与外部未验。薄入口为 `tests/ext_a06/run_tests.py`。
