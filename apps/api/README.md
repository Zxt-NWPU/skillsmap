# apps/api

业务后端工程。负责账号、持久化、授权、业务流程与算法集成。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

现已实现 FastAPI / PostgreSQL 业务服务：账号、会话、目标、图版本、学习事件、候选确认与否决、回退、独立视图版本、数据库任务队列。算法为显式演示适配器，尚未接入成员 B 的真实实现。

启动与环境见[本地全栈运行](../../docs/部署运维/本地全栈运行.md)。首次必须执行 Alembic 迁移，服务不隐式建表。`src/skillsmap` 按 core/api/services/models/repositories/integrations 分层，数据库版本位于 migrations/versions。机读接口在 packages/contracts，OpenAPI 标注 implemented/planned；检查评分、澄清接口尚未实现。
