# apps/api/src/skillsmap/services

目标、树、状态、资源、自查、对话及变更的业务编排。

`business.py` 管已实现的目标/图/事件/视图流程；`jobs.py` 管候选任务与租约；`graph_service.py` 提供版本、幂等及图操作。`goal_conversations.py` 管私有目标草稿和确认，推理在事务外，提交时检查身份与会话版本。真实评分、资源检索和通用答疑服务尚未实现。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。
