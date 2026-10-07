# 共享接口契约

版本 v0.2.8，2026-10-07。Job新增degraded终态，要求骨架patch及脱敏error；succeeded只代表候选保存，failed无patch。前后端需同步升级；旧历史不追改。继承v0.2.4目标交流与B图文AI协议，新增答疑整轮准入/取消及内部空499的OpenAPI说明；不改变成功载荷或Schema字段。GoalDraft、GoalConversation及开始/继续/确认已实现；member_b_live与AIStatus/AIChatRequest/AIChatResponse支持固定模型图文答疑及basic搜索。保留v0.2 schema家族URI，草稿可缺项，身份来自服务端，建议须显式确认才成为GoalSpec。旧目标单次clarifications及检查仍planned；独立复核未配置，pending图候选不能接受。

- [JSON Schema](schemas/skillsmap.schema.json)：实体与请求载荷唯一字段来源，Draft 2020-12。
- [OpenAPI](api/openapi.json)：业务端点与错误。账号空间已通过 HTTP 连接后端；账号轮换会话操作不采用业务幂等表，其他写入要求幂等键。
- [生成的 TypeScript](api/contracts.ts)：由 schema 生成，禁止手工改字段。
- [样例清单](examples/manifest.json)：全部为合成模拟数据，包含明确非法样例。
- [契约语义与评审](../../docs/架构设计/接口契约与算法交接.md)：确认规则、事务和待B复核项。

修改字段后运行 `python scripts/dev/generate_contract_types.py`；检查 `python scripts/dev/generate_contract_types.py --check`。约束以 schema 与服务端校验为准，TS 不能校验范围、格式及跨字段条件。

验证：`python -m pip install -r tests/contracts/requirements.txt`，再从根目录执行 `python -m unittest discover -s tests/contracts -v`。前端JSON导出额外包含 contract_preview，保留旧原型字段；这是评审桥接，不可作为可信生产数据导入。

v0.11.3业务复用SelfReportRequest；接口描述明确非空白/不重复、同目标有效事件更正、新键更正冲突409及同键重放。无字段或迁移变更，shared版本维持0.2.6；新增更正/未对齐请求示例。

v0.2.7增加独立目标草稿PATCH请求与GoalConversation可选draft_review；保存仅规则检查，不新增turns，下一次对话移除。确认必须精确匹配保存draft_spec，建议须先采纳保存。旧数据兼容，当前调用方需同步，无新迁移。

v0.2.8增加AccountGoalExport文件协议及Schema x-contract-version生成常量，保留HTTP字段及数据库。文件布局1.0不等于业务版本，client_loaded不是原子备份，不支持恢复；JSON/Markdown只导出当前目标，记录可排除。旧prototype桥接格式继续保留。
