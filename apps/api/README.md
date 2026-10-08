# apps/api

业务后端工程。负责账号、持久化、授权、业务流程与算法集成。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

现已实现 FastAPI / PostgreSQL 业务服务：账号、会话、目标、图版本、学习事件、候选确认与否决、回退、独立视图版本、数据库任务队列。算法支持 mock、member_b_offline 和显式 member_b_model；模型与可选材料文件由服务器配置，新增 member_b_live 的固定 GLM 图文答疑/图生成及 Tavily basic 搜索；已接候选绑定复核持久化与接受校验，默认未配置真实独立复核者。见 [免费图文与搜索说明](../../docs/部署运维/免费多模态AI与基础搜索接入.md)及 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。待复核候选保存为提案，可预览/否决，不能接受为正式图。

启动与环境见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)。必须执行 Alembic 迁移，服务不隐式建表。`src/skillsmap` 按 core/api/services/models/repositories/integrations 分层，数据库版本位于 migrations/versions。v0.11 增加0003私有目标交流、继续/读取/确认接口，调用 B 的规则或显式模型澄清；用户确认后才创建正式目标。机读接口在 packages/contracts，OpenAPI 标注 implemented/planned；检查评分及旧目标单次澄清预留尚未实现。见 [目标交流说明](../../docs/前端设计/目标澄清与确认流程.md)。

接入选择及信任边界见 [ADR 0009](../../docs/架构设计/decisions/0009-member-b-algorithm-adapter.md)。独立模块测试：`python -m unittest discover -s apps/api/tests -v`；真实 HTTP/PostgreSQL 联调：配置独立测试 URL 后执行 `python -m unittest discover -s tests/integration -v`。未提供 URL 的跳过不算通过。

v0.11.2工作区采用契约v0.2.6，公开区分候选保存/骨架降级/服务失败，传递安全错误与retryable。没有数据库结构变更，不修改用户原库；新终态需要前后端同步升级。见 [图任务恢复验收](../../docs/测试验收/图任务降级与失败恢复验收.md)。

2026-10-06真实PostgreSQL常规38项、有限Gemma图与澄清恢复分别验收；日常原库0003/API8000恢复、记录数量保持，仍mock。真实目标模型触发8秒规则恢复，云服务本机未配置；见 [最新验收](../../docs/测试验收/PostgreSQL与本地模型联调验收.md)。

v0.11.3：POST /learner-events复用现有契约，无新表/迁移。说明与范围不得空白或重复；同一目标锁下保证更正单链，已有幂等重放保持。当前/历史图中的能力身份可用于自述，更正不修改图/旧事件、不生成测评。验收见../../docs/测试验收/学习记录闭环验收.md。

v0.11.4：PATCH /goal-conversations/{id}/draft版本锁/幂等保存用户选择字段，返回可选draft_review规则检查，turns保持；confirm要求与保存草稿完全相同。契约0.2.7，无新迁移/模型调用，旧记录兼容读取；调用方须同步升级。

2026-10-07：当前用户配置选择member_b_live/SQLite，正常迁移0003后真实浏览器文字答疑成功一次，目标澄清一次规则回退。GLM已知目标错误用固定安全说明，不自动改写草稿。start-api.ps1 -NoWorker只在进程内暂停后台图任务；正常启动仍遵循原配置。原PG未导入，生产/多Agent/独立复核仍未验收，详见[验收](../../docs/测试验收/云模型接入与搜索额度验收.md)。

v0.11.10：0004保存候选绑定复核快照/报告，服务端依赖注入可信reviewer，默认未配；非mock接受重新验签。接B字段状态、队列取消、安全错误和同机锁。见[接入验收](../../docs/测试验收/A可靠性与B协议接入验收.md)。
