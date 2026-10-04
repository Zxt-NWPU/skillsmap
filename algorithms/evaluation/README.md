# algorithms/evaluation

公共指标、夹具验证、按案例家族／用户／任务／时间划分、同预算候选选择、Wiki 协议指标、报告写入和对话 1、2 结果编排。此目录负责公共评测与汇总；peer 算法和评分通过其自有入口运行，不复制到这里。

从仓库根目录运行核心算法实验：

```powershell
python algorithms/evaluation/run_core_benchmark.py
```

报告写入 `artifacts/reports/<run-id>/report.json`。入口实际调用能力状态模块、assessment `propose_checks`、规划器和 Wiki 编译器；它会调用 `run_graph_benchmark.py` 与 `run_memory_benchmark.py` 自有入口并原样嵌入结果。配置的子入口缺失、超时、返回非零或报告无效时，顶层记录失败并返回非零退出码；明确未配置的可选入口才标记 `not_run`。历史报告不能覆盖本次入口失败。图实验生成及修订预期检查都参与退出码判断。独立夹具协议审计仍可运行：`python algorithms/evaluation/audit_fixtures.py`。

基本模块串联检查：`python algorithms/evaluation/run_basic_smoke.py`。此入口使用显式手写结构记录和模拟的调用方审核、授权、作答观测，覆盖图生成与修订、评分到能力、路线更新、资源和 Wiki 的 14 项行为。不会执行用户代码、请求模型或写入业务存储；不代表全产品验收。

指标分母为零时返回 `not_applicable`；合成案例和手写相关性标签只验证软件行为。详细边界见 `docs/算法设计/数据与评测协议.md`。
