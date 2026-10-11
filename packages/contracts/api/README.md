# packages/contracts/api

HTTP API 定义与算法调用协议。

2026-10-11：共享0.2.25增加GET /goals/{goal_id}/evidence-next-step及POST /goals/{goal_id}/evidence-next-step/start。前者不写数据，后者显式且幂等创建/恢复检查，返回FormalCheckRecord。版本与模板变化阻断，不接收浏览器提供的范围或可信观察布尔值。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前维护 openapi.json 与生成的 contracts.ts，端点以 implemented/planned 区分。业务候选通过后端适配器调用 B 模块；AlgorithmRequest/AlgorithmResult 保留共享边界，B 返回 PatchCandidate，不操作业务数据库。v0.2.3 保留 member_b_model，增加 member_b_live 和 /ai/status、/ai/chat，服务器显式配置模型；member_b_offline 保持离线。模型待审不代表知识核验或评分已完成；答疑通过独立的无状态接口，不修改学习证据。

当前v0.2.5增加AI答疑整轮忙碌/取消说明和内部空499，成功JSON字段不变；已断开的浏览器不保证收到结束状态。v0.2.4新增的独立goal-conversations流程保留，旧目标单次澄清仍planned。

v0.2.6新增公开Job终态degraded（patch与error均必需），用于初始骨架降级；succeeded仍不代表语义通过，failed无候选。GET单任务与列表同义，新状态需前后端同步升级，旧历史不追改。手动重新生成沿用generation-jobs及新幂等键，未新增自动retry端点。

v0.2.7新增PATCH /goal-conversations/{id}/draft；confirm要求spec与保存稿完全相同。同步调用方，旧GoalConversation缺draft_review仍合法，新增字段不需迁移。

v0.2.8：新增AccountGoalExport类型及生成CONTRACT_VERSION（来自Schema x-contract-version）。export-projection.ts按共享Schema做递归字段选取、基本形状/必填/枚举检查，只用于当前前端文件导出；不执行format、边界、allOf/域语义的完整校验，不能作为HTTP输入验证。无新增端点，OpenAPI元数据版本同步。

v0.2.9 adds GoalFieldProposalRequest and optional Clarification.field_proposals. This is an algorithm-facing protocol definition; no business endpoint, database write, or UI integration is added here. The API owner must reject stale base_conversation_version before saving a turn and must only merge proposals after explicit user adoption.

The algorithm adapter returns GoalFieldProposalResult. Save its clarification on the turn; merge field_state_updates into the conversation-level field_state. Do not assign proposed values to draft_spec before user adoption/editing.

v0.2.13 adds the candidate-bound graph review report and `{candidate, review}` result shape. This is a shared result type, not a new HTTP endpoint or publish authorization. Adapters must resolve reviewer identity and source/goal/graph snapshots server-side and verify the binding again against current snapshots.

v0.2.10新增POST jobs/:id/cancel、GET patches/:id/review及GraphPatch可选摘要；ApiError可选阶段/原因/冷却，旧响应兼容。字段提案协议0.2.9保留，TS由schema生成。
