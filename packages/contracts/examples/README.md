# packages/contracts/examples

当前导出合成示例的contract_version为0.2.29，与生成类型一致；不包含真实账号或运行数据。

0.2.28增加`learner-state.json`和`learner-state-forged-mastery.json`：领域能力概况、学习位置及非法掌握声明。状态只表达未知、自述或实际练习反馈；Schema合法不证明节点、原句或题目真实存在，拥有者/版本/删除/范围由服务端检查。新主客户端可传`track_learner:true`，旧客户端保持兼容。

0.2.27补齐`private-wiki-command-request.json`、`private-wiki-page.json`及非法客户端认证字段负例，manifest同步。示例均为合成正文；Schema合法不表示source_id真实存在，来源原句、内容版本、拥有者和当前版本仍由服务端验证。私有条目仅允许unverified，不能由客户端声明认证。

0.2.24增加`ai-chat-research-response.json`：十条全合成example.com来源、S1–S10及两次搜索计数；同步示例元数据和manifest。合成样例仅供协议校验，不是实际学习资料推荐；AgentLearningPlan同样支持十来源。

可校验的协议示例，与具体用户数据隔离。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。已有业务服务与算法适配；model-session 为显式模型模式的合成会话，不代表知识核验。ai-chat-request/response 为图文答疑与基础搜索协议样例，invalid-ai-search-mode 验证浏览器不能选择高级搜索。

manifest.json 明确列出预期合法性及对应Schema定义。所有JSON均为合成模拟样例；invalid-relation.json故意非法，source-missing保留警告，partial-check不表示真实独立作答。

v0.2.4 的 `goal-conversation-start`、`goal-conversation-draft` 展示可缺项私有目标交流，`goal-conversation-invalid-owner` 为非法客户端指定所有者的负例。未确认草稿没有正式goal_id，不生成能力证明。

v0.2.6的job-degraded/job-failed是合成任务终态；invalid-job-degraded故意缺少骨架结果，验证degraded不能只提供错误。manifest与调用方同步维护。

`self-report-correction-request.json`和`self-report-unaligned-request.json`是合成SelfReportRequest，展示更正引用和空节点/能力的原文自述。schema合法不等于引用目标/事件真实有效，业务层另验权限与更正链。

goal-draft-update.json演示子字段合并和已有基础显式清空；GoalConversationDraftUpdate结构合法不代表当前版本/权限允许，需业务另验。

account-goal-export.json为完整合成账号文件（含更正/移除节点/未对齐/局部检查）；invalid-export-privacy.json在关闭记录时仍携带事件，须拒绝。例子不含真实账号或密钥。

0.2.10增加取消任务/请求、安全诊断错误和复核摘要合成样例，manifest登记并验Schema；样例不证明真实审查通过。

0.2.22新增memory-page/conversation-page/agent-message-page、agent-node-resource、view-layouts合成样例；account-goal-export版本同步。分页/正文元信息合法不代表真实资料质量或账号权限。

- `graph-command-request.json`：增量修改公开载荷，只含本轮命令，标识由后端生成。

0.2.29新增诊断候选合法/非法概率范围样例，manifest同步。所有问题/节点是假数据；概率和条件矩阵合计一致性、实际问题ID/原句/范围由服务端追加校验。

- `goal-memory-impact.json`（GoalMemoryImpact）和 `goal-delete-with-memories.json`（GoalDeleteRequest）：拥有者相关记忆版本与同事务删除选择的合成样例。
