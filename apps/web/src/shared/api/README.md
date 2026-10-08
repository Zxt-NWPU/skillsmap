# apps/web/src/shared/api

业务 API 客户端与请求适配；浏览器端不保存模型密钥。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前 mock-service.ts 提供模拟延迟生成、扩展与讲解及失败场景，没有真实模型调用。

business-client.ts 为真实业务 HTTP 客户端：HttpOnly 会话、CSRF、超时、操作内固定请求内容和幂等标识。每次 UI 操作开始新上下文，重试保留原上下文；同一操作每个方法与路径只能写入一次。真实模型未接入。

BusinessClient.assist把取消传到CSRF会话刷新，区分网络/超时/取消/无效响应；不自动重试。
