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

能力状态是对话 2／能力模块计算后的输入。将 `build_learner_state` 的完整输出直接作为 `capability_state` 传入，保留其 `current_graph_targets`，不在 B05 再推断、归一化或重算能力状态。规划器只读取 `evidence_status: "verified_independent"`（或兼容字段）作为已验证证据，其余状态保守处理。诊断候选保留原 `candidate_id`、`coverage`、`related_goal_ids`、`expected_burden`、`basis` 和候选版本；缺 `node_id` 时优先使用业务明确提供的 `diagnostic_node_mapping[candidate_id]`，否则仅在完整 `coverage` 与图上恰好一个节点的 coverage 集合完全相等时绑定，多义或无匹配退回澄清。拒绝检查会产生明确原因 `user_declined_diagnostic`，同时保留学习动作和原能力状态。规划器不评分答案、不生成第二套错因，也不覆盖候选身份。

顺序为：检查目标／图身份和目标边界 → 应用必要先修硬约束 → 为未满足条件保留学习、短检查或澄清动作 → 仅对可行候选按代理信号稳定排序。`prerequisite` 按基础到后继读取；无组边和 `all` 组逐项满足，`any` 组至少一个替代项满足或继续保留候选路线。`composition` 沿正式契约整体到部分方向保留为展开上下文；仅凭组成边不推断掌握状态或添加隐含硬先修。`application` 不进入默认必修队列。

候选动作包括 `learn`、`check`、`clarify`、`practice`、`expand`。若上游明确将动作标为 `risk_level: high|advanced`，规划器要求显式 `required_evidence_node_ids` 全部由能力状态标为 verified，否则挡下高风险动作并保留补学／澄清路径；不在本模块估计风险。用户学习分钟、系统调用数和新增节点预算是三个独立字段；拒绝检查不会被解释为失败，已拒绝候选从当轮候选中移除并保留其他退路。`expand` 只返回带父节点和节点预算的建议，不能改图、目标、事件或能力状态；正式图变更由图修订模块提案并由业务层接受。

返回内部结构含 `status`、按 `proxy_score` 排序的 `actions`、`selected_action`、`blocked_candidates`、`expansion_suggestions`、`warnings`、预算镜像、`history_cursor` 和 `method_version`。`proxy_components` 分解相关性、缺口、可检查性、偏好、归一成本和越界信号。它们只是选择次序的代理量，不是已证实的信息增益、校准风险或学习收益。硬约束不能由排序分抵消。缺目标时只澄清；超预算或成本未知且存在有限用户预算的动作会被挡下。

接口示例见 `data/fixtures/member-b-planning-cases.json`；固定深度、同硬约束目标相关性贪心见 `algorithms/baselines/planning_fixed_depth.py` 与 `algorithms/baselines/planning_relevance_greedy.py`。公平基线不复制约束：每例先调用当前规划器得到硬过滤后的共同动作池，之后对全部方法使用同一累计选择器，比较固定深度优先、全池稳定顺序、纯目标相关性和当前代理排序。三项预算分别是用户学习分钟、系统调用和新增节点。原始固定深度／全图候选展开另作为枚举诊断；它们没有共用约束投影，不能据此宣称排序改善。权重只通过 `algorithms/configs/planning-core.json` 管理。MPC／束搜索为条件研究，不属于当前入口。

## 2. B07：`compile_wiki(context)`

入口：`algorithms/src/skillsmap_algorithms/wiki_compilation/api.py`，当前编译器方法版本 `wiki-deterministic-compiler-0.2.0`。输入包括授权后的 `events`、知识来源目录元数据、现有 Wiki 版本／条目、显式结构化 `candidates` 和业务层给出的 `authorization_context`。候选字段至少包含：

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

领域 Wiki 默认拒绝任何个人事件。只有业务层同时授予发布授权、用户同意和去标识复核后，才形成受限提案；私有审计引用不作为公开来源引用。私有 Wiki 要求请求授权用户、事件所有者和 Wiki 所有者一致。该模块不访问认证系统，不创建身份，也不写数据库。所有变化带原 Wiki 版本，仅为提案；确认、权限、版本冲突和回退由业务层执行。结构例见 `content/wiki/templates/wiki-entry.json` 和 `content/wiki/examples/wiki-patch-example.json`。离线评测比较普通摘要、引用／所有者门基线 `wiki_citation_only.py` 与完整当前编译器。前者不解析冲突或更正历史，不能作为持久化 writer。

