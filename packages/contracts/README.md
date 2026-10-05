# 共享接口契约

版本 v0.2.3，2026-10-05。账号与业务端点已有运行 API，OpenAPI 标注 implemented/planned。本次在 AuthSession/Health 的 algorithm_mode 增加 member_b_model（保留 member_b_offline），并同步示例、生成类型及调用方；保留 v0.2 schema 家族 URI，既有实体与请求字段不变。B 基础模块已接入业务候选流程，模型 provider 可显式配置，新增 member_b_live 与 AIStatus/AIChatRequest/AIChatResponse，支持固定模型的图文答疑及 basic 搜索；独立复核未配置，检查与澄清 HTTP 端点仍 planned。

- [JSON Schema](schemas/skillsmap.schema.json)：实体与请求载荷唯一字段来源，Draft 2020-12。
- [OpenAPI](api/openapi.json)：业务端点与错误。账号空间已通过 HTTP 连接后端；账号轮换会话操作不采用业务幂等表，其他写入要求幂等键。
- [生成的 TypeScript](api/contracts.ts)：由 schema 生成，禁止手工改字段。
- [样例清单](examples/manifest.json)：全部为合成模拟数据，包含明确非法样例。
- [契约语义与评审](../../docs/架构设计/接口契约与算法交接.md)：确认规则、事务和待B复核项。

修改字段后运行 `python scripts/dev/generate_contract_types.py`；检查 `python scripts/dev/generate_contract_types.py --check`。约束以 schema 与服务端校验为准，TS 不能校验范围、格式及跨字段条件。

验证：`python -m pip install -r tests/contracts/requirements.txt`，再从根目录执行 `python -m unittest discover -s tests/contracts -v`。前端JSON导出额外包含 contract_preview，保留旧原型字段；这是评审桥接，不可作为可信生产数据导入。
