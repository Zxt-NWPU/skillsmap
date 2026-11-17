# apps/api/tests

2026-11-17：`test_learning_history.py`使用临时SQLite与合成供应商，验证完整AI练习/项目/反馈导出、原答/帮助/原版本、旧题正文恢复、超过聊天窗口的归档历史、删除节点与失效状态、账号/目标隔离、隐私排除及超限明确失败；不读取日常库、不调用真实模型。

2026-10-16：`test_execution_projection.py`以合成历史验证内部诊断码的只读投影、普通HTTP历史恢复、原记录不变与公开枚举保持；`test_agent_source_reader.py`增加当前消息明确链接、去重/公网限制和禁网保护；`test_agent_reasoning.py`覆盖新工具观察后的空正文恢复、重复观察不重试及全局上限。实际DeepSeek案例另存AIC就绪审查，不能把合成Transport说成供应商实测。

`test_practice_turn.py`：专用练习原答案/帮助、旧题精确读取、错误范围、版本过期和迟到结果、写工具拦截及复查。临时SQLite、合成供应商，无真实模型或主库写入。

`test_learner_position.py`含11项真实HTTP/临时SQLite与合成模型测试：未知/持久位置、跨账号与原句拒绝、实际反馈而非仅题目、记忆删改失效、增量/范围、新目标先建树、旧线程与压缩。无真实模型请求；生产库不写入。

2026-10-11新增`test_messages_stream.py`：真实协议合成SSE的thinking/text/tool/citation/usage、完整结束、畸形块、取消及保护；`test_agent_source_reader.py`核对实际HTML锚点及危险链接过滤；workspace补十来源计划持久化、两不同查询、沿观察链接及收尾预算。上游/数据全部合成，不能冒充实际供应商验收；真实报告另见docs/测试验收。

test_merge_migration.py在独立临时SQLite验证新0003/B0004/A旧0004/两表均有、未知结构拒绝、唯一0005和原记录保持；不升级日常库。test_candidate_review_workflow.py补GLM生成身份与实际runtime型号一致性回归。

后端业务、授权与持久化测试。

`test_source_urls.py`使用实际共享格式校验国际化链接、转义/参数保持和危险URL拒绝；`test_deepseek_search.py`及`test_agent_conversations.py`覆盖原生/Tavily规范化、引用/去重、中文来源HTTP保存恢复、全部非法来源在规划前停止。均为合成Transport/临时SQLite，0收费API。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

`test_member_b_adapter.py` 测试 B 适配器：配置选择、目标澄清、缺 provider 降级、不可用扩展、手动/回退、语义失败及服务端材料/复核边界。全部输入与复核记录为合成数据，不证明真实领域正确性。

根目录执行 `python -m unittest discover -s apps/api/tests -v`。HTTP、任务队列及事务验收位于 `tests/integration`，需要独立 PostgreSQL 测试数据库。

`test_model_runtime.py` 验证显式模型工厂、独立预算、资料配置、形状纠错、解码 schema 投影与完整验证、续租 token/status。全部为合成/模拟传输，不发网络请求。

`test_goal_conversations.py` 的12项用例使用唯一临时SQLite文件，显式Alembic迁移后通过真实HTTP验证私有草稿、确认、恢复、幂等、越权/CSRF、并发冲突、上限及两种合成模型配置/失败/预算。根 `tests/integration/test_goal_conversation_api.py` 复用这些用例，需专用PostgreSQL URL；缺配置时跳过，不计入通过。

`test_ai_integration.py` 验证 GLM 固定路由、Tavily basic 参数、搜索预算持久化、异常脱敏、图片限制、引用与 JSON 预算；一次性 SQLite HTTP 验证 Origin/CSRF、账号上下文及答疑不写学习记录。外部传输均模拟，不使用真实密钥。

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

test_agent_tasks_context.py验证后台202/领取/中断/进程丢失/摘要原句/坏摘要回退/1001条记忆与201条会话/事件隔离；test_agent_source_reader.py验证合成正文、安全地址与工具反馈。test_agent_workspace.py增加双布局和节点资料。所有新增测试无真实模型/搜索/网页抓取。

2026-10-11 Web0.12.12 / 契约0.2.23：主文字真实SSE推理增量、供应商默认输出额度及完整保存、助手无外框和主题轻渐变。云图以cloud-working-graph.md/output_schema统一source_ids与复查格式，保留来源/版本/权限保护。实际16模型尝试/2原生搜索HTTP，余额拒绝后停止，最终建图与中文全文仍待复测；详见docs/测试验收/流式推理与地图失败排查验收.md和ADR0040，不自动提交推送。

- `test_graph_commands.py`：8项增量、结构、原子性和领域归档检查。完整合成回归可用`python scripts/dev/run_api_tests.py --fast-passwords`：仅测试进程使用较低Argon2计算参数；生产哈希不变，固定交付另验默认认证。

`test_active_diagnosis.py`：合成模型工具与真实临时HTTP/SQLite，诊断生命周期、范围修正、并发依据变化和取消不写图。
