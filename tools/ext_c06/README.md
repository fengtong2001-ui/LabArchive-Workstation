# tools/ext_c06/ — EXT-C06 测试套件实现

`run_ext_c06_tests.py` 为 EXT-C06（Prism C06 多图组合布局、误差线、显著性标记、纯矢量 SVG 导出）的 23 断言套件实现，纯标准库 + `editors.prism` 公开接口；只读 contracts/prestate/旧证据，不修改仓库证据/任务/夹具；无 GUI/网络/第三方依赖/外部桌面软件；合成数据只在内存，场景 JSON 只写全新 `--out-dir`。测试分组：B01–B05 边界/守卫静态/错误信封；L01–L03 多图布局与来源绑定；E01–E05 误差线定义/SD·SEM/像素映射/错误校验；S01–S02 显著性括号与校验；V01–V03 SVG 合法性/纯矢量/几何一致/宽度缩放/确定性；R01–R02 快照撤销；U01–U02 Unicode/边界；A01 C06 能力 profile 与外部未验报告。薄入口为 `tests/ext_c06/run_tests.py`。
