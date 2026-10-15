# apps/api/src/skillsmap/services

learning_studio.py负责账号冲刺与沙盘快照；learning_insights.py负责只读盲区与跨目标候选桥。二者复用learning_footprints完整历史和当前内容有效性，读取不调用模型。route_sandbox.py只负责导入纯规划算法。见[P0/P1交接](../../../../../docs/开发协作/P0P1学习探索接入交接.md)。

共享0.2.36：practice_evidence维护服务端内容适用性：自身语义字段、传递必需先修/组成、学习边界与完整原题绑定。新反馈可跨无关工作稿扩展保持，相关修改以私有失效标记持久保存；旧记录不回填，生成中的版本保护不放宽。practice_review、Agent/B普通反馈上下文和公开validity投影统一消费。不是掌握证明，正式证据和学习安排保持原保护。

0.2.35：practice_forms核对分项覆盖子集及反馈题号/整体一致性，agent_workspace编译原分项范围/unverified；practice_review投影授权当前范围的分项观察给复习v2。语义评分仍由Agent完成，专用轮不额外写地图或掌握，无迁移。

0.2.34：practice_forms只验证分项/选项/作答与原题的精确一致性，并为绑定表单生成可读display_content；不规则评分或执行代码。practice_turn保持双次原题/版本核对，agent_workspace复制原题分项及实际作答，模型负责另轮复查与反馈；无迁移。

0.2.32：`practice_turn.py` 在推理前绑定拥有者/会话/节点原题，预检与提交限制动作，写工具在暂存前拦截；提交时重新核对目标/图/工作草稿和题目。旧普通对话协议不受影响，无数据库迁移。

0.2.31：personal_memory先相关性检索和整条出处预算；history_basis仅供内部删除/更正竞态校验，不送模型。Agent按需总结，摘要按查询筛选；goal_lifecycle在领域删除前提供记忆影响快照，并同事务处理用户选择与集合/版本变化。数据库0009不变。


0.2.28：learner_position保存Agent按目标维护的学习位置和动态能力维度，检查原句、真实节点及已完成反馈；读时验证删除/更正/版本/范围变化。Agent上下文兼顾先修记忆与已有概况，长期压缩不丢有效发现；不把自述/AI练习升级为掌握。数据库0009不变。

0.2.27：private_wiki 管理带正文引用的领域工作知识、命令暂存/复查后提交、版本/来源竞态保护与生命周期；transfer_proofs 构造服务器独有的可信迁移证明，交给B建议函数避免重复检查。不升级自述、记忆或工作知识的可信级别。

当前0.2.24：Agent对话目录/正文/记忆分页、后台租约/取消/恢复、上下文摘要、节点正文资料持久化；最多十真实来源及学习计划同事务保存，只绑定被引用/选择的条目，`page_excerpt`与`link_metadata`不混淆。模型与检索实际计数、权限/版本/原句审查继续保留，正式独立发布仍单独授权。

`rule_practice.py` 提供本地题库、独立练习记录、规则评分、跳过与候选规则复核，不使用模型或搜索。结果不是独立能力认证；正式自查/账本链路和人工内容复核仍需后续接入。

目标、树、状态、资源、自查、对话及变更的业务编排。

`business.py` 管已实现的目标/图/事件/视图流程；`jobs.py` 管候选任务与租约；`graph_service.py` 提供版本、幂等及图操作。`goal_conversations.py` 管私有目标草稿和确认，推理在事务外，提交时检查身份与会话版本。正式评分尚未实现；节点资料见下方agent_resources，链接和正文不代表质量已核验。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。
`ai_service.py` 编排 WorkBuddy 图文答疑与可选的 WorkBuddy 普通搜索；来源由后端编号，不写图、学习事件或测评结果。运行配置、超时、取消、锁和预算由服务端 Settings/AIRuntime 管理，详见[WorkBuddy接入说明](../../../../../docs/部署运维/WorkBuddy反向代理接入与搜索实测.md)。

