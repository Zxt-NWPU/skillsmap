# packages/contracts/api

HTTP API 定义与算法调用协议。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前维护 openapi.json 与生成的 contracts.ts，端点以 implemented/planned 区分。业务候选通过后端适配器调用 B 模块；AlgorithmRequest/AlgorithmResult 保留共享边界，B 返回 PatchCandidate，不操作业务数据库。v0.2.3 保留 member_b_model，增加 member_b_live 和 /ai/status、/ai/chat，服务器显式配置模型；member_b_offline 保持离线。模型待审不代表知识核验或评分已完成；答疑通过独立的无状态接口，不修改学习证据。
