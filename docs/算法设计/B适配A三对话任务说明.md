# B 适配 A：三对话执行说明

日期：2026-10-05。工作目录：`D:/Code/AIC/skillsmap`。本文件保留当时以 main `b30ffb0` 为基准、由用户转发给三个对话的任务说明。该轮任务已经执行，以下正文是历史分配，不是当前待执行指令。当前代码已更新，完成情况和新问题以 [A 与 B 当前实现审查与待办](A与B当前实现审查与待办.md) 为准。

## 共同边界

- A 已完成账号业务和图候选接入，本轮由 B 兼容 A 的现有调用。
- 只在自己的 B 文件范围工作。`apps/`、`packages/contracts/`、`deploy/`、迁移、AGENTS、需求基线及前端全部只读。
- 不删除 B 已有能力、增强参数、对照、夹具、研究模块；不降为固定演示树。
- 不提交、推送、拉取、建分支、重置、清理或撤销别人的改动。多人共享同一工作目录。
- 根任务维护本文件、未接入清单和 A 复核报告；三个对话只提交工作总结，不能同时改这些文件。
- 默认无网络/模型调用，模拟输入只用于测试。无配置、未执行、失败及待复核如实记录。
- 三人结束后由总控统一回归，不要各自并发运行会刷新同一个正式记忆对照报告的完整 core benchmark。

## 统一失败协议

对话 2 的记忆报告保留旧数据，新增 report_version=member-b-memory-report-v2、current_method=scope_evidence_ledger、status、failures、baseline_failures。status 为 completed 或 completed_with_failures。failures 只记录当前账本失败，baseline_failures 单列弱基线缺陷。

对话 3 按 owner 报告消费该协议，不重新计算策略结果；兼容旧报告处理，不把弱基线的 failure_reasons 或失败状态当作当前算法失败。当前方法失败：记忆 CLI 和统一 CLI 均退出非零；只有弱基线缺陷时允许当前方法通过。两人必须同时补正反故障回归。

## 对话 1：目标与图，兼容 A 的现有调用

下面整段可以直接转发：

```text
你负责 SkillsMap 成员 B 的目标与图模块。本轮目标：不改 A，让现有 A 图调用与本地 B 增强兼容；保留增强，不提交。

项目：D:/Code/AIC/skillsmap；A main 为 b30ffb0。SkillsMap 是目标驱动的技能地图，图候选由 B 生成，A 负责授权、数据库、用户预览/接受/否决和版本事务。模型资料未复核时，候选必须 pending，不能伪装 passed。

先读：
1. D:/Code/AIC/skillsmap/AGENTS.md
2. D:/Code/AIC/skillsmap/docs/算法设计/A与B当前实现审查与待办.md
3. D:/Code/AIC/skillsmap/docs/算法设计/图生成与修订算法交接.md
4. D:/Code/AIC/skillsmap/artifacts/reports/20261004-143540-member-b-core-benchmark/review.md
5. 只读 A 的 apps/api/src/skillsmap/integrations/member_b_algorithm.py、services/business.py、tests/test_member_b_adapter.py，以及 packages/contracts 的正式 schema。

你的代码范围：
- algorithms/src/skillsmap_algorithms/goal_understanding/
- algorithms/src/skillsmap_algorithms/graph_generation/
- algorithms/src/skillsmap_algorithms/graph_evolution/
- 对应现有测试、配置、prompts、run_graph_benchmark.py、图 fixture 和图交接文档
- 可新增 algorithms/tests/test_member_a_graph_compatibility.py
不得改 A、检查/账本、run_memory_benchmark.py、run_core_benchmark.py、根任务拥有的基本 smoke 和两个本轮总控文档。

任务一：修复回退兼容。
A 的 _rollback 已从服务端授权历史图生成 proposal，把 source_versions 放在 proposal 内。B 现在要求它等于顶层 context.source_versions，A 没有传这个字段，所以现有回退测试失败。
在 B 内部处理三条路径：
1. context 明确包含 source_versions（包括空列表）时，它具有优先权，raw 必须严格一致。
2. provider 存在时，保持严格校验；模型不能自报历史版本或靠 kind=rollback 触发兼容。candidates envelope 里的每项也遵守此规则。
3. 仅 provider=None、context.kind=rollback、raw 来自 context.proposal、顶层完全缺 source_versions 时，可兼容 A 的非空历史列表。列表恰好一条同目标记录，字段只有 goal_id/goal_version/graph_version，版本是非 bool 的正整数；历史图版本小于当前图版本，历史目标版本不大于当前目标版本。
没有或空版本列表的旧 B 回放保留旧行为，不删除、不补造来源。显式空顶层不能被 proposal 覆盖。manual/expand/merge 不能借用兼容分支。
来源版本只进入候选元数据，不能把 semantic 自动提为 passed。B 没拿到完整 target_graph，不能读数据库或宣称已核实历史存在/操作与历史逐项一致。来源缺失、目标越界和图操作错误仍必须被检查。

任务二：修复目标草案证据。
当前 _evidence_supports 的双向子串匹配会接受用户“不会JavaScript”对应草案“会JavaScript”，或用“HTML”引用支持编造 CSS/JS/深度学习基础。保留模型增强，但对完整陈述、否定及包含/排除角色做保守检查。证据不确定则保留 unknown 并追问。仅删除反向包含分支不足以修复否定问题。

任务三：验证真正 A 调用。
读取并调用实际 MemberBAlgorithmAdapter，验证 initial、expand、manual、rollback、内部 clarify 原有行为；不在 B 测试里复制一个假 A adapter。正式返回须通过既有 Clarification/PatchCandidate；增强的分析报告不加到 DTO 未知字段。
无 provider 的 initial 仍 source_missing/pending，expand 仍明确不可用；未复核 manual/rollback 不能变成自动正式接受。输入 goal/graph/events 深拷贝前后相同。
补正常、当前/未来/跨目标版本、bool/缺字段/多条版本、模型伪造版本、显式空顶层、来源缺失和目标证据负面回归。保留 all/any、required/optional 和范围信息，不因 A 当前显示缺陷删减语义。

验证（在 D:/Code/AIC/skillsmap）：
python -m unittest discover -s apps/api/tests -p test_member_b_adapter.py -v
python -m unittest discover -s algorithms/tests -t algorithms -p test_goal_understanding.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_graph*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_member_a_graph_compatibility.py
python -m unittest discover -s tests/contracts -p test_*.py
A 现有 14 项应全部通过，不能改 A 测试使其通过。依赖不足或未执行如实说明。

完成后回复：改了哪些绝对路径、如何兼容旧调用且保留严格模型路径、测试命令/实际数量、未执行项和仍需 A 后续接入的部分。不要提交、推送或修改其他对话文件。
```

