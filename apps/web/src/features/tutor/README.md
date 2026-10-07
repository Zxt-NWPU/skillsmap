# apps/web/src/features/tutor

站内答疑、用户讲解偏好与学习进展对话。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

AgentPane.tsx 展示可调宽度的半屏对话、讲解偏好、消息和输入；use-ai-chat.ts 通过BusinessClient调用业务后端，组件不直接持有模型凭据或保存学习状态。未配置的免登录演示明确标记模拟，账号模式不可用则提示；真实失败不改用模拟。分屏UI hook在shared/hooks/useAgentSplit.ts，样式在themes/shared/agent.css。

v0.11.8：默认不搜索，勾选只用于下一次发送尝试，发送即消费；成功/失败/停止后不续用，账号/目标/节点变化清除。正文/附件失败时保留。基础真实GLM文本答疑已验证一次成功，目标模型澄清规则回退，边界见[验收](../../../../../docs/测试验收/云模型接入与搜索额度验收.md)。

v0.11.9：MarkdownAnswer统一渲染AI文字，lazy按需加载；Markdown/GFM、代码高亮/复制、表格、公式和独立脚注，用户输入保持原文。markdown-answer.css使用主题token；HTML不解析、危险链接不可点击、模型图片URL不自动请求。当前无流式HTTP，见[规范](../../../../../docs/前端设计/AI回复Markdown渲染.md)。