## 3. B07：`rank_resources(context)`

入口：`algorithms/src/skillsmap_algorithms/resource_ranking/api.py`，方法版本 `resource-ranking-transparent-match-0.1.0`。输入是目标节点、由业务／资源目录提供的正式 `ResourceCandidate`、范围映射及可选偏好／能力状态。因为共享 `ResourceCandidate` 暂无节点映射字段，内部输入用包装：

```json
{
  "resource": {"resource_id":"r1","url":"https://example.org","type":"article","platform":"Example","title":"Intro","difficulty":"unknown","quality_basis":[],"verification_status":"unverified","checked_at":null},
  "match_context": {"node_ids":["target-1"],"scope_terms":["basic HTML"],"required_foundation_node_ids":["html"]}
}
```

输出 `items` 保留 `{ "resource": ..., "ranking": ... }` 包装，`resource` 是原样正式对象，`ranking` 给出匹配信号、理由、可访问状态及单独的 `quality_observation`。调用时显式传 `target_node_id`；节点对应关系放在目录包装的 `match_context.node_ids`，不猜标题身份，不把映射塞进正式对象。规划器绑定已排序资源时传 `resource_rank_target_node_id` 或保留该包装。`match_score` 只表示与当前目标／偏好的匹配代理；`quality_basis` 保持事实原文，不合成质量分。难度 `unknown` 不补猜；`unverified` 不改成已访问，`reachable` 也只表示核验时可访问。重复 ID、非法 URL、schema 外字段会被拒绝。资源基线 `resource_match.py` 使用相同的有效候选池，只按显式节点映射和范围词重合排序，不把访问状态、难度或质量标签用作相关性。首批外部入口清单在 `content/sources/member-b-resource-seed.json`；核验时间和实际阅读范围均有记录，部分仅核标题和发布者，不能说已审阅全文。

## 4. 接入、超时和版本

三模块均为无网络、无模型、无持久化纯函数，输入快照必须由业务层授权。正常返回包含方法版本和警告；语义／引用／成本不足时在结果中明示 `needs_input`、`pending_human_review` 或拒绝原因，不吞掉已存在状态。调用器应记录 request ID、目标／图基线、历史截点、模块版本、调用预算和耗时。当前没有正式的 Wiki／路线契约，A 负责后续统一扩展 schema、示例和调用适配；不要把这里的内部字段直接加到正式对象。

## 5. 本轮统一核心实验入口

从仓库根目录运行 `python algorithms/evaluation/run_core_benchmark.py`。入口直接调用 `build_learner_state`、assessment `propose_checks`、`plan_next_actions`、`rank_resources` 和 `compile_wiki`，不内嵌第二套能力、诊断或质量评分。它检查自述仍是 `self_reported`、assessment 候选 ID/coverage 原样抵达规划器、独立受信检查可映射为 `verified_independent`，并运行先修 `all/any`、application 可选、拒绝检查退路和三类预算场景。

规划主比较中，固定深度优先、全可行池稳定枚举、纯目标相关性贪心和当前规划器都在同一次硬约束投影的相同候选及三项预算上选择。另有六个接线／边界／预算场景逐例记录实际状态来源、诊断来源、候选拒绝原因、分母、输入哈希和耗时。未约束的全量／固定深度枚举仅是补充诊断。Wiki 将同一事件／来源／候选和授权输入送入普通摘要、引用门控和当前编译 API，对比缺引用、冲突、更正和私有事件隔离。资源排序将同一显式 target mapping 和候选池送入两种排序方法；相关性为手写待审理由，资源质量分为 `not_applicable`。实验输入和结果分别见 `data/fixtures/member-b-core-benchmark-v1.json`、`artifacts/reports/<run-id>/report.json`。