## 对话 2：检查与能力，适配正式业务数据

下面整段可以直接转发：

```text
你负责 SkillsMap 成员 B 的 assessment 和 learner_modeling。本轮只调整 B 来适配 A 的现有数据形状；A 暂时不改，B 增强不删，不提交。

项目：D:/Code/AIC/skillsmap；A main b30ffb0。A 当前保存真实账号自述，尚没有账号出题/评分服务，也没有调用 B 账本生成当前能力。你的结果是可接入的 B 模块与内部回放，不是已经上线的用户学习闭环。

先读：
1. D:/Code/AIC/skillsmap/AGENTS.md
2. D:/Code/AIC/skillsmap/docs/算法设计/A与B当前实现审查与待办.md
3. D:/Code/AIC/skillsmap/docs/算法设计/能力记忆与检查算法交接.md
4. D:/Code/AIC/skillsmap/artifacts/reports/20261004-143540-member-b-core-benchmark/review.md
5. 只读 packages/contracts/schemas/skillsmap.schema.json、apps/api/src/skillsmap/services/business.py 的 self_report、api/application.py 的事件接口。

你的代码范围：
- algorithms/src/skillsmap_algorithms/assessment/
- algorithms/src/skillsmap_algorithms/learner_modeling/
- 对应测试/config、data/fixtures/member-b-memory-cases.json
- algorithms/evaluation/run_memory_benchmark.py
- docs/算法设计/能力记忆与检查算法交接.md、能力记忆对照报告.md
- 可新增 algorithms/tests/test_member_a_learner_compatibility.py、test_memory_failure_propagation.py
不得改 A、正式契约、图模块、run_core_benchmark.py、基本 smoke 或总控文档。

任务一：正式业务形状兼容。
使用已有 adapt_business_assessment_input/grade_business_answer 和 adapt_business_learner_context/build_learner_state_from_business，不另建一套冲突协议。
从正式 Check、AnswerRequest、LearnerEvent、SkillGraph 做真实字段适配。LearnerEvent 没有 graph_version，不能把当前图版本伪造成事件原始版本。现有账本结果是内部状态，正式 schema 没有完整 LearnerStatePatch，不能冒充已存在的公共服务。
answer/help_used 来自正式请求；可信帮助观测和私有 rubric 只能从独立 server 参数传入。用户 none_reported 或 forged trusted 字段不能证明独立完成，未知就保持 unknown。server_trusted_event_ids/order/scope_map 不能从浏览器事件体推导。
授权和数据查询仍由 A 的未来服务负责；B 只能消费调用者已经授权的数据，不自行连接数据库。

任务二：用 A 能保存的事件验证账本。
补同节点同 capability_id、旧覆盖 tags+forms、新覆盖 tags 并 supersedes=old 的正式合法输入：保留两条审计历史，但当前完整节点不能继续因旧自述被认定已会；新窄范围只影响其实际覆盖。再覆盖重放、空身份、历史截点、图版本改变、回退保留和不匹配范围。
只改 B 的当前状态计算/适配；A 展示层忽略更正的问题本轮不修。不得删除旧事件、复制父节点状态到全部子节点或按标题迁移能力。
提供正式 Check/AnswerRequest 评分样例和诊断候选说明，区分 AssessmentOutcome、建议 Check 和服务端持久事件；不要伪造 A 已发放检查或已落库评分。

任务三：修复记忆子实验失败信号，与对话3使用固定协议。
evaluate_fixture 保留 summary/cases/policy_names 和每例 failure_reasons。完整报告新增：
report_version=member-b-memory-report-v2
current_method=scope_evidence_ledger
status=completed 或 completed_with_failures
failures=只属于当前 scope_evidence_ledger 的实际约束失败，每条含 case_id/policy/constraint/expected/actual
baseline_failures=其他两种弱基线的比较缺陷
main 返回 int，脚本 SystemExit(main())；当前方法失败退出1，通过退出0。CLI 摘要同步状态/失败数，保存完整 owner 报告。
不得把所有策略的 failure_reasons 合成当前方法失败。不要修改第三人 core，他按你的协议消费，不重新评分。
补故障注入：当前账本错误必须失败；只有弱基线缺陷时必须允许当前方法通过。测试不要覆盖正式对照报告或运行真实用户数据。

验证（在 D:/Code/AIC/skillsmap）：
python -m unittest discover -s algorithms/tests -t algorithms -p test_assessment*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_memory*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_member_a_learner_compatibility.py
python -m unittest discover -s tests/contracts -p test_*.py
完整 memory CLI 本轮由你单独执行一次，记录真实失败数和路径；与总控/对话3避免同时刷新正式对照报告。

完成后回复：改动绝对路径、正式业务输入/输出样例、sidecar来源边界、失败协议字段、实际测试和未执行事项、仍待A接入的服务。保留 BKT 默认关闭及未校准标记，不训练条件不满足的研究模型，不提交或推送。
```

