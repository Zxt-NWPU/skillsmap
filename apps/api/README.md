# apps/api

业务后端工程。负责账号、持久化、授权、业务流程与算法集成。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

现已实现 FastAPI / PostgreSQL 业务服务：账号、会话、目标、图版本、学习事件、候选确认与否决、回退、独立视图版本、数据库任务队列。算法支持 mock、member_b_offline 和显式 member_b_model；模型与可选材料文件由服务器配置，新增 member_b_live 的固定 GLM 图文答疑/图生成及 Tavily basic 搜索；没有独立复核服务。见 [免费图文与搜索说明](../../docs/部署运维/免费多模态AI与基础搜索接入.md)及 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。待复核候选保存为提案，可预览/否决，不能接受为正式图。

启动与环境见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)。必须执行 Alembic 迁移，服务不隐式建表。`src/skillsmap` 按 core/api/services/models/repositories/integrations 分层，数据库版本位于 migrations/versions。v0.11 增加0003私有目标交流、继续/读取/确认接口，调用 B 的规则或显式模型澄清；用户确认后才创建正式目标。机读接口在 packages/contracts，OpenAPI 标注 implemented/planned；检查评分及旧目标单次澄清预留尚未实现。见 [目标交流说明](../../docs/前端设计/目标澄清与确认流程.md)。

接入选择及信任边界见 [ADR 0009](../../docs/架构设计/decisions/0009-member-b-algorithm-adapter.md)。独立模块测试：`python -m unittest discover -s apps/api/tests -v`；真实 HTTP/PostgreSQL 联调：配置独立测试 URL 后执行 `python -m unittest discover -s tests/integration -v`。未提供 URL 的跳过不算通过。
