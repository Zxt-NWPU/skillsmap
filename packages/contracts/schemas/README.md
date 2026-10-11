# packages/contracts/schemas

图、节点、关系、目标、资源、状态、检查、变更等 JSON Schema。

2026-10-11：0.2.25新增EvidenceNextStep和EvidenceNextStepStartRequest。建议是只读结果，不能当作执行成功或掌握证据。执行必须由业务重新验证拥有者、版本、正式发布记录、节点范围、模板和待处理检查。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。共享schema已由业务API和算法适配器使用，实际未完成闭环见A与B审查文档。

skillsmap.schema.json 为v0.2.13共享字段源（保留v0.2家族URI），生成类型及验证规则见上层README。实体包含目标/图/候选/范围证据/自查/资源和算法调用；范围语义待B复核。

v0.2.7新增GoalConversationDraftUpdate与GoalConversation可选draft_review（当前版本规则检查）。confirm必须精确匹配已保存稿；同族v0.2 URI保留，类型已重新生成。

v0.2.8：AccountGoalExport定义文件格式1.0；根x-contract-version为版本常量来源。关闭learning_records_included要求空learner_events。client_loaded明确不是原子备份；图可null、原始历史允许旧节点。格式定义不授予恢复写入或迁移能力。

v0.2.9 adds optional field_proposals to Clarification, GoalConversation.field_state, and GoalFieldProposalRequest. Explicit proposals cite an exact turn/message range; suggested proposals carry no evidence. Clear proposals omit value. A clear state is a replay tombstone. The algorithm does not save drafts, confirm goals, or create learning evidence.

GoalFieldProposalResult separates the per-turn Clarification from field_state_updates so the business adapter can persist each in its intended location.

v0.2.13 defines GraphCandidateReviewReport and GraphCandidateReviewResult. Keep the exact PatchCandidate paired with its report; current-version/source/identity binding must be checked again before any business transaction. The report has no publication-authorizing field.

v0.2.10扩展JobCancelRequest、CandidateReviewSummary、GraphPatch.review_summary及ApiError可选诊断；不提供浏览器提交可信复核接口。
