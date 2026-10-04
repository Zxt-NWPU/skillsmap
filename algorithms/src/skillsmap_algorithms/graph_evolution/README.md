# graph_evolution

提供 `api.propose_revision(context, *, provider=None)`、
`api.propose_revision_with_report(context, *, provider=None)`、
`api.validate_revision(base_graph, candidate, goal)`、
`api.analyze_revision(base_graph, candidate, goal)` 和
`api.classify_identity(old_node, new_node)`。

修订先做 schema、操作、ID、来源引用、图边和语义硬约束检查，再对可行候选
使用可解释规则分数排序。没有 provider 或明确用户候选时抛出
`CandidateUnavailable`，绝不生成空操作或伪知识。候选不写数据库，不接触或
迁移 learner events；NodeMapping 固定 `no_automatic_transfer`。

修订 provider 收到 `goal`、`boundary`、`current_graph`、焦点、请求和显式
`materials=[{source_ref, text}]`；不联网检索，也不接触 learner events。provider
自报 `claim_checks` 只进入内部审计报告，不能把语义提升为 passed。调用方可在
算法内部 context 单独提供 `reviewed_claims`（含复核者、claim、来源和依据摘要）
作为独立复核记录。输出 SourceRef 只能来自调用方给出的材料。
