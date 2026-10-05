# algorithms/baselines

有来源说明的基线和适配，不能冒充原论文完整复现。`planning_relevance_greedy.py` 不重写规划硬约束，只在真实规划器投影出的相同可行动作池上按目标相关度稳定排序；`planning_fixed_depth.py` 保留固定深度枚举并参与同池深度优先比较；`resource_match.py` 使用相同有效候选和显式节点映射／范围词排序；`wiki_citation_only.py` 是离线候选编译器，引用、所有者、冲突和更正规则可独立切换，仅用于同输入单因素比较，不能写入。

结果是小规模软件行为比较，标签仍待领域人员复核，不支持学习效果、资源质量或泛化结论。统一入口另保留非同约束的全量／固定深度候选枚举诊断；这些结果不能归因于排序算法。完整逐例报告在 `artifacts/reports/<run-id>/report.json`；比较方案和限制见 `docs/算法设计/核心实验与消融方案.md`。
