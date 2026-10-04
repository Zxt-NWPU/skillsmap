# 规划、Wiki 编译与资源排序算法交接

版本：v1.0｜2026-10-04｜对应 B05、B07、B08。本文定义算法内部 JSON；不扩展 `packages/contracts/` 正式 schema，不规定业务数据库写入。

## 1. B05：`plan_next_actions(context)`

入口：`algorithms/src/skillsmap_algorithms/planning/api.py`。当前方法版本为 `planning-transparent-one-step-0.1.0`。输入由业务／模块适配层组装，至少包含：

```json
{
  "goal": "packages/contracts/schemas/skillsmap.schema.json 的 GoalSpec",
  "graph": "同 schema 的 SkillGraph 快照",
  "target_node_ids": ["goal-node-id"],
  "capability_state": {"verified_node_ids": [], "states": []},
  "available_resources": [],
  "diagnostic_candidates": [],
  "user_preferences": {"preferred_action_kinds": [], "declined_candidate_ids": []},
  "history_cursor": "截至本次请求的事件游标",
  "budgets": {"learning_minutes_remaining": 30, "system_call_budget_remaining": 2, "generated_node_budget_remaining": 4},
  "study_actions": [],
  "practice_actions": [],
  "clarification_candidates": [],
  "expansion_candidates": []
}
```

能力状态是对话 2／能力模块计算后的输入。适配现有 `build_learner_state` 时，将 `current_graph_targets` 中 `evidence_status: "verified_independent"` 映射为节点已验证；显式 `status: "verified"` 和 `verified_node_ids` 也可用。这里不从事件、帮助或回答重算能力分。其余状态一律保守看作未充分验证。诊断候选保留原 `candidate_id`、`coverage`、`related_goal_ids`、`expected_burden`、`basis` 和候选版本；成员 2 当前的候选不带 `node_id`，业务适配层可传 `diagnostic_node_mapping`，否则仅在完整 coverage 与单一图节点精确匹配时绑定，多义时退回澄清。规划器不评分答案、不生成第二套错因，也不覆盖候选身份。

顺序为：检查目标／图身份和目标边界 → 应用必要先修硬约束 → 为未满足条件保留学习、短检查或澄清动作 → 仅对可行候选按代理信号稳定排序。`prerequisite` 按基础到后继读取；无组边和 `all` 组逐项满足，`any` 组至少一个替代项满足或继续保留候选路线。`composition` 沿正式契约整体到部分方向保留为展开上下文；仅凭组成边不推断掌握状态或添加隐含硬先修。`application` 不进入默认必修队列。

候选动作包括 `learn`、`check`、`clarify`、`practice`、`expand`。若上游明确将动作标为 `risk_level: high|advanced`，规划器要求显式 `required_evidence_node_ids` 全部由能力状态标为 verified，否则挡下高风险动作并保留补学／澄清路径；不在本模块估计风险。用户学习分钟、系统调用数和新增节点预算是三个独立字段；拒绝检查不会被解释为失败，已拒绝候选从当轮候选中移除并保留其他退路。`expand` 只返回带父节点和节点预算的建议，不能改图、目标、事件或能力状态；正式图变更由图修订模块提案并由业务层接受。

返回内部结构含 `status`、按 `proxy_score` 排序的 `actions`、`selected_action`、`blocked_candidates`、`expansion_suggestions`、`warnings`、预算镜像、`history_cursor` 和 `method_version`。`proxy_components` 分解相关性、缺口、可检查性、偏好、归一成本和越界信号。它们只是选择次序的代理量，不是已证实的信息增益、校准风险或学习收益。硬约束不能由排序分抵消。缺目标时只澄清；超预算或成本未知且存在有限用户预算的动作会被挡下。

接口示例见 `data/fixtures/member-b-planning-cases.json`；比较用固定深度基线见 `algorithms/baselines/planning_fixed_depth.py`。权重只通过 `algorithms/configs/planning-core.json` 提供并在验证数据选择。先验方法为单步排序，MPC／束搜索独立开展，不属于当前入口。

## 2. B07：`compile_wiki(context)`

入口：`algorithms/src/skillsmap_algorithms/wiki_compilation/api.py`，方法版本 `wiki-deterministic-compiler-0.1.0`。输入包括授权后的 `events`、知识来源目录元数据、现有 Wiki 版本／条目、显式结构化 `candidates` 和业务层给出的 `authorization_context`。候选字段至少包含：

```json
{
  "candidate_id": "candidate-1",
  "claim_type": "event_summary|source_fact|error_hypothesis|correction",
  "claim_text": "source_fact/error_hypothesis/correction 的候选文字",
  "fact_key": "经复核的可选稳定事实键",
  "event_refs": [],
  "source_refs": [],
  "visibility": "private|domain",
  "owner_id": "private owner 或 null",
  "origin": "hand_written|model_generated",
  "correction_of": null
}
```

