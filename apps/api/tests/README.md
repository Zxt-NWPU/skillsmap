# apps/api/tests

当前模型路由回归位于 `test_ai_integration.py`、`test_workbuddy_search.py` 和 `test_workbuddy_agent_search.py`：所有合成传输只覆盖 WorkBuddy 本地代理身份与路由，不访问云服务。`test_model_runtime.py` 验证旧提供者配置被拒绝、WorkBuddy 图生成适配器和模型无关的图修复仍工作。旧 GLM/DeepSeek/Tavily 专用传输测试已随运行路径退休；历史报告和数据库中的模型标签仍可读取。

以下版本记录是历史测试说明，不代表当前路由。

test_merge_migration.py在独立临时SQLite验证新0003/B0004/A旧0004/两表均有、未知结构拒绝、唯一0005和原记录保持；不升级日常库。test_candidate_review_workflow.py补当时GLM生成身份与实际runtime型号一致性回归。

后端业务、授权与持久化测试。

`test_source_urls.py`使用实际共享格式校验国际化链接、转义/参数保持和危险URL拒绝。原生/Tavily搜索测试属于旧路由历史，当前搜索行为由`test_workbuddy_search.py`覆盖。均为合成Transport/临时SQLite，不使用收费API。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

`test_member_b_adapter.py` 测试 B 适配器：配置选择、目标澄清、缺 provider 降级、不可用扩展、手动/回退、语义失败及服务端材料/复核边界。全部输入与复核记录为合成数据，不证明真实领域正确性。

根目录执行 `python -m unittest discover -s apps/api/tests -v`。HTTP、任务队列及事务验收位于 `tests/integration`，需要独立 PostgreSQL 测试数据库。

`test_model_runtime.py` 验证显式模型工厂、独立预算、资料配置、形状纠错、解码 schema 投影与完整验证、续租 token/status。全部为合成/模拟传输，不发网络请求。

`test_goal_conversations.py` 的12项用例使用唯一临时SQLite文件，显式Alembic迁移后通过真实HTTP验证私有草稿、确认、恢复、幂等、越权/CSRF、并发冲突、上限及两种合成模型配置/失败/预算。根 `tests/integration/test_goal_conversation_api.py` 复用这些用例，需专用PostgreSQL URL；缺配置时跳过，不计入通过。

`test_ai_integration.py`验证 WorkBuddy 固定路由、普通搜索参数、搜索预算持久化、异常脱敏、图片限制、引用与JSON预算；一次性SQLite HTTP验证Origin/CSRF、账号上下文及答疑不写学习记录。外部传输均模拟，不使用真实密钥。

2026-10-06增加9项整轮准入/预算/取消用例（AI专项32项），包括真实ASGI视觉/搜索在途断开，不以隐藏前端旧回复代替后端停止；搜索已经发出的计数不退款。缺文本密钥、忙碌及开始前取消不会启动搜索。范围与结果见 [验收](../../../docs/测试验收/AI请求控制与先修分组验收.md)。

`test_job_outcomes.py`新增7项真实本地HTTP/SQLite队列测试，外部传输模拟：公开降级/错误、限流/鉴权/超时/搜索/无效候选、越权、pending发布限制、幂等键与手动新任务、扩展失败保留图和学习记录。API本轮共73项通过；不证明真实模型或PostgreSQL已通过。

JobOutcomeCases供SQLite与PostgreSQL共享断言；PG类在tests/integration/test_job_outcome_api.py，只使用已迁移schema，不自动建表。2026-10-06真实PG7项恢复用例通过，SQLite/API73项回归也通过。

`test_self_reports.py`：独立SQLite合成HTTP，完整→局部→继续更正、相同幂等键重放、旧节点身份保留、未对齐原文、空白/重复/伪造评分及账号隔离；PG复用同组用例并添加并发更正。

目标交流新增4项独立草稿用例：不推理/不增轮次/明确清空/同键重放、精确确认/新对话移除规则检查、版本/权限/伪字段、并发只增一个版本。SQLite与PG复用，效果实验不在此验收。

v0.11.8目标交流增加GLM超时/限流/服务失败的固定安全解释及有效JSON不误报；合成测试不消耗真实服务。AI32项、模型配置8项、目标交流18项，共58项通过。真实浏览器答疑与隔离目标澄清另见云模型接入验收，后者规则回退不算模型理解通过。

v0.11.10新增request_reliability、database_backup、goal_field_workflow、candidate_review_workflow：临时库/合成transport/真实子进程锁，严禁误认为真实模型或专家审查。

`test_agent_conversations.py` 增加自然回复保留/表单兜底、autonomous多轮累积与自动绑定、能力原句/暂停、自动未核验自述与幂等，以及自动图的发布门槛；使用临时库和合成provider，不调用真实模型/搜索。

test_agent_workspace.py验证连续pending工作图编辑、实际草稿上下文、自然撤销保留事件、过期/分叉拒绝、计划/练习/更正恢复及越权引用。自动计划使用真实AIRuntime接口和合成Transport，验证2请求实际计数及超时/非法引用不重试且地图保持；所有密钥为synthetic，0真实外部请求。

2026-10-10 v0.12.8 / 契约0.2.20：渐进目标起点、原话能力线索、实际规划/教学复查、收起继续执行和来源/布局修正；详见docs/测试验收/渐进Agent与后台对话验收.md与ADR0035。本轮仅合成验证，0真实模型/搜索，迁移0006不变。
