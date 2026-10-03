# packages/contracts/api

HTTP API 定义与算法调用协议。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。当前有评审定义或验证实现，运行服务与算法仍未接入。

当前维护 openapi.json 评审定义与生成的 contracts.ts。算法调用使用同一Schema里的AlgorithmRequest/AlgorithmResult，B返回PatchCandidate，不操作业务数据库。端点尚未运行。
