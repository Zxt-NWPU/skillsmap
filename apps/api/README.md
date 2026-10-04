# apps/api

业务后端工程。负责账号、持久化、授权、业务流程与算法集成。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

现已实现 FastAPI / PostgreSQL 业务服务：账号、会话、目标、图版本、学习事件、候选确认与否决、回退、独立视图版本、数据库任务队列。算法支持显式 mock 演示和 member_b_offline 基础流程；后者调用成员 B 的图生成/修订模块，尚未配置真实模型、搜索或资料 provider。待复核候选保存为提案，可预览/否决，不能接受为正式图。

启动与环境见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)。首次必须执行 Alembic 迁移，服务不隐式建表。`src/skillsmap` 按 core/api/services/models/repositories/integrations 分层，数据库版本位于 migrations/versions。机读接口在 packages/contracts，OpenAPI 标注 implemented/planned；检查评分、澄清接口尚未实现。

接入选择及信任边界见 [ADR 0009](../../docs/架构设计/decisions/0009-member-b-algorithm-adapter.md)。独立模块测试：`python -m unittest discover -s apps/api/tests -v`；真实 HTTP/PostgreSQL 联调：配置独立测试 URL 后执行 `python -m unittest discover -s tests/integration -v`。未提供 URL 的跳过不算通过。
