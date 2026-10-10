# DeepSeek接入与调用授权

2026-10-09最新v0.12.3/契约0.2.16：原生搜索现已接入。SEARCH_PROVIDER默认auto，DeepSeek走独立Messages搜索、GLM保留Tavily；无需新Tavily key，普通推理接口保留。搜索本身占1模型+1搜索，最多一次tool使用，无自动回退；0真实调用，合成结果见[原生搜索验收](../测试验收/DeepSeek原生搜索接入验收.md)。下方“原生搜索尚未实现”为此前阶段历史，最新使用步骤见[个人指南](个人真实测试使用指南.md)。

2026-10-09午间最新状态：用户明确确认后完成3次DeepSeek请求/0搜索，文字Markdown、8项字段提案和持久Agent答疑HTTP200；Tavily未配置，联网未验收。真实结果、授权上限及原生搜索接口区别见[午间记录](../测试验收/默认联网与DeepSeek午间验收.md)。下方v0.12.0离线实施记录为历史，不代表目前尚未发出模型调用。


2026-10-09 · Web v0.12.0工作区 / 契约0.2.14 / 迁移0006。GLM与DeepSeek路由、付费调用开关及合成测试已实现；本轮0真实模型、0搜索。没有打开、显示或改写用户密钥配置，不能称为DeepSeek真实接通。

## 一个模型是否足够

按2026-10-08已核查的[官方模型表](https://api-docs.deepseek.com/quick_start/pricing/)，DeepSeek-V4.1-Flash的API标识是`deepseek-flash`，支持文字、图像、JSON与工具调用；`deepseek-v4-pro`当前不支持图像。一个Flash可以先承担本项目讲解、图片理解、目标建议、行动选择、图候选与增量修订。不需要先购买多个模型；可靠性须实际案例验证，不能由型号推断。

搜索、持久化、权限、执行器和独立复核由应用提供。模型自身不会因接入API就自动访问B站/GitHub或执行数据库写入。当前Agent以JSON行动提案驱动服务端白名单，没有使用原生tool_calls循环或实现自主多角色系统。人工审核可先承担独立复核，不必再付费调用另一模型；任命审核账号不等于已证明专家质量。Flash按token计费，赠送余额遵循平台规则，不能称永久免费。资料：[视觉输入](https://api-docs.deepseek.com/guides/vision/)、[工具调用](https://api-docs.deepseek.com/guides/tool_calls/)。

## 本机配置

由用户在被忽略的`deploy/local/.env`填写，禁止把实际key放进文档、命令输出或Git。推荐主应用使用`member_b_live`，无需另填通用MODEL配置：

```dotenv
SKILLSMAP_AI_PROVIDER=deepseek
SKILLSMAP_AI_ENABLED=true
SKILLSMAP_DEEPSEEK_API_KEY=用户在本机自行填写
SKILLSMAP_DEEPSEEK_ALLOW_CALLS=false
SKILLSMAP_ALGORITHM_ADAPTER=member_b_live
SKILLSMAP_GRAPH_SEARCH_ENABLED=false
SKILLSMAP_RUN_WORKER=false
```

当前`false`是用户要求的调用保护：key存在也不会调用DeepSeek，且在搜索前拒绝。后续只有用户明确授权测试，才由用户或获授权操作把ALLOW_CALLS改为true并重启服务。开发助手不能把配置为true、打开页面或要求继续开发当作真实调用许可；每次真实测试仍需遵守用户授权的次数/范围。

端点固定`https://api.deepseek.com/chat/completions`，文字和视觉均固定`deepseek-flash`；请求显式关闭thinking，保持短任务预算。GLM可明确切回，错误不自动切换Pro、GLM或其他付费型号。[官方请求参数](https://api-docs.deepseek.com/api/create-chat-completion/)。通用`member_b_model`也有DeepSeek门禁，但并非主应用推荐路径，不能用它绕过授权。

## 成本与执行边界

- 一轮Agent最多图片理解1次、结构化计划1次；只执行一个行动。图候选子任务最多2次模型请求，整条链最多4次。结构错误仅有一次有界修订，HTTP错误无自动重试。
- 当前前端（2026-10-09用户新要求）：服务就绪时搜索默认开启，可关闭并保留页面会话选择，每次显式发送最多1次Tavily basic，没有自动重试。Agent建树子任务强制0搜索；普通图入口也默认0，只有管理员显式开启GRAPH_SEARCH_ENABLED才搜索。不能每个节点自动联网。
- 会话恢复、读取历史、状态刷新、路线/账本/排序、规则练习、人工审核、采纳草稿、发布/否决与导出均不调用模型或搜索。
- AgentRun计数只计父轮，图任务保留自己的执行计数；不是两个计数各自允许无限循环。计数表示实际发出的网络阶段，失败也可能产生费用；未知token数保持null，不猜金额。
- 旧live图任务记录创建时模型身份。换provider后旧任务在调用前失败，需用户审查后重发；NoWorker防止日常启动偷偷消费积压任务。
- 停止阻止后续阶段及迟到结果保存，已经发出的请求不能保证撤销或退款。失败后重试是明确的新操作，不自动重放。

## 上线前的小额真实验收

当前合成验收覆盖未授权拒绝、文字/识图身份、429不重试、旧队列换模型拒绝、阶段停止、非法结构、隔离、幂等与Markdown。真实理解、图语义和成本仍未验收。

用户授权后第一批可限制最多3次请求：一次文字答疑、一次目标字段提案、一次小图生成；0图片、0搜索、禁止自动结构修订超出总上限。单轮失败就记录并停止，不临时扩大预算。此处是计划，不是调用授权，也不是本轮已执行结果。需要不同步骤的预算时先按实际调用上界缩小任务。

运行前迁移至0006并备份。实际本机迁移/服务状态和报告以[本轮验收](../测试验收/Agent持久化与DeepSeek离线接入验收.md)为准；生产保护仍保留，没有共享部署验收结论。


## 原生联网搜索的后续选择

当前代码使用DeepSeek普通Chat Completions和独立Tavily适配，不会因allow=true获得原生搜索能力。官方[Claude Code接入说明](https://api-docs.deepseek.com/zh-cn/quick_start/agent_integrations/claude_code/)显示Anthropic兼容接口已有原生Web Search，并有额外模型token费用；[Responses兼容说明](https://api-docs.deepseek.com/zh-cn/guides/responses_api/)明确web_search工具被忽略，不能只把同一个参数塞入当前接口。后续可以评估采用DeepSeek原生搜索以减少独立搜索服务依赖，仍须实现资料/引用归一化、网络阶段/费用预算、取消与来源复核。尚未接入/真实验收，不自动换协议或调用测试。

## v0.12.2推理与修正配置

规划/图任务启用[官方思考模式](https://api-docs.deepseek.com/guides/thinking_mode/)，high为默认，忽略reasoning_content且不传temperature。AGENT_MAX_ROUNDS/GRAPH_MAX_ATTEMPTS默认4，AI_REASONING_TIMEOUT_SECONDS默认90秒，均用SKILLSMAP_前缀；见.env.example。普通答疑旧接口、图片观察与字段短请求保持原路由；JSON工具观察与内容修正有预算，不是原生tool_calls或无限循环。配置开关不会发出请求，本轮真实复测还须负责人许可。
