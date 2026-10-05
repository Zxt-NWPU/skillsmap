# packages/contracts/examples

可校验的协议示例，与具体用户数据隔离。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。已有业务服务与算法适配；model-session 为显式模型模式的合成会话，不代表知识核验。ai-chat-request/response 为图文答疑与基础搜索协议样例，invalid-ai-search-mode 验证浏览器不能选择高级搜索。

manifest.json 明确列出预期合法性及对应Schema定义。所有JSON均为合成模拟样例；invalid-relation.json故意非法，source-missing保留警告，partial-check不表示真实独立作答。

v0.2.4 的 `goal-conversation-start`、`goal-conversation-draft` 展示可缺项私有目标交流，`goal-conversation-invalid-owner` 为非法客户端指定所有者的负例。未确认草稿没有正式goal_id，不生成能力证明。
