# apps/api/src/skillsmap/integrations

算法适配、模型 API、搜索与资源提供方；内部资料库只预留边界。

`deepseek_search.py`解析原生Messages搜索条目和URL对应引用摘录，最多5来源且unverified；AIRuntime默认DeepSeek native/GLM Tavily，可显式指定，无自动回退。搜索复用DeepSeek key/许可，占1模型+1搜索预算，未知费用不换算为credit；HTTP重定向拒绝、无搜索块失败，停止后不继续推理。见[ADR0030](../../../../../docs/架构设计/decisions/0030-deepseek-native-search.md)。

`source_urls.py`统一将原生/Tavily搜索链接规范化为契约HTTP URI：IDNA域名、UTF-8路径/查询/片段，保留合法转义与查询顺序，拒绝控制字符/凭据/私有地址。规范化后匹配引用和去重；全部非空来源不可用在搜索阶段停止，不浪费后续规划调用。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

- `algorithm_adapter.py`：明确选择 mock / member_b_offline / member_b_model / member_b_live；未配置或禁止演示时失败，不偷偷回退演示。
- `mock_algorithm.py`：既有确定性演示图，仅供显式模拟模式。
- `member_b_algorithm.py`：将授权业务快照交给 B 的目标澄清、图生成和修订纯函数，保留语义状态和方法版本。独立goal-conversations已接HTTP，旧目标单次澄清仍planned；live生成/扩展的execution_guard属于服务器依赖，不接受客户端配置。

默认 member_b_offline 无模型、网络或数据库操作；未配置 provider 时初始生成仅为 source_missing 目标骨架，扩展明确不可用。手动补充和回退产生重新校验的候选，不自动成为已核验知识。materials_resolver / review_resolver 是服务端依赖注入接口，不能读取浏览器自报的复核字段。

`model_runtime.py` 保留 A 的本地模型及 ContractJSONProvider。`ai_provider.py` 固定 GLM-4.7-Flash 文本/JSON、GLM-4.6V-Flash 识图及 Tavily basic 搜索，支持被忽略的本机配置；没有独立复核时仍 pending。详见 [免费接入说明](../../../../../docs/部署运维/免费多模态AI与基础搜索接入.md)。

`AIRuntime.operation` 进程内信号量与同机OS文件锁整轮准入，嵌套模型/搜索继承调用预算和取消标记；忙碌在搜索之前拒绝，不扣额度。不能撤销已发出调用，同机共享锁路径与队列任务取消已在v0.11.10接入；跨主机协调仍未实现。

v0.11.2的ContractJSONProvider保留安全失败，MemberBAlgorithmAdapter把初始目标骨架与有效候选分开交给业务队列；扩展保留已知错误。未知异常只公开通用脱敏说明，不改B方法或复核门槛。见ADR0014。

process_permit.py负责非阻塞OS文件锁；模型各尝试/扩展格式修复检查取消，保留B业务码分类。GLM字段提案固定一次文本/8秒/无搜索。

- `agent_planner.py`：有界JSON只读工具、状态/授权检查、行动复查，schema和原句问题反馈提供具体路径；`execution_trace.py`保存第三方实际返回的分轮推理/摘要，按契约截断，不伪造缺失内容。pending仍待独立复核。

- `deepseek_search.py`兼容单次原生响应内多批绑定结果，合并/去重最多5个安全来源；max_uses请求值不是实际工具次数保证。预算库native_search_usage另计实际服务端工具使用，检索HTTP次数与工具次数区分；不把标题当正文。真实复现与修复见ADR0037和充值后Agent主流程实测。
