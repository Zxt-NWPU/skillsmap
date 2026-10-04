# apps/web/src/features/auth

注册、登录、会话与账号界面。

- `useAccountWorkspace.ts`：主工作台的账号数据、异步候选、幂等重试和清理。
- `account-workspace.ts`：共享协议到展示模型的映射，不用于云端写入；scope 完整匹配，不按同名转移能力。
- `AccountAccess.tsx`：账号入口和候选审阅；四主题沿用主界面。
- `ServerWorkspace.tsx`：保留的高级账号管理入口。

本地演示数据不自动上传。当前真实答疑、测评及树合并未接入，详见 [账号主工作台](../../../../../docs/前端设计/账号主工作台接入.md)。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。
