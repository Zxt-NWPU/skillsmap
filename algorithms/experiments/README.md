# algorithms/experiments

实验输入和实验专用编排放在此目录；共享评测与报告入口位于 `algorithms/evaluation/`。

从仓库根目录复现规划基线比较、真实模块接线检查、Wiki 对照和单因素消融：

```powershell
python algorithms/evaluation/run_core_benchmark.py
```

当前可执行输入位于 `data/fixtures/member-b-core-benchmark-v1.json`。结果及完整输入快照写入 `artifacts/reports/<run-id>/report.json`。统一入口会调用对话 1、2 自有的 `run_graph_benchmark.py`、`run_memory_benchmark.py` 并保留原始 JSON；如果入口不可用，则接收归档报告中 `experiment_namespace` 为 `dialogue_1` 或 `dialogue_2` 的结果。公共 runner 不重算这些入口的指标。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。
