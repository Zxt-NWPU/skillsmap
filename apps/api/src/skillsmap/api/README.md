# apps/api/src/skillsmap/api

HTTP 路由、请求校验和响应适配，不在路由内训练算法。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

v0.11.10新增授权幂等POST jobs/:id/cancel及授权GET patches/:id/review；patch读取附可选摘要，review依赖只可由服务器注入，浏览器不能上传可信身份/签名。