对话 1、2 的实验入口由其各自负责。统一命令调用这两个入口并原样嵌入本次 stdout JSON，不复算指标；已配置入口缺失、超时、非零退出、无效 JSON 或 peer 声明失败都会标成顶层失败并返回非零。本次失败不会被历史成功报告遮盖；入口明确未配置才是 `not_run`。当前运行、owner 消融、失败与待审项目见 `docs/算法设计/核心实验与消融方案.md`。

## 6. 给主控的接线示例

以下是内部适配示例，不改变共享契约。目标图与授权上下文由业务层提供；能力状态和诊断候选直接消费各自 owner 的公开输出。

```python
learner_state = build_learner_state(learner_context)
diagnostic_candidates = propose_checks(assessment_context)

planner_context = {
    "goal": goal,
    "graph": graph,
    "target_node_ids": [target_node_id],
    # 直接传 owner 输出，保留 current_graph_targets，不重算能力状态。
    "capability_state": learner_state,
    # 原候选对象原样传入，保留 candidate_id、coverage、basis 和版本。
    "diagnostic_candidates": diagnostic_candidates,
    # 仅当业务有明确映射时填写；否则规划器只做完整 coverage 的唯一精确匹配。
    "diagnostic_node_mapping": {"diagnosis-id": "graph-node-id"},
    "budgets": {
        "learning_minutes_remaining": 30,
        "system_call_budget_remaining": 2,
        "generated_node_budget_remaining": 4,
    },
}
plan = plan_next_actions(planner_context)
```

资源目录包装要将身份映射放在 `match_context.node_ids`，并把排序结果整体交给规划器；正式资源对象仍保持共享 schema：

```python
ranked_resources = rank_resources({
    "target_node_id": target_node_id,
    "target_node": target_node,
    "available_resources": [{
        "resource": resource_candidate,
        "match_context": {
            "node_ids": [target_node_id],
            "scope_terms": ["CSS", "layout"],
            "required_foundation_node_ids": ["html-basics"],
        },
    }],
    "capability_state": learner_state,
})
planner_context["resource_rank_target_node_id"] = target_node_id
planner_context["available_resources"] = ranked_resources["items"]  # 保留 {resource, ranking}
plan = plan_next_actions(planner_context)
```

Wiki 调用时学习事件引用和知识来源引用分开传入；授权决定由业务层提供。编译器只返回待审提案，不写业务存储：

```python
wiki_proposal = compile_wiki({
    "events": authorized_learning_events,
    "knowledge_sources": reviewed_source_records,
    "existing_wiki": current_wiki_snapshot,
    "candidates": wiki_candidates,
    "authorization_context": authorization_context,
})
```

`event_refs` 只放学习事件 ID，`source_refs` 只放知识来源 ID。Wiki 编译结果里的 `evidence_refs.learning_event_ids` 与 `evidence_refs.knowledge_source_ids` 也始终分开；所有更正、冲突及私有可见性结果都等待业务审核。

## 7. 对话 3：分层模块组合与失败协议验收

验收分成 A 直连接口与 B 内部组合两层，不能互相代替。A 直连只通过 A 已有的真实 `MemberBAlgorithmAdapter` 测试来核对 `clarify`、`propose` 和契约形状；它检查的是当前适配器边界，不代表登录账户、真实授权存储或线上服务已完成。本轮没有改 A、正式契约、图／检查／账本实现或 peer 实验入口。

B 内部组合回归位于 `algorithms/tests/test_member_a_module_wiring.py`。它用 schema validator 检验 `GoalSpec`、`SkillGraph`、`Check`、`AnswerRequest`、`AssessmentOutcome`、`LearnerEvent` 与 `ResourceCandidate`，并按 owner 输出依次调用真实账本 API、`propose_checks`、`rank_resources`、`plan_next_actions` 与 `compile_wiki`。规划器直接消费账本的 `current_graph_targets`：自述仍为 `self_reported`，独立服务器侧检查才成为 `verified_independent`；诊断用显式 `diagnostic_node_mapping`，候选 ID 与 coverage 原样保留。正式图包含必要 all 先修、可择一 any 组、可选应用关系及边界外节点；拒绝检查后仍保留学习动作和原证据。资源映射通过 `match_context.node_ids` 进入，排序包装保持 `{resource, ranking}`，未知难度、未核验可访问性和未知质量依据均不补值。

