# 资源排序

公开入口 `api.rank_resources(context)` 对给定 `ResourceCandidate` 排序。正式资源仍保持 `{"resource": ..., "ranking": ...}` 形状；节点映射、范围词和先修证据要求保存在内部 `match_context`，不会扩展共享资源契约。

当前排序版本为 `resource-ranking-transparent-match-0.3.0`。目标节点映射、范围覆盖、较弱的标题词重叠、当前有效且范围匹配的独立评分证据、类型/平台偏好和明确难度偏好是分开的信号。标题碰词不代替范围覆盖；未知难度不会从标题推断；质量依据和访问状态不会转成资源质量分。不可访问与重复 ID 候选会被拒绝并留下原因。

显式用户类型、平台和难度偏好只调整已经通过资源校验及访问准入的候选顺序，不能重新加入 unreachable 候选。路线必要先修和学习时间/系统调用/新增节点预算由规划器在生成动作前约束；资源排序不创建动作，也不越过规划器预算。

## 离线评测

`data/fixtures/member-b-resource-ranking-v2.json` 是已被查看和测试的探索性版本，不作为未触碰的 holdout。V3 最初扩展到六个目标领域，但第一次离线运行后审阅输入发现各领域复用了近乎相同的候选角色模板，所以保留为探索性结果，不能作为近重复隔离充分的确认性比较。当前统一入口使用 `data/fixtures/member-b-resource-ranking-v4.json` 与冻结配置 `algorithms/configs/graph-resource-ranking-v4.json`：六个目标家族分别位于 development、validation、holdout，候选干扰结构和标签剖面各自不同，每个主案例固定 `top_k=5` 且实际准入候选多于 5 个；另有无候选与全不可用两个边界案例。边界案例独立报告，不进入排序质量宏平均。holdout 对作者可见，因此不是盲测或独立验证集。

V4 在首次运行前冻结 `k`、现有权重、案例标签、拆分和指标。标签是作者编写的合成预期，尚无独立专家标注或真实学习结果。当前方法、`algorithms/baselines/resource_match.py` 简单基线，以及 scope/difficulty 两个单因子消融共用同一原始候选、生产准入、过滤后候选池、标签、`k`、指标与每臂本地调用预算。简单基线不接收难度偏好或能力证据；报告明示这项特征差异，结果不能证明所有特征都完全匹配。范围和难度消融仅在测试评测器中注入，不增加生产入口开关。

运行完整 V3：

```powershell
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONPATH='algorithms/src;apps/api/src;apps/api/tests;.'
& 'runtime/cache/ai-api-venv/Scripts/python.exe' algorithms/evaluation/run_resource_benchmark.py --fixture data/fixtures/member-b-resource-ranking-v4.json --config algorithms/configs/graph-resource-ranking-v4.json
```

报告保留每案输入、源码/数据/配置哈希、原始与可用池指标、指标分子分母、准入拒绝原因、同池配对差异、耗时和成本。分母为零时标 `not_applicable`。V2 仍可显式运行作探索性参考。此离线评测不访问合成 URL，不做模型、搜索或 HTTP 调用，不验证来源质量、真实链接可达性或学习效果。
