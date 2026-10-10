# DeepSeek 原生搜索接入验收

2026-10-09 · Web0.12.3 / 契约0.2.16 / 数据库0006。用户明确要求直接接入，不要求新Tavily key。

## 实现与验证范围

普通答疑、账号Agent和普通地图资料收集统一使用AIRuntime搜索选择；DeepSeek默认native，GLM保留Tavily。原生搜索使用独立Messages调用，同一Flash/key，最多一次server-tool使用。来源取结构化条目和引用摘录，过滤后最多5条且全部unverified，无搜索结果块时失败，不从普通回复造网址。搜索消耗的模型请求已计入父轮/图任务/验收审计，取消和失败不自动重试。详见[ADR0030](../架构设计/decisions/0030-deepseek-native-search.md)。

本轮**0真实模型请求、0真实搜索**。官方公开文档检索与模型/Tavily请求分开，不把合成响应当联网实测。没有读取/展示或修改用户配置、没有迁移日常库，没有新Git提交/推送。

## 已通过的针对性检查

| 范围 | 检查内容 | 结果 |
|---|---|---|
| Native transport | 固定官方地址/Flash/鉴权/版本、一次搜索、无Tavily依赖 | 合成通过 |
| 来源 | URL去重/危险URL过滤、摘录按URL绑定、仅链接说明、最多5条、无模型散文来源 | 合成通过 |
| 错误 | 无搜索块、工具错误、截断、超过一次、401/402/429/重定向、脱敏及不重试 | 合成通过 |
| 成本 | 搜索模型计数+1、credits=null、缓存token/未知token、图预算含搜索不占修正轮次 | 合成通过 |
| 停止与额度 | 预取消0请求、搜索返回后停止不讲解、失败占日额度、验收双计数和恢复 | 合成通过 |
| HTTP Agent | 搜索阶段/来源/2请求持久化；失败1模型1搜索且无行动；最大8请求契约 | 临时SQLite/TestClient通过 |
| 前端 | native就绪/默认开关/token提示/图文来源/停止关闭/状态切换 | 全拦截浏览器9组通过 |

针对性命令：`python -m unittest test_deepseek_search test_agent_conversations test_live_acceptance_audit -q`，最终46项通过；首次基础集合65项通过。`SKILLSMAP_TEST_SEARCH_PROVIDER=deepseek`下运行`apps/web/tests/ai-assistant.mjs`，9组通过，响应全部拦截。

固定完整离线检查 `check_delivery.py --browser` 首轮API220/算法323/契约17、生成类型/目录/构建和其余浏览器检查通过；导出模型/导出浏览器因公共样例仍标0.2.15而失败，日志保留在`artifacts/reports/delivery-20261009T094329160443Z`。同步样例至当前契约后，导出模型7组/浏览器7组通过。一次复测因运行目录误用而未完成样例更新，纠正后通过；这不是用户导出数据缺失，不追改旧报告为成功。

最终固定离线交付检查全部通过：API222、算法323、契约17、生成类型、目录和Web构建，记录`artifacts/reports/delivery-20261009T095645311037Z`。个人服务重启前确认0运行中/排队AI任务；之后真实浏览器只读确认DeepSeek/native/search_ready=true、图搜索/worker开启、联网勾选默认启用，原账号五类业务集合仍0，证据`artifacts/reports/deepseek-native-20261009/readiness.json`及`ready-account.png`。浏览器阻止所有非登录POST，0模型/搜索；人工搜索实际案例仍未执行。手册1.3的127项编号无重复。

## 自行真实验收

打开主5173登录原新账号，核验`/api/v1/ai/status`为deepseek/native/search_ready=true。勾选“联网查资料”，发送：“搜索Python官方列表教程，给出处并说明适合初学者的章节。”正常预期：一次native搜索加有界Agent规划，呈现真实来源链接；Agent执行记录包含搜索，模型计数包含搜索。若不触发搜索/工具无权限，显示明确失败且不自动重试；保存诊断后再决定是否重新测试。

此步骤会消耗DeepSeek余额，本轮由用户自行操作；金额/真实检索质量尚未验证。空账号此前验空结果按当时记录，开始使用后的数据不再称为空；启动/刷新/恢复不主动发模型请求，但重启会继续消费用户已入队的图任务。搜索成功也不允许pending候选发布。

## 用户首次搜索反馈：来源URI修正

用户反馈request_id=`fad8c625-739e-4d1c-89d0-eaad4756f7af`，错误`VALIDATION_FAILED`，位置`messages.1.result.sources.0.url`。独立体验库只读确认该运行failed，计数3模型/1搜索，原用户消息保留，0已保存来源；最后保存助手消息的事务回滚。没有保存原始供应商搜索响应，故不能还原或断言这条实际URL的具体字符，也不能恢复这份付费助手回复。开发助手本轮0真实模型/搜索，不自动重复用户请求。

本地复现证明旧`urlsplit`过滤可接受中文/空格/其他非URI字符，而共享契约的`format:uri`拒绝；大写协议还会不符合共享小写HTTP前缀。这类数据会通过搜索过滤，直到最后`AgentConversation`验证才失败。`source_urls.py`现统一进行IDNA/UTF-8编码、协议/域名规范化、合法转义和查询顺序保持、控制字符及危险地址拒绝，并用同一URI格式检查。搜索来源和引用同时规范化/去重，覆盖原生与Tavily。全部来源不可用则在search阶段失败，跳过后续规划，不把供应商来源格式问题报成用户载荷错误。空搜索列表行为保持。

新增回归覆盖实际共享`SourceRef/AIChatSource`格式、国际化域名/路径/查询/片段、空格、既有签名参数/转义、IPv6、危险来源和超长编码；合成HTTP覆盖含中文来源的发送→持久化→刷新恢复、失败消息/计数保留、无目标/学习记录副作用及不自动重试。既有失败运行保留，不改历史、不重置账号或配置。初次针对性82项通过，追加两项失败边界后固定离线检查API230/算法323/契约17、类型/目录/Web构建全部通过，证据`artifacts/reports/delivery-20261009T102048153646Z`。不能将合成回归表述为已完成用户实际检索质量验收。

确认0运行/排队AI任务后只重启本项目8000 self-test服务；只读HTTP确认native/search_ready=true、worker开启，六类持久化表记录数与重启前一致。未重新发送失败请求，0助手模型/搜索调用，证据`artifacts/reports/source-uri-fix-20261009/result.json`。用户刷新主5173即可继续使用；再次发送由用户自行决定，属于新的收费请求。
