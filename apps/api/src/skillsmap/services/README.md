# apps/api/src/skillsmap/services

`rule_practice.py` 提供本地题库、独立练习记录、规则评分、跳过与候选规则复核，不使用模型或搜索。结果不是独立能力认证；正式自查/账本链路和人工内容复核仍需后续接入。

目标、树、状态、资源、自查、对话及变更的业务编排。

`business.py` 管已实现的目标/图/事件/视图流程；`jobs.py` 管候选任务与租约；`graph_service.py` 提供版本、幂等及图操作。`goal_conversations.py` 管私有目标草稿和确认，推理在事务外，提交时检查身份与会话版本。正式评分、节点资源服务尚未实现。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。
`ai_service.py` 编排固定 GLM 图文答疑与可选单次 Tavily basic 搜索；来源由后端编号，不写图、学习事件或测评结果。真实外部调用与业务候选复核分别记录，见 [免费接入说明](../../../../../docs/部署运维/免费多模态AI与基础搜索接入.md)。

`reply_to_request` 在消费完整请求体后监听ASGI断开，传取消标记给同步工作线程；收到取消后不启动后续外部阶段，结束时清理监听。整轮预算/准入由AIRuntime维护；异步任务组中的业务错误原样重抛，不丢失错误码。

jobs.py公开degraded终态：骨架patch与脱敏error/warnings共同保存。succeeded只是候选保存，失败无patch；任务保存不写正式图或能力证明，不自动重试，旧历史不追改。

BusinessService.self_report在目标锁下防止更正分叉，保持追加事件/幂等/历史范围；非空白说明和去重复范围校验。自述始终未验证，不替代B账本或能力映射。

GoalConversationService.save_draft独立合并用户字段、规则检查，不调用provider；保存加版本、不加turns，新对话移除draft_review，confirm核对精确保存稿。

v0.11.8：goal_conversations为GLM已知失败附加固定安全解释，保留规则问题/草稿，不透传供应商原始消息；mode=model仅代表入口选择，真实规则回退不得记为模型理解通过。

v0.11.10：goal_conversations持久化B field_state与部分提案、不自动写稿。jobs取消/租约保护；candidate_reviews保存私有签名报告与快照、公开白名单摘要，非mock接受实时绑定校验。默认无真实reviewer。
