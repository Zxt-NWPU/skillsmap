# apps/web/src/features/goals

目标输入、澄清、学习边界与实践目标转换。

`GoalConversationDialog.tsx` 实现账号目标多轮交流、草稿恢复、确认稿与用户确认；`goal-conversation.css` 管专属弹窗几何，颜色读取公共主题 token。免登录演示和既有目标编辑仍在 App 中，固定 GLM 图文答疑另由 tutor 接入。

交流只保存显式发送内容，模型建议不直接覆盖正式目标或能力证据。详见 [目标澄清流程](../../../../../docs/前端设计/目标澄清与确认流程.md)。目录与命名遵循 [项目规范](../../../../../docs/开发协作/项目结构与命名规范.md)。

GoalSuggestionReview.tsx与goal-draft.ts按固定字段列出差异/显式选择，保留未选择字段；独立PATCH draft只保存草稿，现有对话和未发送回答保持。保存完成后规则检查替代旧建议作为当前确认稿；confirm不能越过精确保存边界。上述为完整建议兼容入口；v0.11.10另外接入B字段提案与field_state，原句码点验证后逐项采纳，不自动覆盖保存稿。

GoalFieldProposalReview.tsx及field-proposals.ts：当前版本字段提案、Unicode码点原句验证/高亮、显式编辑稿采纳与set/clear/add/remove；保存仍由独立PATCH完成。