Wiki 回归只将已授权事件、审核来源和当前候选传给编译器。它核对事件引用和知识来源引用分别落位、缺失引用／冲突 ID 被拒绝、旧条目更正以新版本提案追加、私有所有者不匹配和无同意／去标识审查的个人事件不能进入领域 Wiki。账本保留授权事件原文供审计；Wiki 提案不复制私有 note。测试持有的另一个用户事件不会进入账本或 Wiki 的授权输入索引。这是模拟的本地组合测试，不是账号隔离服务验收。

统一评测按输入结构识别 peer 夹具格式：图 owner 的 `algorithm_input`／`expected` replay、记忆 owner 的 `execution.authorized_events/current_graph/history_cutoff` replay，以及共享描述型 envelope 分别走对应识别路径，不用 `source_kind` 推断字段协议。记忆 v2 的 `failures` 由 owner 产生；core 只复制当前方法失败，不重算其指标。`baseline_failures` 保留在原始报告及 `memory_failure_protocol` 中，但不改变 peer 或 core 退出码。旧版 memory 报告继续兼容；本轮故障回归覆盖 v2 当前方法故障、基线单独故障、非零退出、格式不完整、超时、无效 JSON、历史成功不遮盖当前失败及顶层 CLI 返回码。

对话 3 适配阶段的历史记录：当时 planning（10）、Wiki（9）、resource ranking（4）、benchmark failure protocol（12）、内部组合（1）、evaluation core（9）、共享 contract（8）、A 实际 adapter（14）和 A graph adapter 兼容（5）项通过，完整 owner 实验留给总控执行。随后总控已实跑 v2 与统一实验；最新状态见下节。内部合成样例通过、格式识别通过和单元回归通过均不代表真实用户效果或账号服务上线。

## 8. 2026-10-05：自包含失败测试与统一格式校验

memory v2 故障测试已用临时目录与真实 JSON 读写，保留当前失败/弱基线区分和 CLI 传播断言，不依赖本机历史 `artifacts`。新增路径越界、缺报告及坏 JSON 回归。独立 audit 与 core 复用 `validate_owner_fixture` 检查图/记忆回放输入形状；坏格式和家族切分失败进入报告 failures。记忆算法与指标继续由 owner 执行，形状校验不重新评分；结构化历史截点和仅生成回放格式保持兼容。

总控 242 项算法、14 项 A adapter、8 项契约、14 项 basic smoke 全通过；独立审计和完整 core 当前/夹具失败均为 0，两个 owner 子入口实际执行并聚合。统一状态仍包含弱基线缺陷及 8 项未执行研究/消融。真实账号规划、Wiki/资源服务与模型调用仍未接入，详见 [A 与 B 当前问题清单](A与B当前问题清单.md)。

## 9. 2026-10-11：Wiki 生命周期纯算法与版本协议

本节是 B 的内部协议补充；原 `compile_wiki(context)` 入口保持兼容。算法包没有存储、事务或发布能力，四个生命周期入口为：

```python
from skillsmap_algorithms.wiki_compilation import (
    compile_wiki,
    validate_wiki_snapshot,
    validate_wiki_proposal_binding,
    propose_wiki_invalidation_updates,
    propose_wiki_restore,
)
```

### 当前快照和编译输入

新的服务调用使用：

```python
wiki_snapshot = {
    "wiki_id": "wiki-user-a",
    "owner_id": "user-a",             # domain Wiki 使用服务器定义的域身份
    "visibility": "private",          # private | domain
    "version": 4,                      # 非负整数
    "history_cutoff": "2026-10-11T12:00:00Z",
    "items": current_items,
    "applied_proposal_ids": [],         # 可选，幂等记录
}
proposal = compile_wiki({
    "wiki_snapshot": wiki_snapshot,
    "base_wiki_version": 4,
    "history_cutoff": wiki_snapshot["history_cutoff"],
    "events": authorized_events,
    "knowledge_sources": authorized_source_versions,
    "candidates": explicit_candidates,
    "authorization_context": current_server_authorization,
})
```

