# GLM模型切换与无搜索联测验收

日期：2026-10-07。文本`glm-4.5-air`，识图`glm-4.6v`；Tavily仍basic。两款GLM是付费API，按平台规则使用赠送资源包抵扣；不能称永久免费，也不能保证不再出现拥堵。

## 当前实现

用户明确授权替换原文本`glm-4.7-flash`和视觉`glm-4.6v-flash`。统一服务端型号、状态接口、任务记录、前端默认显示，契约0.2.12兼容旧回复；保留关闭思考、调用预算、超时、单进程准入和发布门槛。密钥始终仅从本地环境配置加载，未提交。代码不允许客户端选型、自动升级或替换搜索服务。

扩展复测定位到B的_provider_safe_graph投影遗漏SkillGraph必需的warnings字段，ContractJSONProvider重新校验该投影时会将合法候选误拒绝为INVALID_GRAPH。修复仅增加空warnings列表，不外传原始警告文本。新增实际MemberB adapter→ContractJSONProvider回归：修复前稳定失败，修复后结构通过、输入不变、原始警告不泄露。

本次同时包含本地规则练习/候选检查：16道已编写题目、账号内保存/评分/恢复/跳过，结果仅表示题目限定范围。普通作答独立性unknown，有帮助为assisted；不写正式掌握证据。候选规则检查不能授予语义通过或发布权限。详见[ADR0022](../架构设计/decisions/0022-local-rule-practice.md)。

## 无搜索真实联测

真实HTTP使用合成数据和独立临时SQLite，后台worker关闭。AIRuntime.search/_search禁止，transport仅允许GLM端点。图谱材料为人工合成固定样例，未读取或检索真实网页，未伪造独立审核记录。

| 功能 | 最终结果与边界 |
| --- | --- |
| 文本答疑 | 4.5-Air真实调用成功 |
| 识图与讲解 | 4.6V识别矩阵1 2 / 3 4，4.5-Air后续讲解成功 |
| 单轮及多轮目标澄清 | 输出被当前业务接受，但完整目标建议仍未生成，新字段提案接入仍待完成 |
| 初始技能图 | 6个操作，结构passed、语义pending，只可预览/否决 |
| 技能图扩展 | 修复后一次模型调用返回5个操作，结构passed、语义pending，原图未变 |
| 候选本地规则检查 | 结构passed、语义pending，发布授权false，0模型调用 |
| 本地自查及历史恢复 | 正确作答保存/恢复，独立性unknown、0正式学习事件 |

该轮共9次GLM请求，全部HTTP200，没有1305；搜索请求/credits均0。记录输入15605、输出4401 Token。只证明本轮案例，不代表所有图片准确、内容知识已核验或长期服务稳定。平台资源包抵扣及实际扣费以账户账单为准。

## 回归与迁移

- `python -m unittest discover -s algorithms/tests -q`：304项通过。
- `python -m unittest discover -s apps/api/tests -q`：98项通过。
- `python -m unittest discover -s tests/contracts -q`：12项通过。
- `python scripts/dev/generate_contract_types.py --check`：生成类型一致。
- `npm run build`（apps/web）：模型切换后TypeScript/Vite构建通过，随后扩展修复未修改前端。
- 规则练习此前5组真实HTTP浏览器联测通过；不等于本轮再测了全部前端功能。
- 新0004迁移只增加rule_practices表；临时SQLite0003→0004验证原用户/目标/事件保留。本轮未升级日常库，未验收PostgreSQL新迁移。

所有模型联测仅使用合成问题、图片、基础图及临时数据库，临时库已清理；没有真实用户掌握认证或学习收益结论。正式/checks、完整目标字段建议接入、候选独立语义复核及练习导出仍待完成。

原始本地报告位于artifacts/reports/glm-no-search-retest-20261007，未作为自动产物上传；仓库保留本篇可分享验收摘要。
