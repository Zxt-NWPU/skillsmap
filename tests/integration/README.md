# tests/integration

`test_goal_conversation_api.py` 复用账号目标交流的12项HTTP用例，使用独立PostgreSQL测试schema并迁移至head；缺 `SKILLSMAP_TEST_DATABASE_URL` 时跳过，不计作通过。对应SQLite自包含检查在apps/api/tests。

账号、业务后端、算法和持久化的联调测试。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

test_business_api.py：12 项既有业务事务、授权、租约与恢复检查；共用 PostgresFixture 只提供合成账号和唯一 schema 生命周期。

test_member_b_integration.py：7 项 B 适配检查，覆盖 HTTP 模式、pending 提案持久化/恢复与禁止接受、失败不发布、任务快照一致性、幂等及浏览器禁止伪造审核、可信合成候选接受/学习保留、模式冻结和非 mock 内置 worker。没有真实模型或专家调用。

配置专用 SKILLSMAP_TEST_DATABASE_URL 后运行 python -m unittest discover -s tests/integration -v。未设置或非 PostgreSQL URL 会跳过，不算验证通过；使用冻结迁移，测试只移除自己创建的 test_UUID schema。

`test_live_model.py`：只有 `SKILLSMAP_LIVE_MODEL_TEST=1` 才调用真实已配置模型，使用合成账号目标验证 HTTP→队列→模型→PostgreSQL 待审候选、实际调用记录和禁止发布 pending。还需模型环境及专用测试 URL；默认跳过。配置见 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。
