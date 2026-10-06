# apps/web/src/features/auth

注册、登录、会话与账号界面。

- `useAccountWorkspace.ts`：主工作台的账号数据、异步候选、幂等重试和清理。
- `account-workspace.ts`：共享协议到展示模型的映射，不用于云端写入；scope 完整匹配，不按同名转移能力。
- `AccountAccess.tsx`：账号入口和候选审阅；四主题沿用主界面。
- `ServerWorkspace.tsx`：保留的高级账号管理入口。

本地演示数据不自动上传。当前真实答疑、测评及树合并未接入，详见 [账号主工作台](../../../../../docs/前端设计/账号主工作台接入.md)。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

JobOutcome.tsx共用于主工作台与高级管理，显示degraded/failed的服务原因及保留数据说明。主工作台的轮询/快速返回均打开降级预览，刷新后从授权jobs恢复；初始骨架手动重新生成创建新任务，pending接受门槛保留。

v0.11.3：report接收共享SelfReportRequest，保留run的幂等操作/失败恢复；ServerWorkspace共用确认表单，完整范围身份匹配有效自述/独立检查，已更正或局部自述不点亮大范围。
