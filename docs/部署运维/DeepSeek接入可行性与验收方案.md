# DeepSeek接入可行性与验收方案

2026-10-08。本轮只核查官方接口、现有适配与接入缺口；未切换当前GLM、未读取或修改用户配置、未申请密钥、未调用DeepSeek或Tavily。本文是接入方案，不代表已经接通。

## 可行性判断

DeepSeek可作为SkillsMap的模型后端候选，承担答疑、目标理解、字段建议、图候选与修订提案，以及调用我们提供的工具。是否稳定完成这些任务必须以SkillsMap的真实案例验证；换模型不能替代会话状态、执行器、资料依据、用户审查和发布事务。

官方当前模型表列出deepseek-flash（DeepSeek-V4.1-Flash）和deepseek-v4-pro，两者支持JSON输出及工具调用；Flash支持图像输入，Pro当前不支持图像输入。接口兼容OpenAI格式，官方base URL为https://api.deepseek.com。依据：[官方首次调用](https://api-docs.deepseek.com/en/)、[模型与计费](https://api-docs.deepseek.com/quick_start/pricing/)、[视觉接口](https://api-docs.deepseek.com/guides/vision/)。型号和能力以接入当天官方列表为准。

建议第一轮先测试Flash的文字答疑和短字段提案，再用同一冻结任务比较Pro的复杂规划/修订。不预先宣称Pro质量更好；这是测试分工建议。官方API按token计费，赠送余额或其他活动按平台规则使用，不能写成永久免费。[计费依据](https://api-docs.deepseek.com/quick_start/pricing/)

## 能做什么，不能自动完成什么

| 任务 | 接入方式及验收 |
|---|---|
| 文字讲解/Markdown | 适配答疑provider，保持引用、用量、取消与错误边界；至少验收正常、超时、非法输出和原文渲染 |
| 目标多轮理解 | 复用B字段协议，建议与用户原句分离；短请求显式选择适合的推理模式，验证部分输入、否定、更正、清空及追问 |
| 建树/细分/修订 | 模型返回受控结构化候选，服务端校验范围/关系/版本；模型不能直接写业务图或自报语义通过 |
| Agent工具调用 | 模型提出工具名与参数，服务端执行白名单并返回真实ID/结果，持续会话和待审暂停由应用实现 |
| 查资料 | 不能把模型文字或客户端“联网”按钮当本项目搜索已经接入；现有检索沿用受控Tavily/缓存，默认0搜索。其他官方托管搜索能力须另核接口与费用 |
| 识图 | 官方当前Flash支持图像，可另做图片格式/范围/额度联调；第一轮可保留已授权GLM视觉链路，不随文字试验自动切换 |
| 独立审核 | 第二个模型可以提供辅助意见；同模型换提示词不自动满足现有独立身份政策。正文、身份绑定、审核质量和人工复议仍需验证 |
| 任意技能测评 | 模型能生成候选题目/评分意见，但不等于题目有效、评分可靠或有独立作答观测；不能自动写掌握证据 |

官方工具接口返回函数名和JSON参数，应用仍需校验并执行。JSON格式有效也不证明业务内容正确；官方API文档要求应用校验参数。依据：[工具调用](https://api-docs.deepseek.com/guides/tool_calls/)、[Chat Completions参数与返回](https://api-docs.deepseek.com/api/create-chat-completion/)。

## 现有代码可以复用的部分

B的[OpenAICompatibleJSONProvider](../../algorithms/src/skillsmap_algorithms/graph_generation/provider.py)已有endpoint/model/key配置与JSON任务，A的[member_b_model工厂](../../apps/api/src/skillsmap/integrations/model_runtime.py)可注入到字段、图生成与修订。可为独立算法试验配置官方完整请求端点https://api.deepseek.com/chat/completions；密钥只由用户在本机被忽略的配置中填写，不能写进正文或提交。

但主答疑的[AIRuntime](../../apps/api/src/skillsmap/integrations/ai_provider.py)及[AIService](../../apps/api/src/skillsmap/services/ai_service.py)当前固定GLM endpoint、key和模型；共享AIStatus/AIChatResponse也有既有型号约束。因此改通用算法配置不会把主对话一起切成DeepSeek，必须增加明确的provider路由并同步共享schema、示例、生成类型、前端状态与来源/用量记录。

通用provider当前不显式传DeepSeek的thinking控制参数。当前官方默认推理模式与B字段8秒、单次调用/1800 token约束有延迟及输出预算兼容风险，应先适配参数并做合成测试，不能靠增大超时或自动重试掩盖。官方支持两种推理模式；thinking下部分参数行为不同，tool_choice required/指定函数不支持，需按任务选择。[Chat Completions文档](https://api-docs.deepseek.com/api/create-chat-completion/)

现有JSON Schema开关也不能盲目启用：核对所用Chat或Responses的具体结构和支持子集，不能直接复制另一个provider的请求。参考[Responses结构化输出](https://api-docs.deepseek.com/api/create-response/)及[工具strict模式](https://api-docs.deepseek.com/guides/tool_calls/)。

## 建议实施顺序

1. 明确测试官方API还是Ollama本地模型。本方案默认官方API；不能把本地小型蒸馏模型当成同一云端型号或承诺同等能力。
2. 增加可选DeepSeek文本provider，GLM保持可明确选回；只读状态返回当前实际provider/model和可用能力，不输出key或endpoint。模型身份进入候选/审核绑定。
3. 补合成传输测试：成功、未配置、401/429/5xx、超时、输出截断/非法JSON、tool_calls、取消、预算、迟到结果；四主题和Markdown不改变。
4. 用户自行填写本地key。开发助手不打开或显示配置，只通过应用的安全状态与脱敏结果验收。
5. 首次真实试验限制最多3次模型请求：一轮答疑、一轮字段、一轮小图候选；无图片、无搜索、无自动重试。失败到上限就停，保留状态，不暗换型号或自动扩预算。额度是计划，不是本轮已授权/已运行结果。
6. 完成统一行动协议与受控执行器后，再验收持续Agent工作流；模型只提出动作，用户审查与来源门槛保持。

第一轮不需要先搭一整套多Agent。先用一个主编排器调用已有算法，将“文字承诺”变成可核对的真实动作结果，再按失败与收益决定是否拆角色。

## 当前可用状态

本机本轮已重新启动前端开发预览127.0.0.1:5173。业务API8000及Ollama11434探测未运行；未启动API，以免直接对尚未验收的新0005日常库执行升级。可以查看界面，不能因此宣称当前账号/云答疑链路已经可用。

上一轮离线构建/合成HTTP检查通过，不代表本轮DeepSeek真实接通。新PG/日常迁移、旧0004快照兼容和真实复核发布另行验收。详细问题见[B专项审查](../算法设计/B算法交付专项审查与整改清单.md)。
