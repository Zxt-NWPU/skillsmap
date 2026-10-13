# algorithms/evaluation

当前（2026-10-11）：联网验收仅适配 `workbuddy/deepseek-v4.1-flash`。默认离线运行不读取私有 Settings、不访问网络；`run_extended_acceptance.py --live-fields --live-graphs` 必须显式启用，按所选案例在首个请求前计算图修正/字段调用上限。全量默认选择为12个字段案例、3个图案例，图重试上限按 `GRAPH_MAX_ATTEMPTS` 计算；代码默认6次时模型请求上限为 `12 + 3×6 = 30`，并允许最多4次明确启用的正文下载，搜索和自动重试均为0。真实执行报告记录当次Settings的精确上限、身份、尝试、失败、阻断、耗时和可用usage。

`run_goal_quality_acceptance.py --mode full-rounds --live` 对8个冻结案例的13条消息逐轮调用，预先固定上限13；`--validate-only`只做离线预检。两种入口均保存原始消息和失败，不把规则回退计为模型成功。人工语义标签仍待独立评审；机械检查不等于语义准确率。

历史记录：2026-10-09 `run_goal_quality_acceptance.py`消费8个新增冻结自然语言案例，默认离线；`--live`仅允许每例最后一轮一次真实文本调用，保存原始历史、合成采纳快照、请求成本与机械检查，0搜索/0业务写入。人工语义标签按用户要求暂缓，不将机械通过率写成语义准确率。

2026-10-09：新增run_extended_acceptance.py（冻结12字段/真实资料候选与明确调用上限）、prepare_domain_review.py（不自动做人工决定）、analyze_learning_pilot.py（无真实数据保持not_measured）。默认离线回归，不自动启用真实API。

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
not_run. Live WorkBuddy acceptance is available only through the explicitly
bounded runners above. The offline benchmark never loads provider settings or
invokes a model.

## Fairness audit and learning-pilot collection

`run_core_benchmark.py` also imports the pinned 2026-10-09 extended-acceptance
report through `fairness_audit.py`. This is a read-only historical reference;
it records its hash and cannot override current failures. The audit separates
repo-authored invariants from model outputs and human labels, checks paired
case IDs, requires an explicit per-row provider-success flag for model output (fallback skeletons are not generation successes), and marks body-level claim review `not_run` when reviewer decisions
are absent. It never rescales peer algorithms or calls a model.

The historical cached goal-field comparison is 12/12 for both full-history rules
and the bounded GLM method, and 8/12 for last-turn-only rules on authored state
invariants. It is not semantic accuracy. The historical model usage total
combines 12 field and 3 graph calls and is kept separate from the current
offline run. See the machine report and `docs/算法设计/核心实验与消融方案.md`
for exact costs and limits.

Generate the current pilot collection packet without creating participants:

```powershell
python algorithms/evaluation/analyze_learning_pilot.py
```

The report remains `not_measured` with an empty JSON/CSV template. The packet
contains a consent form template, 50-minute session script, paired transfer
tasks, blind scoring rubric and `learning-pilot-observation-v2` schema. Actual
rows require consent, pseudonymous IDs, randomization records, two blind human
review references, and per-arm request/token/time/failure/degradation fields.
Missing token or latency costs must be recorded as `not_measured`; the analyzer
does not generate synthetic participant rows and reports aggregates only.


收尾验收脚本：`run_b_closure_acceptance.py`；默认离线计划，显式live才有受限请求，来源与报告保留本地。

`run_active_diagnosis_benchmark.py`：离线运行上述冻结问题；报告只能写artifacts/reports，不读取配置或调用模型。弱对照不能当真实效果提升。
2026-10-13：`run_review_benchmark.py` 使用冻结六例，对比范围绑定复习与显式“每节点最新反馈、固定一天”。同一授权输入池，报告分别记录策略约束通过/失败；不是B规划对照或真实学习收益实验，默认0模型/搜索。当前运行结果及边界见[交接](../../docs/算法设计/范围绑定复习建议与B交接.md)。
