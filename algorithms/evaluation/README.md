# algorithms/evaluation

公共指标、按 owner/格式识别夹具、按案例家族／用户／任务／时间划分、同硬约束候选选择、Wiki 与资源指标、报告写入和对话 1、2 结果编排。此目录负责公共评测与汇总；peer 算法和评分通过其自有入口运行，不复制到这里。

从仓库根目录运行核心算法实验：

```powershell
python algorithms/evaluation/run_core_benchmark.py
```

报告写入 `artifacts/reports/<run-id>/report.json`。入口实际调用能力状态模块、assessment `propose_checks`、规划器、资源排序器和 Wiki 编译器；规划公平比较只改变已硬过滤动作池的排序，并给出固定深度优先、全池、纯相关性和当前方法。它调用 `run_graph_benchmark.py` 与 `run_memory_benchmark.py` 自有入口，适配各自报告格式并原样嵌入完整 peer JSON，不重算其指标。配置的子入口缺失、超时、非零、报告无效或 peer 显式失败时，顶层记录失败并返回非零退出码；明确未配置的可选入口才标记 `not_run`。历史报告不能覆盖本次入口失败。图实验生成及修订预期检查都参与退出码判断。独立夹具协议审计仍可运行：`python algorithms/evaluation/audit_fixtures.py`。

独立审计和核心实验复用 `validate_owner_fixture`，识别图回放的 `algorithm_input/expected` 与记忆回放的 `execution/expectations`。记忆格式只检查授权事件数组、图节点/边数组、带时区的历史截点（或 `recorded_at/server_sequence` 对象）、可信事件附带信息及期望对象；这些检查不会重算 owner 指标，也不把合成期望当作事实。坏格式仍交给对应 owner 格式检查，错误进入顶层 `failures`，两个入口均返回非零。图生成回放、描述性夹具和按家族划分保持支持。

失败传播测试在临时目录创建入口和 JSON 报告，实际读取文件并检查 `artifacts/reports` 路径边界；无需本机历史报告、模型请求或数据库。记忆 v2 协议只把当前方法 `failures` 作为本轮失败，对照方法的 `baseline_failures` 原样保留，单独出现时不会令核心实验失败。

基本模块串联检查：`python algorithms/evaluation/run_basic_smoke.py`。此入口使用显式手写结构记录和模拟的调用方审核、授权、作答观测，覆盖图生成与修订、评分到能力、路线更新、资源和 Wiki 的 14 项行为。不会执行用户代码、请求模型或写入业务存储；不代表全产品验收。

指标分母为零时返回 `not_applicable`；合成案例和手写相关性标签只验证软件行为。详细边界见 `docs/算法设计/数据与评测协议.md`。
# Graph generation and revision replay

Run the member B graph comparison from the repository root:

    python algorithms/evaluation/run_graph_benchmark.py

The command creates a unique artifacts/reports/<run-id>/ folder containing
graph-benchmark.json and README.md. Use --run-id to select a reproducible folder
name. Explicit --output paths must remain inside artifacts/reports/<run-id>/.

The offline benchmark shares one fixed candidate pool per case across ordinary
local modification, format/graph-shape validation, hard-constraint gate without
ranking, and the full constraint-plus-ranking method. It reports candidate
budgets, preview selection of positive cases, rejection and unsafe adoption,
pending review volume, risks, latency, denominators and failure cases.

All graph labels are repository-authored synthetic expectations awaiting
expert review. Candidate selection is not business acceptance; test providers
remain mock/pending. Whole-graph model generation and paid calls are marked
not_run. The public model provider is opt-in separately through documented
environment variables; the offline benchmark never invokes it.