`event_summary` 由结构化事件字段确定性生成，并省略原始私有 note。`source_fact` 只有在来源人工核验、`is_current: true` 且 `reviewed_claim_ids` 明确覆盖该候选时，才成为有支持依据的提案；unreachable 来源拒绝。链接可达与内容已核验不同。`error_hypothesis` 不因模型解释或一次失败变成已确认错因；默认 `pending_human_review`。更正追加版本，引用旧条目，保留旧版。相同 event ID 先去重；不同载荷冲突时不择一。事件引用和知识来源引用始终分别列出，失效／缺失引用拒绝或待复核。

领域 Wiki 默认拒绝任何个人事件。只有业务层同时授予发布授权、用户同意和去标识复核后，才形成受限提案；私有审计引用不作为公开来源引用。私有 Wiki 要求请求授权用户、事件所有者和 Wiki 所有者一致。该模块不访问认证系统，不创建身份，也不写数据库。所有变化带原 Wiki 版本，仅为提案；确认、权限、版本冲突和回退由业务层执行。结构例见 `content/wiki/templates/wiki-entry.json` 和 `content/wiki/examples/wiki-patch-example.json`。普通摘要比较器只供离线实验，见 `algorithms/baselines/wiki_plain_summary.py`。

## 3. B07：`rank_resources(context)`

入口：`algorithms/src/skillsmap_algorithms/resource_ranking/api.py`，方法版本 `resource-ranking-transparent-match-0.1.0`。输入是目标节点、由业务／资源目录提供的正式 `ResourceCandidate`、范围映射及可选偏好／能力状态。因为共享 `ResourceCandidate` 暂无节点映射字段，内部输入用包装：

```json
{
  "resource": {"resource_id":"r1","url":"https://example.org","type":"article","platform":"Example","title":"Intro","difficulty":"unknown","quality_basis":[],"verification_status":"unverified","checked_at":null},
  "match_context": {"node_ids":["target-1"],"scope_terms":["basic HTML"],"required_foundation_node_ids":["html"]}
}
```

输出 `items` 包含原样的正式 `resource` 和并列的 `ranking` 内部包装，后者给出匹配分解、理由、可访问状态及单独的 `quality_observation`。规划器要从该排序结果反向绑定资源时，带上 `resource_rank_target_node_id`，或使用含 `match_context.node_ids` 的目录包装。`match_score` 只表示与当前目标／偏好的匹配代理；`quality_basis` 保持事实原文，不合成质量分。难度 `unknown` 不补猜；`reachable` 只表示核验时可访问；不可访问项降至末位或拒绝。重复 ID、非法 URL、schema 外字段会被拒绝。首批外部入口清单在 `content/sources/member-b-resource-seed.json`；核验时间和实际阅读范围均有记录，部分仅核标题和发布者，不能说已审阅全文。

## 4. 接入、超时和版本

三模块均为无网络、无模型、无持久化纯函数，输入快照必须由业务层授权。正常返回包含方法版本和警告；语义／引用／成本不足时在结果中明示 `needs_input`、`pending_human_review` 或拒绝原因，不吞掉已存在状态。调用器应记录 request ID、目标／图基线、历史截点、模块版本、调用预算和耗时。当前没有正式的 Wiki／路线契约，A 负责后续统一扩展 schema、示例和调用适配；不要把这里的内部字段直接加到正式对象。

## 5. 本轮统一核心实验入口

从仓库根目录运行 `python algorithms/evaluation/run_core_benchmark.py`。入口直接调用 `build_learner_state`、assessment `propose_checks`、`plan_next_actions` 和 `compile_wiki`，不内嵌第二套能力或诊断评分。它检查自述仍是 `self_reported`、assessment 候选 ID/coverage 原样抵达规划器、独立受信检查可映射为 `verified_independent`，并运行先修 `all/any`、application 可选、拒绝检查退路和三类预算场景。

固定深度、全量候选枚举、纯目标相关性和透明单步规划使用同一输入图与候选成本，由公共评测选择器施加同一累计预算；全量臂枚举已有图节点后再受限，不会暗中生成预算外节点。Wiki 将相同事件／来源快照送入普通摘要基线和当前编译 API，对比引用、冲突、更正与私有事件隔离。实验输入和结果分别见 `data/fixtures/member-b-core-benchmark-v1.json`、`artifacts/reports/<run-id>/report.json`。

对话 1、2 的实验入口由其各自负责。统一命令调用这两个入口并原样嵌入 stdout JSON，不复算指标；入口缺失时才读取声明 `experiment_namespace: "dialogue_1"` 或 `"dialogue_2"` 的归档报告，无任一种结果时显示 `not_run`。当前基线运行、消融与未运行项目见 `docs/算法设计/核心实验与消融方案.md`。