## 对话 3：模块组合与统一验收

下面整段可以直接转发：

```text
你负责 SkillsMap 成员 B 的 planning、wiki_compilation、resource_ranking 和统一实验。本轮根据现有 A 接口整理 B 组合与兼容验收；A 暂时不改，B 多出的能力保留，不提交。

项目：D:/Code/AIC/skillsmap；A main b30ffb0。A 已调用 B 图候选，尚未调用账本/规划/Wiki/资源排序，也没有这些模块的完整账号服务。你的内部组合结果不能标成已上线产品。

先读：
1. D:/Code/AIC/skillsmap/AGENTS.md
2. D:/Code/AIC/skillsmap/docs/算法设计/A与B当前实现审查与待办.md
3. D:/Code/AIC/skillsmap/docs/算法设计/规划与Wiki算法交接.md
4. D:/Code/AIC/skillsmap/artifacts/reports/20261004-143540-member-b-core-benchmark/review.md
5. 只读 A MemberBAlgorithmAdapter、apps/api/tests/test_member_b_adapter.py、packages/contracts 的 schema；只读前两人的公开 B 入口与本轮失败协议。

你的代码范围：
- algorithms/src/skillsmap_algorithms/planning/、wiki_compilation/、resource_ranking/
- 对应 tests/baselines/configs
- algorithms/evaluation/core.py、audit_fixtures.py、reporting.py、splits.py、run_core_benchmark.py
- algorithms/tests/test_benchmark_failures.py、test_member_b_baselines.py
- core-benchmark.json、member-b-core-benchmark-v1.json 和核心实验/规划Wiki交接
- 可新增 algorithms/tests/test_member_a_module_wiring.py、data/fixtures/member-b-a-interface-cases.json
不得改 A、图/检查/账本的实现、run_graph_benchmark.py、run_memory_benchmark.py、基本 smoke 或总控文档。

任务一：分层验收，不替 A 实现服务。
第一层记录实际 A adapter 对 B 的现有调用是否兼容，使用真实 adapter 与既有 API 测试，不能复制假 adapter；对话1修复前回退失败应如实记录，修复后再验收。
第二层只做尚未接入模块的内部组合：正式授权形状事件/图 -> B账本 -> planning.capability_state；固定评分 -> 诊断候选 -> 显式 diagnostic_node_mapping；正式资源候选 -> rank_resources；授权事件/资料 -> Wiki提案。
scope不匹配不迁移；any/optional条件保留；诊断没有可靠节点映射就明确未映射；{resource,ranking}包装和未知质量保持，不把 ranking 加进正式 ResourceCandidate。
Wiki输出只是建议，不连接数据库、不跨用户共享私有事件、不造已有正式 WikiPatch/RouteProposal 接口。没有输入依赖就保持明确not_run/needs_input，不凑固定成功输出。

任务二：消费对话2的记忆失败协议。
完整 owner report 新字段：report_version=member-b-memory-report-v2、current_method=scope_evidence_ledger、status、failures、baseline_failures；旧 summary/cases/policy_names保留。
failures仅当前方法，baseline_failures仅弱基线缺陷。子非零和当前方法失败都必须进入统一报告并使 core CLI 退出非零；基线缺陷单独保留，不能通过通用递归被误报为当前方法失败。
不要重算 owner 记忆策略指标，不改 run_memory_benchmark.py。保留旧报告兼容、超时、无效JSON、非零退出和历史成功不掩盖当前失败的处理。
协议开发未完成时可用合成报告测试消费逻辑，必须注明模拟，不能说真实子入口通过。

任务三：补正反回归。
当前账本故障即使CLI错误返回0也应从明确报告识别失败；正确非零同样传播。
弱基线 failure_reasons/缺陷很多而当前方法通过时，统一入口不能误失败。
缺失/畸形报告和超时不能被历史成功掩盖；保留 raw_result与来源报告路径。
补正式数据形状模块组合、来源范围/隐私与边语义回归，不改别人的模块凑通过。

验证（在 D:/Code/AIC/skillsmap）：
python -m unittest discover -s algorithms/tests -t algorithms -p test_planning*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_wiki*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_resource*.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_benchmark_failures.py
python -m unittest discover -s algorithms/tests -t algorithms -p test_member_a_module_wiring.py
python -m unittest discover -s tests/contracts -p test_*.py
完整 run_core_benchmark.py 的最终实跑由总控在三人结束后统一执行；你做受控消费/故障回归，不并发改写owner正式报告。

完成后回复：改动绝对路径、A已接的直接调用与B未接入组合分别的状态、失败传播证据、输入/输出样例、测试命令和结果、not_run。保留全部基线/消融/增强；当前规划召回与贪心相同、单场景资源排序略低的事实不能改写成真实提升。不要提交、推送、拉取或改其他对话文件。
```

