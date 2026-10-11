# SkillsMap 学习规划

公开入口为 `api.plan_next_actions(context)`。算法只返回学习、检查、练习、澄清和局部展开提案，不改图、学习者证据或数据库。硬约束先于可解释代理分数；输出分数不是预期学习收益。

当前方法版本 `planning-transparent-one-step-0.2.0` 在解析必要先修的 `all`/`any` 路线时按完整路线累计成本。共享前置节点只计一次；`any` 分支在所有硬条件允许的路线中优先选成本较低的分支。若任何完整替代路线超预算，算法报告阻断原因，不把部分 OR 分支伪装成可执行完整路线。未知或非有限成本在有限时间预算下不会当成免费路线。

这一改动是有界确定性路线成本检查，不使用额外搜索、模型或路线枚举；不声称实现完整 MPC、强化学习或学习效果改进。

## 离线配对评测

旧核心基准的六个合成场景中，当前方法和同硬约束贪心目标覆盖代理均为 `11/15`。这是真实的平局结果，不能作为规划优势证据。新的 `data/fixtures/member-b-planning-ranking-v2.json` 保留旧数据，并加入有界路线替代、共享先修去重、正常正例、拒绝诊断回退、可选应用、版本不匹配和未知成本边界等案例。家族按 development、validation、holdout 隔离，但全体场景和预期均对作者可见，尚无独立专家标签或真实学习轨迹。

`algorithms/evaluation/run_planning_benchmark.py` 在每个场景调用正式规划入口一次，随后将同一投影候选池、同一历史/能力快照和相同的学习时间、调用数、新增节点预算交给简单贪心与当前排序、以及 evidence-gap 权重归零的消融。三者共享最终预算选择器。每案记录目标覆盖、学习动作覆盖、必要先修遗漏、预算超限、死路、不可执行原因、耗时、调用次数和配对差异。消融不增加生产开关或额外枚举成本。

从项目根目录离线运行：

```powershell
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONPATH='algorithms/src;apps/api/src;apps/api/tests;.'
& 'runtime/cache/ai-api-venv/Scripts/python.exe' algorithms/evaluation/run_planning_benchmark.py --fixture data/fixtures/member-b-planning-ranking-v2.json --config algorithms/configs/planning-ranking-v2.json
```

报告同时保留被引用的旧六案核心报告诊断，并标 `freshly_rerun=false`。旧指标将检查动作也视为目标覆盖，因此另列“仅学习动作”覆盖；检查完成不等于已学会先修。所有性能结果仅为合成软件行为代理，不能解释为用户掌握度或学习收益。
