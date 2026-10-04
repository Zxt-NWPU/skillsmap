# algorithms/src/skillsmap_algorithms/planning

透明单步路线与局部展开建议。公开入口为 `api.plan_next_actions(context)`；实现只返回提案，不写图或能力状态。分数是排序代理，硬约束先于排序。

输入、输出与限制见 [规划、Wiki 与资源算法交接](../../../../docs/算法设计/规划与Wiki算法交接.md)。当前是离线规则基线，不等同于已验证的学习规划效果。
