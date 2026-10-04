# packages/contracts/api

HTTP API 定义与算法调用协议。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前维护 openapi.json 与生成的 contracts.ts，端点以 implemented/planned 区分。业务候选通过后端适配器调用 B 模块；AlgorithmRequest/AlgorithmResult 保留共享边界，B 返回 PatchCandidate，不操作业务数据库。v0.2.1 增加 member_b_offline 状态，表示离线基础算法，不能解释成真实模型已接入。
