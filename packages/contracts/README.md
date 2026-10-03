# 共享接口契约

版本 v0.1.0（评审稿），2026-10-03。A 已维护机读定义和样例，B 尚未复核算法语义；不是已运行 API，也不表示算法实现完成。

- [JSON Schema](schemas/skillsmap.schema.json)：实体与请求载荷唯一字段来源，Draft 2020-12。
- [OpenAPI](api/openapi.json)：首批业务端点与错误。当前前端不发送HTTP请求。
- [生成的 TypeScript](api/contracts.ts)：由 schema 生成，禁止手工改字段。
- [样例清单](examples/manifest.json)：全部为合成模拟数据，包含明确非法样例。
- [契约语义与评审](../../docs/架构设计/接口契约与算法交接.md)：确认规则、事务和待B复核项。

修改字段后运行 `python scripts/dev/generate_contract_types.py`；检查 `python scripts/dev/generate_contract_types.py --check`。约束以 schema 与服务端校验为准，TS 不能校验范围、格式及跨字段条件。

验证：`python -m pip install -r tests/contracts/requirements.txt`，再从根目录执行 `python -m unittest discover -s tests/contracts -v`。前端JSON导出额外包含 contract_preview，保留旧原型字段；这是评审桥接，不可作为可信生产数据导入。
