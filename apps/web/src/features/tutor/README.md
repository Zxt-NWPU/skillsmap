# apps/web/src/features/tutor

站内答疑、用户讲解偏好与学习进展对话。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

AgentPane.tsx 展示可调宽度的半屏对话、讲解偏好、消息和输入；通过 props 使用 App 的模拟业务回调，不在组件内调用模型或保存学习状态。分屏 UI hook 在 shared/hooks/useAgentSplit.ts，样式在 themes/shared/agent.css。手机全宽、Esc 关闭、Enter 发送及键盘调宽由此组件处理；回复明确标记模拟。