## 总控结束检查

三人完成后，总控查看各自差异和交接，运行全算法回归、契约、A API 适配测试、原 basic smoke 与统一 core 实验。确认 A 冻结范围没有新增改动，B 增强没有被删除，记录新测试数量与未执行项，再更新未接入清单和 A review.md。

本轮没有 Git 提交授权；即使全部验证通过，也不自动提交或推送。

## 2026-10-05 总控实际验收结果

本说明所分配的主要模块适配已经交付。全量 210 项算法、14 项 A 适配器、8 项契约、14 项 basic smoke 及类型一致检查通过；完整 core 实跑当前方法/夹具失败为 0，实际记忆 v2 的 13 案例账本失败为 0。A 回退兼容和 memory 当前失败传播均已实现。没有提交或推送，没有修改 A。

独立探针发现下一轮仍应只在 B 一侧补修：

1. 对话 1：引文须定位回完整用户原句，堵住截掉“不”后将“不会”变为“会”、将“不包括”变为“包括”的证据错误。
2. 对话 2：账本验证测评事件 scope 与 AssessmentOutcome.coverage 一致，不能把未测范围写为 verified_independent；保留原始历史与可信参数边界。
3. 对话 3：5 项 v2 失败测试改为自包含临时文件/路径 mock，去掉被忽略的历史报告依赖；独立 audit 补 memory replay 格式分支，保持 owner 负责重放评分。

这是已完成工作的复核及下一轮建议；本次只记录问题，没有替三个对话修改算法。完整证据：[本轮复核报告](../../artifacts/reports/member-b-a-compatibility-review-20261005T043517Z/review.md)。A 的真实账号学习服务和显示缺陷仍在未接入清单中，模块测试通过不替代 HTTP/数据库/浏览器或真实学习效果验收。