`reply_to_request` 在消费完整请求体后监听ASGI断开，传取消标记给同步工作线程；收到取消后不启动后续外部阶段，结束时清理监听。整轮预算/准入由AIRuntime维护；异步任务组中的业务错误原样重抛，不丢失错误码。

jobs.py公开degraded终态：骨架patch与脱敏error/warnings共同保存。succeeded只是候选保存，失败无patch；任务保存不写正式图或能力证明，不自动重试，旧历史不追改。

BusinessService.self_report在目标锁下防止更正分叉，保持追加事件/幂等/历史范围；非空白说明和去重复范围校验。自述始终未验证，不替代B账本或能力映射。

GoalConversationService.save_draft独立合并用户字段、规则检查，不调用provider；保存加版本、不加turns，新对话移除draft_review，confirm核对精确保存稿。

历史版本 v0.11.8：goal_conversations 为当时的 GLM 接入失败附加固定安全解释，保留规则问题/草稿，不透传供应商原始消息；此记录不表示当前仍支持 GLM。

v0.11.10：goal_conversations持久化B field_state与部分提案、不自动写稿。jobs取消/租约保护；candidate_reviews保存私有签名报告与快照、公开白名单摘要，非mock接受实时绑定校验。默认无真实reviewer。

v0.12.4：`agent_goal_flow.py` 在Agent业务层整理多轮草稿，保留用户原句和建议状态，B算法仍只返回提案；`agent_conversations.py` 自主模式自动确认/绑定/排队及保存未核验自述。`jobs.py` 自动发布仍要求有效独立复核；pending投影不写正式图或事件。历史manual请求兼容。

live自主Agent目标使用agent_draft/organize_agent_draft，不调用B字段关键词/完成条件解析；GoalConversation内部确认只接受绑定运行、已保存完整目标。旧人工和offline仍保留规则。搜索由Agent工具按需发起；原始记录给Agent解释，正式发布与可信证据保护保留。

Web0.12.7：agent_workspace.py管理同基线工作图投影/差分/历史恢复、Agent计划及开放领域练习记录。复用原会话/Job/Patch，0006不变；业务queue的working_patch_id仅为内部参数，外部载荷不能赋值。jobs在有效自动live图后最多1次无搜索计划推理，计入实际calls_issued；计划失败保留图。learning_workspace主自主模式只读Agent产物，旧手动正式图兼容B规则。自然更正追加事件，可信证据不自动升级。

2026-10-10 v0.12.8 / 契约0.2.20：渐进目标起点、原话能力线索、实际规划/教学复查、收起继续执行和来源/布局修正；详见docs/测试验收/渐进Agent与后台对话验收.md与ADR0035。本轮仅合成验证，0真实模型/搜索，迁移0006不变。

Web0.12.9：`personal_memory.py`保存Agent摘要/标签/原句、按拥有者和相关性有界检索，软删除与版本冲突保护。`agent_conversations.py`自动写记忆和只读工具上下文，并管理会话名称/归档；不向Agent传入已删除记忆列表，不将摘要授予可信能力。工作图可0版本但需内部working_patch_id，正式发布权限保持。

v0.12.11：agent_tasks.py领取/续租/输出检查点及停止保护；agent_context.py保留原句的摘要与回退；collection_pages.py绑定查询的游标分页；agent_events.py只读持久进度；agent_resources.py拥有者节点资料。个人记忆检索覆盖全部有效数据、流式有界选择；旧同步/数组接口兼容。节点资料保持未核验，不替代正式证据。

- `graph_commands.py`：后端增量命令、暂存与版本检查；`goal_lifecycle.py`：领域归档/恢复、记录保留。

2026-10-12在线个性化收尾：`learning_algorithm_context.py`从同一拥有者快照重算账本、规则建议和节点资料排序；普通练习、绑定题目的AI反馈、正式检查可信状态、跨目标映射及资料均进入稳定决策指纹。`learning_workspace.py`保留A的学习位置/节点资料；过期计划保存历史且列出原因。`agent_workspace.py`保存私有计划/题目绑定，公开对话移除侧带；迟到安排在写入前重新校验，读取不调用模型。共享0.2.29，数据库迁移仍0009。