`validate_wiki_snapshot` 要求身份、owner、visibility、Wiki version、带时区截点及 items。当前 item 具有稳定 `item_id`、正数 item `version`、status、匹配 visibility/owner、以及分离的事件和来源引用。重复/冲突 item ID 会阻断整次新协议调用。编译的 `base_wiki_version` 必须等于授权快照 version；历史截点必须完全一致。截点之后或缺失合法 `recorded_at`/`occurred_at` 的事件不进入编译依据，引用它们的候选不会被接受。

追加提案包含稳定 `proposal_id`、`candidate_id`、`wiki_id`、`wiki_owner_id`、`base_wiki_version`、`history_cutoff`、来源/事件版本绑定和更正基线 `supersedes_item_id/supersedes_item_version`。源数据未提供版本时记成未知，不会推定原内容仍然相同。`validate_wiki_proposal_binding(proposal_item, current_wiki)` 会比较提案与当前授权快照：版本旧为 `expired`；未来版本、身份不符、并发事实冲突或更正目标变化为 `conflict`；完全一致才 `accepted`。`accepted` 仍需 A 权限检查、人工审核、幂等和事务重验，且 `write_performed=false`。

### 失效、暂停、撤回、恢复

`propose_wiki_invalidation_updates(current_wiki, events=..., knowledge_sources=..., authorization_context=...)` 将事件更正、显式撤销/失效、来源内容版本变化、重复冲突身份分别报告，并给出 `pause_for_review`、`pause_and_recompile` 或 `propose_withdrawal`。旧 Wiki item、旧 evidence refs 和版本历史不覆盖。来源/事件 ID 本轮快照没有提供时明确作为 unknown/refresh required；未确认撤销不触发删除或撤回。

`propose_wiki_restore(current_wiki, item_id, base_wiki_version, events, knowledge_sources, authorization_context)` 仅对 paused/suspended/withdrawn/retired/invalidated 项提恢复建议。它核当前权限、Wiki 和条目版本、原始依据当前状态和内容版本、现行更正冲突，以及公共条目引用个人事件时当前仍有效的 consent/de-identification。缺引用为 `needs_input`；明确撤销/失效或 consent revoked 为 `blocked`；冲突为 `conflict`；依据改版为 `needs_review`。`proposal_ready` 只提议追加一个 `pending_human_review` 新版本，不恢复之前审核通过状态。

### A 的保存/审核顺序

1. 在登录用户/域授权上下文中加载完整当前 snapshot、来源当前版本与截点内的事件。不要从浏览器或模型中信任 owner、可见性、version、consent 或 current 标记。
2. 调 `compile_wiki` 生成 proposal 并展示引用分组、冲突、状态、history cutoff 和 base version；提案生成不等于写入。
3. 用户/领域审核后，在锁定事务中重新载入 Wiki，调用 `validate_wiki_proposal_binding`，再核 owner、发布权限、事件/来源当前版本、consent、幂等 `proposal_id` 和 `supersedes_item_version`；追加新 item 版本，保留旧 item。
4. 事件更正/来源撤销触发失效扫描时，A 对 `propose_wiki_invalidation_updates` 返回逐项展示；由 A 的权限/审核操作决定是否以新版本 pause/withdraw，不能直接改写/删除旧历史。
5. 恢复先调用 `propose_wiki_restore` 并展示当前来源/冲突。只有 current authorization、current consent、人工复核和事务版本检查都再次通过后，A 才能追加 pending restore 版本。已撤销的个人数据同意不能靠恢复旧 item 重置。

### 已交付/未交付

B 已交付纯函数、兼容的 `compile_wiki` 扩展、协议 fixture `data/fixtures/member-b-wiki-lifecycle-v2.json` 与回归。旧调用仍可得到历史兼容输出，但缺完整 `wiki_snapshot` 的旧提案无法通过新生命周期绑定校验。A 仍要实现持久化的 `wiki_id/owner_id/visibility/version/history_cutoff`、条目 item/version、source/event content-version、proposal ID 幂等记录、锁和事务、人工审核决定、状态展示，以及 pause/withdraw/restore 的审计历史。共享 schema 未改。模拟样例不验证领域知识质量；没有人工标签就不能报告语义准确率或已审阅。
