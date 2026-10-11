# apps/api

2026-10-11 Web0.12.10：云图内部输出支持source_ids，服务器从实际materials/已有图目录编译SourceRef后继续完整校验；未知/重复ID或冲突元数据反馈模型修正，公共契约0.2.21和迁移0007不变。可见品牌改为“学有所程 / Zhituvia”，技术标识保持skillsmap。见[本轮验收](../../docs/测试验收/地图主界面与任务反馈验收.md)及ADR0038，本轮仅合成验证、0付费调用。

2026-10-10当前v0.12.8 / 契约0.2.20：目标种子与后续工作patch、原句能力共享记忆、主对话/答疑/地图/安排另次复查；默认上限6，已检索材料复用，取消/预算/权限保持。0006不变，0本轮真实模型/搜索。见[渐进Agent验收](../../docs/测试验收/渐进Agent与后台对话验收.md)。以下为历史记录。
当前运行时只接受WorkBuddy代理，模型身份为`workbuddy/deepseek-v4.1-flash`；文本、JSON、识图和普通搜索都经127.0.0.1代理。旧GLM、官方DeepSeek、Tavily和通用直连配置明确拒绝。`member_b_live`是唯一联网算法模式；`mock`、`member_b_offline`不调用模型。独立模型审核未配置，模型候选保持pending；历史审核、签名与用户记录保持原样。当前契约0.2.25、迁移0008。

## 历史验收与版本记录

以下日期记录保留用于审计，不是当前模型接入或数据库版本说明。

2026-10-10历史快照v0.12.8 / 契约0.2.20：目标种子与后续工作patch、原句能力共享记忆、主对话/答疑/地图/安排另次复查；默认上限6，已检索材料复用，取消/预算/权限保持。见[渐进Agent验收](../../docs/测试验收/渐进Agent与后台对话验收.md)。

2026-10-09当前v0.12.3/契约0.2.16：DeepSeek native搜索已接普通答疑/Agent/图资料，复用DeepSeek key、独立Messages端点，最多一次search且计入模型请求。GLM仍Tavily basic，明确选择、无回退；0本轮真实模型/搜索。见[原生搜索验收](../../docs/测试验收/DeepSeek原生搜索接入验收.md)。此前v0.12.0已接Agent会话/历史、单行动及候选审查；只读恢复/规则学习不推理，旧说明按日期保留。

需迁移至0006。DeepSeek调用默认关闭，真实测试必须用户明确授权；人工角色与签名key默认未任命。不能直接运行包含live脚本的全integration discover；优先固定check_delivery.py --postgres白名单，避免误触真实模型。

业务后端工程。负责账号、持久化、授权、业务流程与算法集成。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

现已实现FastAPI/PostgreSQL业务服务：账号、会话、目标、图版本、学习事件、候选确认与否决、回退、独立视图版本和数据库任务队列。算法支持mock、member_b_offline及显式member_b_live WorkBuddy代理。候选绑定复核、签名校验、授权人工审核与发布保护仍保留；无独立审核来源时不产生通过或发布授权。当前接入见[WorkBuddy反向代理指南](../../docs/部署运维/WorkBuddy反向代理接入与搜索实测.md)。

启动与环境见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)。必须执行 Alembic 迁移，服务不隐式建表。`src/skillsmap` 按 core/api/services/models/repositories/integrations 分层，数据库版本位于 migrations/versions。v0.11 增加0003私有目标交流、继续/读取/确认接口，调用 B 的规则或显式模型澄清；用户确认后才创建正式目标。机读接口在 packages/contracts，OpenAPI 标注 implemented/planned；检查评分及旧目标单次澄清预留尚未实现。见 [目标交流说明](../../docs/前端设计/目标澄清与确认流程.md)。

接入选择及信任边界见 [ADR 0009](../../docs/架构设计/decisions/0009-member-b-algorithm-adapter.md)。独立模块测试：`python -m unittest discover -s apps/api/tests -v`；合成HTTP/PostgreSQL联调：显式配置独立本机`*_tests` URL后执行`python scripts/release/check_delivery.py --postgres`固定白名单（排除live模型脚本）。未提供 URL 的跳过不算通过。

v0.11.2工作区采用契约v0.2.6，公开区分候选保存/骨架降级/服务失败，传递安全错误与retryable。没有数据库结构变更，不修改用户原库；新终态需要前后端同步升级。见 [图任务恢复验收](../../docs/测试验收/图任务降级与失败恢复验收.md)。

2026-10-06真实PostgreSQL常规38项、有限Gemma图与澄清恢复分别验收；日常原库0003/API8000恢复、记录数量保持，仍mock。真实目标模型触发8秒规则恢复，云服务本机未配置；见 [最新验收](../../docs/测试验收/PostgreSQL与本地模型联调验收.md)。

v0.11.3：POST /learner-events复用现有契约，无新表/迁移。说明与范围不得空白或重复；同一目标锁下保证更正单链，已有幂等重放保持。当前/历史图中的能力身份可用于自述，更正不修改图/旧事件、不生成测评。验收见../../docs/测试验收/学习记录闭环验收.md。

v0.11.4：PATCH /goal-conversations/{id}/draft版本锁/幂等保存用户选择字段，返回可选draft_review规则检查，turns保持；confirm要求与保存草稿完全相同。契约0.2.7，无新迁移/模型调用，旧记录兼容读取；调用方须同步升级。

2026-10-07：当前用户配置选择member_b_live/SQLite，正常迁移0003后真实浏览器文字答疑成功一次，目标澄清一次规则回退。GLM已知目标错误用固定安全说明，不自动改写草稿。start-api.ps1 -NoWorker只在进程内暂停后台图任务；正常启动仍遵循原配置。原PG未导入，生产/多Agent/独立复核仍未验收，详见[验收](../../docs/测试验收/云模型接入与搜索额度验收.md)。

v0.11.10：0004保存候选绑定复核快照/报告，服务端依赖注入可信reviewer，默认未配；非mock接受重新验签。接B字段状态、队列取消、安全错误和同机锁。见[接入验收](../../docs/测试验收/A可靠性与B协议接入验收.md)。

v0.12.1：`experience.py`提供独立离线体验工厂，新库迁移使用显式连接，不读用户配置。Agent actions的record-learning复用SelfReportRequest，同事务保存事件/完成提议；dismiss复用EmptyRequest，限目标或自述提议。线程→目标锁，账号/目标/动作验证，地图否决仍使用patch接口。体验与日常库分开。

v0.12.2 / 契约0.2.15：Agent JSON工具反馈与行动复查，云图完整约束有界修正，安全ExecutionTrace持久化；DeepSeek规划/图任务启用high思考，次数/时限可配置。详见[ADR0029](../../docs/架构设计/decisions/0029-agent-tool-feedback-and-full-graph-repair.md)。无新增迁移，真实效果待获批复测。

2026-10-10 Web0.12.9 / 契约0.2.21 / 迁移0007：`user_memories`持久标签记忆、拥有者检索/删除，`agent-conversations/catalog`和版本化PATCH管理对话；实际provider推理回传各轮，完整图输出与本地差分、0版本工作图标记和可恢复搜索。迁移回填旧原话为未核验记忆，旧表保持；运行前备份。详情见[验收](../../docs/测试验收/个人记忆与逐轮推理验收.md)。
