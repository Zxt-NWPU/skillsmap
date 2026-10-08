# packages/contracts/examples

可校验的协议示例，与具体用户数据隔离。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。已有业务服务与算法适配；model-session 为显式模型模式的合成会话，不代表知识核验。ai-chat-request/response 为图文答疑与基础搜索协议样例，invalid-ai-search-mode 验证浏览器不能选择高级搜索。

manifest.json 明确列出预期合法性及对应Schema定义。所有JSON均为合成模拟样例；invalid-relation.json故意非法，source-missing保留警告，partial-check不表示真实独立作答。

v0.2.4 的 `goal-conversation-start`、`goal-conversation-draft` 展示可缺项私有目标交流，`goal-conversation-invalid-owner` 为非法客户端指定所有者的负例。未确认草稿没有正式goal_id，不生成能力证明。

v0.2.6的job-degraded/job-failed是合成任务终态；invalid-job-degraded故意缺少骨架结果，验证degraded不能只提供错误。manifest与调用方同步维护。

`self-report-correction-request.json`和`self-report-unaligned-request.json`是合成SelfReportRequest，展示更正引用和空节点/能力的原文自述。schema合法不等于引用目标/事件真实有效，业务层另验权限与更正链。

goal-draft-update.json演示子字段合并和已有基础显式清空；GoalConversationDraftUpdate结构合法不代表当前版本/权限允许，需业务另验。

account-goal-export.json为完整合成账号文件（含更正/移除节点/未对齐/局部检查）；invalid-export-privacy.json在关闭记录时仍携带事件，须拒绝。例子不含真实账号或密钥。

0.2.10增加取消任务/请求、安全诊断错误和复核摘要合成样例，manifest登记并验Schema；样例不证明真实审查通过。
