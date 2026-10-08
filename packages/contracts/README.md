版本 v0.2.13，2026-10-08。工作区快进合入 B 1901b79，并保留 A 尚未提交的 JobCancelRequest、错误诊断、CandidateReviewSummary 和 GraphPatch.review_summary。新增候选绑定图审核报告及 `{candidate, review}` 成对结果；规则练习、旧模型回复兼容和多轮字段协议均保留。TypeScript 从合并后的 Schema 生成，本段不表示这些工作区扩展已发布到远端。

A 工作区已接字段状态、原句审阅与显式采纳保存，并有私有报告保存和发布前验签基础设施；真实人工身份/权限、正文采集、决定提交页面和业务流程仍待完成。图审核报告与规则检查不等于发布事务。Job 的 degraded 要求骨架 patch 及脱敏 error，succeeded 只代表候选保存；正式目标仍须用户确认。后续v0.11.11用兼容0005解决迁移碰撞并通过临时SQLite/API回归，日常库/新PG未升级。Agent统一动作协议仍待设计，当前答疑不具备工具执行能力。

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


v0.2.9 adds the multi-turn goal field proposal protocol. Legacy Clarification fields and suggested_spec meaning stay unchanged; field_proposals is optional. GoalConversation.field_state records unknown, needs_clarification, suggested, explicit, or cleared. Only adopted or edited values belong in draft_spec. Evidence uses zero-based half-open Unicode code-point offsets; the business adapter must bind and check conversation versions.

The algorithm response is GoalFieldProposalResult: persist `clarification` on the new turn and merge `field_state_updates` into GoalConversation.field_state. This wrapper is not a business endpoint response and does not authorize saving proposal values into draft_spec.

v0.2.10 增加本地 RulePractice 和 RuleReview 协议。练习保存题目范围、帮助自述、结果和历史，不写正式掌握证据；RuleReview 不允许语义通过或发布授权。正式 `/checks` 仍 planned，新增 `/rule-practices` 与候选规则检查接口已实现。数据库增加0004，仅用于独立练习记录。

v0.2.11：AIStatus.text_model 与 AIChatResponse.model 允许 glm-4.5-air 和旧 glm-4.7-flash，以兼容历史回复。当前服务端固定选择用户授权的 glm-4.5-air；此枚举不允许客户端指定模型。识图与基础搜索不变。

v0.2.12：视觉状态和回复型号支持 glm-4.6v，并保留 glm-4.6v-flash 历史回复；当前服务端固定 glm-4.6v，客户端不能指定或切换型号。

v0.2.13：新增 `GraphCandidateReviewReport` 与 `GraphCandidateReviewResult`，用于候选绑定的审核报告及原候选配对。字段提案复用既有 `GoalFieldProposalRequest/Result`。审核结果绑定候选、目标/图版本、来源快照和审核身份；调用方必须按当前数据复核绑定，报告自身不创建或发布候选。
