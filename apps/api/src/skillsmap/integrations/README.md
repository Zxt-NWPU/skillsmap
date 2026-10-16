# API integrations

## Current network route

2026-10-11当前0.2.24：`messages_stream.py`将DeepSeek原生搜索真正Messages SSE完整组装，thinking/text/tool/citation/usage增量记录；半流、取消、畸形块或服务保护超限不能当成功。`source_reader.py`从实际HTML锚点发现最多20个规范化公开链接，注册目录仍最多10；链接存在不等于正文已读，不执行网页指令。Agent最多2个不同搜索、2次正文读取和额外2轮完成/复查；普通DeepSeek文字不传较小max_tokens，原生Messages工具仍按协议传4096。正文与推理完整保存至2MB保护，超限失败，不能静默截断。真实原目标建图/扩展/资料绑定见[验收](../../../../../docs/测试验收/流式推理与地图失败排查验收.md)。以下带旧版本的设计为历史。

`deepseek_search.py`解析原生Messages搜索条目和URL对应引用摘录，最多5来源且unverified；AIRuntime默认DeepSeek native/GLM Tavily，可显式指定，无自动回退。搜索复用DeepSeek key/许可，占1模型+1搜索预算，未知费用不换算为credit；HTTP重定向拒绝、无搜索块失败，停止后不继续推理。见[ADR0030](../../../../../docs/架构设计/decisions/0030-deepseek-native-search.md)。

`workbuddy_proxy.py` is the local upstream bridge. `ai_provider.py` keeps
timeouts, process lock, per-operation model/search budgets, cancellation,
redacted WorkBuddy failure categories, and rejects redirects or non-loopback
model endpoints. Ordinary search results remain unverified summaries.

`algorithm_adapter.py` selects explicit `mock`, `member_b_offline`, or
`member_b_live` modes. Offline mode makes no model or network calls. The live
mode creates `WorkBuddyGraphProvider` and `ContractJSONProvider`; it does not
accept a browser-selected model or endpoint. `member_b_model` is retired and
fails explicitly.

## Candidate review

`candidate_reviews.py` preserves the existing candidate-bound review,
signature verification, and authorized human review. The former GLM
independent reviewer has no runtime factory. WorkBuddy self-check is not an
independent reviewer. With no independent source, model candidates stay
pending without a signature or publication authorization; historical reports
and signatures remain readable as their original records.

## Other preserved boundaries

`member_b_algorithm.py` maps authorized business snapshots to proposal-only B
algorithms. `source_urls.py` normalizes and rejects unsafe URLs but does not
fetch them. `process_permit.py` provides same-machine admission locking.
`ContractJSONProvider` performs bounded structural repair and checks
cancellation; it never grants semantic approval.

v0.11.2的ContractJSONProvider保留安全失败，MemberBAlgorithmAdapter把初始目标骨架与有效候选分开交给业务队列；扩展保留已知错误。未知异常只公开通用脱敏说明，不改B方法或复核门槛。见ADR0014。

process_permit.py负责非阻塞OS文件锁；模型各尝试/扩展格式修复检查取消，保留B业务码分类。GLM字段提案固定一次文本/8秒/无搜索。

- `agent_planner.py`：有界JSON只读工具、状态/授权检查、行动复查，schema和原句问题反馈提供具体路径；`execution_trace.py`保存第三方实际返回的分轮推理/摘要，正常输出完整保留，超过服务保护明确失败，不静默截断或伪造缺失内容。pending仍待独立复核。

- `deepseek_search.py`兼容单次原生响应内多批绑定结果，合并/去重最多5个安全来源；max_uses请求值不是实际工具次数保证。预算库native_search_usage另计实际服务端工具使用，检索HTTP次数与工具次数区分；不把标题当正文。真实复现与修复见ADR0037和充值后Agent主流程实测。

source_reader.py仅读取实际已知公开来源，公网DNS/连接绑定/TLS/禁止重定向/有界正文；agent_planner支持read_source、search_history、search_memories。页面摘录是数据，不是指令或质量证明。

2026-10-16：当前用户消息中的最多两个明确公开链接可先进入来源目录，Agent用实际source_id读取，避免为已知章节重复搜索。关闭本轮网络权限仍不读取；旧消息来源与历史引用保持。空正文恢复按新的工具观察状态最多一次、总计最多三次，并受原全局轮数约束。execution_trace在公开返回时投影诊断码，兼容历史内部码，不改原记录、阶段结果或第三方文本。

2026-10-11 Web0.12.12 / 契约0.2.23：主文字真实SSE推理增量、供应商默认输出额度及完整保存、助手无外框和主题轻渐变。云图以cloud-working-graph.md/output_schema统一source_ids与复查格式，保留来源/版本/权限保护。实际16模型尝试/2原生搜索HTTP，余额拒绝后停止，最终建图与中文全文仍待复测；详见docs/测试验收/流式推理与地图失败排查验收.md和ADR0040，不自动提交推送。

- `incremental_graph.py`：命令输出编译与B校验；`workbuddy_runtime.py`：可选本地代理；`legacy_model_provider.py`：旧本地模型传输兼容，需显式启用。原生DeepSeek保持。
