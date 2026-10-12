# content/prompts

2026-10-12：agent-actions.md要求主对话逐轮维护learner_state，按目标自然探索相关基础、经历、独立任务、困难和条件，保留未知，引用原句/实际反馈并选择真实节点。相关时一问推进，不强制问卷。复查检查遗漏和重复问题；提示词要求不等于真实语义质量已通过。

2026-10-11：`agent-actions.md`支持两不同查询、沿实际页面链接读取及最终回答预留；推荐需引用实际S编号，隐藏读取额度/轮数/JSON等工程文案。`cloud-working-graph.md`统一source_ids、全部目标字段/覆盖索引、新边ID和最近修正稿。提示词要求不保证供应商每次遵守；同模型复查不是独立专家核验。

This directory contains the versioned prompt resources used by the opt-in
member B JSON provider:

- goal-clarification.md: evidence-anchored goal draft, ability-polarity and
  included/excluded scope checks, and short clarification.
- goal-field-proposals.md: partial multi-turn advisory fields and questions;
  no invented learner ability, user confirmation, or source evidence.
- graph-generation.md: structured three-relation graph candidate generation.
- graph-revision.md: structured local patch proposals and source boundaries.

The model is a candidate proposer. Prompt text does not provide independent
source review, user confirmation, or expert labels. The provider reports the
SHA-256 prompt fingerprints in its runtime metadata and the offline benchmark
report.

goal-field-proposals.md约束部分字段、原句码点与版本；建议不是用户能力证明，单轮文本/无搜索，不允许伪造依据。

agent-actions.md用于有界行动JSON计划及分轮规划/复查，服务端绑定账号/目标/版本并执行。不同角色仍使用同一供应商模型，不等于独立专家审核或完整多Agent系统。模型不能自报已发布或已掌握，工具真实结果由应用回传。

v0.12.2：agent-actions.md支持JSON只读工具请求、观察反馈和行动复查，learning_report保留本轮原话；graph-generation.md明确目标标题/范围覆盖与完整约束修正。多轮自审不代替独立审核。

`agent-actions.md` 自主模式采用普通聊天、通常每轮一个自然问题；字段、能力原句与完整性检查留在后台，用户不填表。结构化输出仍用于内部白名单执行，不等同用户界面。

agent-learning-plan.md在自动地图完成后生成有界AgentLearningPlanProposal，当前目标/实际图/原始事件是数据，不能伪造引用/掌握/独立审核。一次无搜索、无自动重试；不是可信评分算法。agent-actions.md新增工作图历史、持久计划、题目/反馈和自然更正协议，用户界面仍正常聊天。

2026-10-10 v0.12.8 / 契约0.2.20：渐进目标起点、原话能力线索、实际规划/教学复查、收起继续执行和来源/布局修正；详见docs/测试验收/渐进Agent与后台对话验收.md与ADR0035。本轮仅合成验证，0真实模型/搜索，迁移0006不变。

2026-10-10充值后：默认UI讲解偏好不是用户原句；记忆优先记录到独立持久库，旧能力字段兼容保留。检索复用真实历史来源，标题/链接不当网页正文；代码使用围栏，用户指定官网时使用site限定。具体schema/原句反馈让模型定位问题后再修正，详见充值后主流程实测。

2026-10-11 Web0.12.12 / 契约0.2.23：主文字真实SSE推理增量、供应商默认输出额度及完整保存、助手无外框和主题轻渐变。云图以cloud-working-graph.md/output_schema统一source_ids与复查格式，保留来源/版本/权限保护。实际16模型尝试/2原生搜索HTTP，余额拒绝后停止，最终建图与中文全文仍待复测；详见docs/测试验收/流式推理与地图失败排查验收.md和ADR0040，不自动提交推送。
