# tests/integration

账号、业务后端、算法和持久化的联调测试。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。

test_business_api.py：12 项既有业务事务、授权、租约与恢复检查；共用 PostgresFixture 只提供合成账号和唯一 schema 生命周期。

test_member_b_integration.py：7 项 B 适配检查，覆盖 HTTP 模式、pending 提案持久化/恢复与禁止接受、失败不发布、任务快照一致性、幂等及浏览器禁止伪造审核、可信合成候选接受/学习保留、模式冻结和非 mock 内置 worker。没有真实模型或专家调用。

配置专用 SKILLSMAP_TEST_DATABASE_URL 后运行 python -m unittest discover -s tests/integration -v。未设置或非 PostgreSQL URL 会跳过，不算验证通过；使用冻结迁移，测试只移除自己创建的 test_UUID schema。
