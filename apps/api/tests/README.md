# apps/api/tests

后端业务、授权与持久化测试。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

`test_member_b_adapter.py` 测试 B 适配器：配置选择、目标澄清、缺 provider 降级、不可用扩展、手动/回退、语义失败及服务端材料/复核边界。全部输入与复核记录为合成数据，不证明真实领域正确性。

根目录执行 `python -m unittest discover -s apps/api/tests -v`。HTTP、任务队列及事务验收位于 `tests/integration`，需要独立 PostgreSQL 测试数据库。

`test_model_runtime.py` 验证显式模型工厂、独立预算、资料配置、形状纠错、解码 schema 投影与完整验证、续租 token/status。全部为合成/模拟传输，不发网络请求。

`test_ai_integration.py` 验证 GLM 固定路由、Tavily basic 参数、搜索预算持久化、异常脱敏、图片限制、引用与 JSON 预算；一次性 SQLite HTTP 验证 Origin/CSRF、账号上下文及答疑不写学习记录。外部传输均模拟，不使用真实密钥。
