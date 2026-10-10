# apps/web/src/features/auth

注册、登录、会话与账号界面。

- `useAccountWorkspace.ts`：主工作台的账号数据、异步候选、幂等重试和清理。
  主视图采用独立请求客户端自动保存，不占业务忙碌状态；所有权/目标epoch、版本冲突恢复和串行修订检查保留。高级兼容入口可继续使用旧手动接口。
- `account-workspace.ts`：共享协议到展示模型的映射，不用于云端写入；scope 完整匹配，不按同名转移能力。
- `AccountAccess.tsx`：账号入口和候选审阅；四主题沿用主界面。
- `ServerWorkspace.tsx`：保留的高级账号管理入口。

本地演示数据不自动上传。当前真实答疑、测评及树合并未接入，详见 [账号主工作台](../../../../../docs/前端设计/账号主工作台接入.md)。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

JobOutcome.tsx共用于主工作台与高级管理，显示degraded/failed的服务原因及保留数据说明。主工作台的轮询/快速返回均打开降级预览，刷新后从授权jobs恢复；初始骨架手动重新生成创建新任务，pending接受门槛保留。

v0.11.3：report接收共享SelfReportRequest，保留run的幂等操作/失败恢复；ServerWorkspace共用确认表单，完整范围身份匹配有效自述/独立检查，已更正或局部自述不点亮大范围。

AccountAccess与ServerWorkspace在v0.11.5共用../graph-changes的审阅投影和组件；proposed/目标/地图版本门槛统一，确认随候选/版本变更重置，服务端仍负责正式接受事务。

v0.11.6：account-workspace预索引组成父节点/事件标题映射，保持账号证据归属；ServerWorkspace复用地图节能与选中分支策略，空图安全。UI偏好不同于显式保存的账号视图。

account-export.ts统一账号文件，调用共享Schema投影/生成版本。旧事件不筛成当前掌握，不导出其他目标/会话/任务；仅保存视图，非数据库备份。支持可选排除学习记录，见[设计](../../../../../docs/前端设计/账号目标导出与隐私边界.md)。

v0.11.10 JobOutcome共用停止/错误诊断；主/高级取消带CSRF/幂等，epoch阻止迟到轮询回填；高级任务层保持可点击。
