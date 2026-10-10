# ADR 0030：DeepSeek 原生搜索与付费请求计数

2026-10-09 · 已实现，合成验收通过；真实搜索尚未调用验收。Web 0.12.3 / 契约0.2.16，无新数据库迁移。

## 原因与依据

用户已有DeepSeek key，没有Tavily配置，明确要求直接接入原生搜索。协议依据是[DeepSeek官方接入说明](https://api-docs.deepseek.com/quick_start/agent_integrations/claude_code/)和[官方Harness搜索实现](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/web/web-search-deepseek/src/provider.ts)，查阅日期2026-10-09。不是从普通模型回复中提取网址来假装联网，也不安装外部Agent工具。

## 决定

- 服务端`SKILLSMAP_SEARCH_PROVIDER=auto`默认随模型选择：DeepSeek使用native，GLM使用Tavily basic；允许显式deepseek/tavily，不自动回退。普通文本/图片/JSON推理仍走现有Chat Completions，搜索单独走固定`https://api.deepseek.com/anthropic/v1/messages`，复用DeepSeek key和ALLOW_CALLS门禁。
- Messages请求固定Flash、4096输出token、`web_search_20250305`、`max_uses=1`、`anthropic-version=2023-06-01`。鉴权只发固定官方端点，拒绝搜索HTTP重定向；没有备用收费端点、没有网络失败重试或暂停续接。
- 只接受结构化`web_search_tool_result`中的条目，合并同URL的`cited_text`，去重并过滤危险/私有URL，最多5来源。没有摘录也保留标题和链接，并明确“未提供正文摘录”。不使用模型总结散文作为网页事实；无搜索块、工具错误、截断或超过一次搜索响应均失败。链接/摘录始终unverified，不解除独立语义复核和发布门槛。
- 原生搜索是一次付费模型请求，既占1次model预算，也占1次search预算；`search_credits=null`，不能伪装为0费用或Tavily credit。普通答疑累计搜索与讲解的token，缓存输入按Messages使用量字段合并，缺失保持null。Agent计数/执行记录、图队列guard及获批验收审计同步；默认Agent父轮上限5，图任务上限5（各含最多一次搜索），图片另加1；极限6轮规划+图片+搜索为8，契约上限同步。
- 本地日/月搜索预算继续共享，计搜索请求尝试，不是供应商的实际内部工具/费用账本。`max_uses=1`为请求给供应商的限制，若供应商违反只可在收到响应后拒绝，不能撤销已发生费用。取消/失败保守计数，停止后不开始后续付费阶段；已发请求不能保证撤销或退款。
- 保持对话联网可关闭、服务就绪时默认开启；实际搜索阶段在执行记录展示“联网查资料”，悬停说明原生搜索增加token用量。状态区分native/basic及provider，旧basic记录兼容。独立个人测试模式不再要求Tavily，正常加载配置后就绪；只读状态不验证实际账户权限。

## 验证与边界

2026-10-09用户自行测试后报`messages.1.result.sources.0.url`。追加决定：搜索链接在适配层统一由`source_urls.py`转换为HTTP URI，中文域名用IDNA，路径/查询/片段按UTF-8百分号编码；保留已有合法转义、查询顺序和参数，不重新解析排序签名查询。先拒绝控制字符、凭据、私有地址及不可表示的链接，再校验URI格式；不用放松共享契约来掩盖不合规来源。DeepSeek结果和引用摘录都按同一规范化URL匹配/去重，Tavily同样处理。非空结果全部不可用时以`JOB_FAILED/search/invalid_output`停止，不开始后续付费推理；供应商确实返回空列表仍保持原有空结果行为。没有新增迁移或协议字段。

合成验证覆盖协议/headers、来源与引用、未知token、单次上限、费用计数、真实HTTP Agent持久化、失败无行动、取消迟到保护、最大8模型计数、图搜索不挤占4轮修正及验收双预算/恢复。浏览器使用全拦截回复检查默认开关、资料链接、关闭/停止与原格式兼容，不调用真实服务。现有空账号/独立库保持，不查看或改写私有配置，不自动提交/推送。

需要用户自行发送一次联网问题或另行授权受控实测，才可确认本机真实网络、账户权限、供应商响应和实际检索质量。实现和配置就绪不能称为真实搜索验收通过；金额以平台账单为准。
