# 成员 B 算法实现与成员 A 接入状态

更新日期：2026-10-05。A 对照版本：main `b30ffb09b5783810133dcc3a9f15c7329920a8eb`；B 对照范围：当前本地算法实现及三对话适配结果。

本文件整合代码复核、缺陷修复和 A/B 接入差异，随本轮 B 算法交付提交到 GitHub。原始 `artifacts/reports` 复核及运行产物留在本地；阅读本文件不依赖那些被 Git 忽略的文件。后续变更应按实际代码更新版本、验证结果及未完成项。

产品要求以 [SkillsMap 产品设计理念](../设计阶段/SkillsMap产品设计理念.md) 为准。本文件记录实现状态，不新增产品需求。B 负责算法与离线评测，A 负责账号、授权、业务流程、数据库和前端；下文“尚未接入”指 B 的方法尚未进入 A 对应用户流程。

## 1. 当前交付结论

B 已形成可调用的目标理解、图生成与修订、固定检查评分、能力证据账本、下一步规划、资源排序和 Wiki 编译模块，并完成正式业务对象的内部组合验证。A 原有历史回退与 B 新版本校验的兼容错误已修复。

A 当前直接调用 B 的目标/图模块；检查、能力账本、规划、资源和 Wiki 的算法结果仍主要用于内部组合与离线实验。默认 A 工厂没有配置真实模型、资料及独立复核依赖，待复核候选只能预览或否决。

此前独立发现的四项算法边界/测试缺口已修复，修复行为见第 5 节，最新验证记录见第 6 节。B 的方法交付与 A 的业务接入分别记录；完整账号学习闭环仍需完成第 4 节的接入工作。

## 2. B 已实现的能力

| 能力 | 已有实现 | 调用入口与代码 | 验证边界 |
|---|---|---|---|
| 目标理解与澄清 | 识别结构化目标缺项、返回澄清问题；可处理可选模型草案与原文证据，保留用户已有字段；引文定位回原句，否定或范围角色冲突时澄清 | [goal_understanding/api.py](../../algorithms/src/skillsmap_algorithms/goal_understanding/api.py)：`clarify_goal` | HTML 短引用不能扩写未陈述能力；截短引文不能删掉原句否定。目标建议仍需用户确认，规则校验不等于任意自然语言语义均已证明 |
| 初始图候选 | 按目标生成候选、校验既有契约和关系；支持注入候选 provider、资料及独立复核记录；缺来源时输出明确待复核骨架 | [graph_generation/api.py](../../algorithms/src/skillsmap_algorithms/graph_generation/api.py)：`generate_candidate` | 缺资料骨架不是已经核验的完整知识树；结构合法不等于语义审核通过 |
| 图演化与局部修订 | 能力身份/范围校验、目标边界、版本约束、候选排序、影响分析与映射；保留三类关系、all/any 先修及 required/optional 条件 | [graph_evolution/api.py](../../algorithms/src/skillsmap_algorithms/graph_evolution/api.py)：`propose_revision`、`validate_revision`、`propose_revision_with_report`、`analyze_revision` | 排序代理分不代表真实学习收益；返回提案与分析，不直接发布正式图或清空学习记录 |
| 现有 A 回退兼容 | 接受 A 在单个显式 rollback proposal 中提供的合法历史版本；顶层显式版本优先；限制同目标、单条历史、正整数及版本先后 | 同上，`_legacy_rollback_source_versions_context` | 模型响应不能走兼容分支；B 不查询历史数据库，也不独立证明历史快照存在；语义审核门槛保留 |
| 固定检查与评分 | JS/CSS 小范围公开检查、确定性答案检查、正式答案请求转换；区分通过、失败、不确定、帮助下表现与独立性 | [assessment/api.py](../../algorithms/src/skillsmap_algorithms/assessment/api.py)：`get_public_checks`、`grade_answer`、`grade_business_answer` | 不是任意领域自动命题/自动评分服务；独立观测必须由服务端单独提供，用户自报无帮助不够证明独立作答 |
| 错因诊断候选 | 针对支持的问题输出候选检查，保留候选 ID、覆盖范围和依据，供规划器选择 | 同上：`propose_checks` | 需要业务发放流程及明确节点映射；候选不等于已经发给用户的正式 Check |
| 能力证据账本 | 按稳定能力身份和范围组织证据，区分自述/帮助/mock/独立验证/冲突；去重、保留更正历史、缩小范围后排除旧证据、按截点回放；图回退保留事件；所有测评证据限制到实际评分覆盖 | [learner_modeling/api.py](../../algorithms/src/skillsmap_algorithms/learner_modeling/api.py)：`build_learner_state`、`build_learner_state_from_business` | 服务端可信 ID、顺序、范围映射单独传入；正式事件原文不补造 graph_version。有效范围取授权 scope 与 assessment.coverage 的受控交集，原始事件保留 |
| 下一步规划 | 直接消费账本和诊断输出，处理必要/择一/可选先修、目标排除范围、学习时间/调用/新增节点预算；支持拒绝检查后的学习动作与局部展开建议 | [planning/api.py](../../algorithms/src/skillsmap_algorithms/planning/api.py)：`plan_next_actions` | 当前是透明规则和评分的下一步建议，不是已训练的长期最优学习策略；不自动执行展开或写路线存储 |
| 资源排序 | 对调用方提供的资源做节点/范围与基础适配；保留显式映射、未知难度、未核验访问状态及质量依据 | [resource_ranking/api.py](../../algorithms/src/skillsmap_algorithms/resource_ranking/api.py)：`rank_resources` | 尚无实际资源抓取、正文核验及质量审核服务；缺少质量证据时不补造质量分 |
| Wiki 编译 | 学习事件引用与知识来源引用分离；检查缺引用、冲突、无效来源、所有者和私有事件边界；生成保留更正链的版本提案 | [wiki_compilation/api.py](../../algorithms/src/skillsmap_algorithms/wiki_compilation/api.py)：`compile_wiki` | 由调用方提供授权事件与来源；输出待审提案，无数据库写入；不等于已上线个人/领域 Wiki 服务 |
| 可选模型客户端 | 提供环境配置、HTTP provider、配置状态和失败处理，供图模块显式注入 | [graph_generation/provider.py](../../algorithms/src/skillsmap_algorithms/graph_generation/provider.py) | 客户端代码和本地测试存在；A 工厂未配置，最新实验没有真实模型/网络调用 |
| 离线对照与统一评测 | 图、记忆、规划、Wiki、资源基线/部分消融；记录输入哈希、方法版本、分母、未执行项与失败信号 | [evaluation](../../algorithms/evaluation/README.md)、[baselines](../../algorithms/baselines/README.md) | 手写合成输入、待专家审核；已有自动指标不能证明用户学习效果或比赛创新收益 |

另保留 [soft_bkt.py](../../algorithms/src/skillsmap_algorithms/learner_modeling/soft_bkt.py) 的可选软证据 BKT 基线，默认关闭且未校准。Mamba、扩散候选、复杂 MPC/策略演化属于条件研究，尚未完成训练与效果验证，应与上述已实现模块分开登记。

## 3. A 已经接入的 B 能力

实际调用位于 [MemberBAlgorithmAdapter](../../apps/api/src/skillsmap/integrations/member_b_algorithm.py)，模式选择位于 [algorithm_adapter.py](../../apps/api/src/skillsmap/integrations/algorithm_adapter.py)。

| A 调用 | B 入口 | 当前实际行为 |
|---|---|---|
| initial 图候选任务 | `generate_candidate` | 可调用；默认缺 provider/资料时返回待复核骨架 |
| expand | `propose_revision` | 调用链存在；默认无修订 provider，明确报告来源不足，不伪造展开成功 |
| manual 手动补充 | `propose_revision` | 返回用户补充的待复核候选，不自动成为已核验知识 |
| rollback 历史结构回退 | `propose_revision` | 本轮已恢复旧输入兼容；授权历史快照由 A 提供，审核仍须满足接受条件 |
| 修订复核 | `validate_revision` | A 接受候选前按正式流程继续复核；B 不替代 A 的授权、事务及用户选择 |
| 内部目标澄清 | `clarify_goal` | A 的 `clarify` 方法可调用；正式目标交流 HTTP 流程尚未接入，当前调用也没有注入目标模型 provider |

A 负责分配业务 ID、任务、正式图版本和学习事件存储。当前存在直接调用，不应把检查/路线/Wiki 未接入扩大解释为所有 B 能力都未接入。

## 4. B 已有、A 尚未兼容或完整接入的能力

此表表示方法交付与业务接入的差异。保留这些能力，后续接入时由 A 提供授权、配置、持久化和用户流程。

| 编号 | B 已有能力 | A 现在缺少什么 | 后续接入应保留的语义 |
|---|---|---|---|
| U01 | 可选模型/资料/审核依赖入口 | 默认工厂没有配置真实 provider、资料 resolver 和独立复核 resolver | 显式配置和调用预算；来源不足、超时、待复核如实报告；模型输出不能自己给自己审核 |
| U02 | 带草案证据的目标澄清 | 缺对话式 HTTP 接口、会话状态和用户确认流程 | 用户已填字段优先；不编造当前基础、边界或验收条件；保留原句证据校验与歧义澄清 |
| U03 | 多候选排序、身份对齐和影响分析 | A 未展示/消费全部内部分析依据；真实树合并和能力迁移业务尚缺 | 稳定 ID、scope、来源与映射不丢失；代理分只作为解释，不能冒充学习收益 |
| U04 | 公开检查、正式答案转换和评分 | 缺实际发题、作答/拒绝、服务端评分、帮助观测及评分事件保存流程 | 公开题与评分规则分开；独立性由服务端确定；实际检查覆盖和授权范围均限制有效证据 |
| U05 | 错因诊断与候选选择 | 缺邀请/拒绝流程及诊断到图节点的可靠映射 | 原候选 ID、coverage 和依据完整保留；拒绝检查不删除学习证据 |
| U06 | 范围证据账本、更正、冲突与历史状态 | A 已保存原始自述，但未调用账本计算/保存账号当前能力及共享能力 | 自述不直接等于独立掌握；授权事件、可信顺序与范围映射分别管理；更正保留历史 |
| U07 | 正确处理可选/择一先修的内部规划 | A 显示转换丢失 `requirement`、`prerequisite_group`，详情/路线可能把可选或择一先修都显示为必学 | 地图、详情和路线共同保留 required/optional、all/any；不通过删边来兼容界面 |
| U08 | 更正自述后缩小当前有效覆盖 | A 显示转换丢失 `supersedes_event_id`，旧宽范围自述仍可能参与点亮 | 历史用于审计；当前点亮消费有效证据；旧自述不继续代表被收回的范围 |
| U09 | 基于证据与预算的下一步动作 | 缺正式账号路线服务、动作接受/拒绝和保存流程；页面展示顺序不能代替算法调用 | 直接消费账本输出和完整诊断候选；边界、预算、来源及内部预览状态保持 |
| U10 | 带引用、冲突及更正链的 Wiki 提案 | 缺 Wiki 服务、权限存储、版本发布、撤回及用户入口 | 私有事件与公共知识分离；未授权事件不传入；个人证据不能未经同意/去标识审核进入领域 Wiki |
| U11 | 资源匹配与排序 | 缺实际资源检索/采集、正文和链接核验、排序服务及结果展示接线 | 正式资源对象与匹配元数据分开；未知/未核验状态保留；页面搜索链接不等于完成检索审核 |
| U12 | 对照、消融与可追溯离线实验 | 缺真实采集、研究分组、冻结评测、专家标签与去标识化研究导出 | 当前合成评测与未来真实研究分开；记录未执行项，不把模拟结果写成用户效果 |
| U13 | 可选 soft BKT 基线 | 缺真实校准数据及产品决策验收，未接账号状态 | 默认关闭、未校准标记保留；不能凭概率覆盖证据账本 |

U07/U08 是 A 展示语义缺陷；其余主要是尚未接入的业务或研究流程。真实答疑/讲解和任意领域自动出题也尚未完整交付，不能因为存在诊断候选或 Wiki 编译器就列为 B 已实现服务。

正式契约当前尚无完整的 LearnerStatePatch、WikiPatch、RouteProposal 业务定义。B 的内部状态/提案结果不能补入未知正式字段冒充接口已完成。接入时应先由双方确定并同步 [共享契约](../../packages/contracts/README.md)，再实现业务调用与保存。

## 5. 本轮已修复的 B 问题

以下为此前独立复现的问题及本轮修复，独立于 A 未接入项。修复保留原始证据、既有接口与增强代码，并加入对应正反向回归。

| 原优先级 | 原问题 | 本轮修复行为 | 对应代码 |
|---|---|---|---|
| P2 | 模型截掉“不”，将“不会 JavaScript”变成“会”；把“不包括医疗诊断”加入范围 | 引文定位回完整原句，按分句及所有相关出现位置判断否定/范围角色；重复或冲突继续澄清。“无排除项”的否定声明也检查上下文；保留明确结构化字段优先 | [goal_understanding/api.py](../../algorithms/src/skillsmap_algorithms/goal_understanding/api.py) |
| P2 | 评分只覆盖一项，服务端错误填大的授权事件 scope 却让未测范围也 verified | 有效测评范围取授权覆盖与实际 assessment.coverage 的交集，只有服务端显式 alias/contains 可参与比较；缺/空/错误类型覆盖不产生验证。账本、节点及可选 BKT 共用受限范围，原事件/评分/历史原样保留 | [learner_modeling/api.py](../../algorithms/src/skillsmap_algorithms/learner_modeling/api.py) |
| P2 | 5 项 memory v2 失败测试依赖被忽略的本机历史 report.json | 改为临时目录与真实 JSON 读写，自包含运行；保留失败传播断言，并覆盖路径越界、缺文件与坏 JSON | [test_benchmark_failures.py](../../algorithms/tests/test_benchmark_failures.py) |
| P3 | 独立 audit 漏记忆回放格式，已识别的 13 案例被标为未知/not_run | 新增共享 owner 形状校验，audit 与 core 复用；坏图/记忆格式、坏 JSON 进入 failures 并退出非零；保留结构化截点和仅生成回放格式。校验不重算 owner 指标 | [core.py](../../algorithms/evaluation/core.py)、[audit_fixtures.py](../../algorithms/evaluation/audit_fixtures.py) |

上轮“完整否定引用反转”和“当前记忆方法失败不传播”已有修复，不能与上述残留条件混淆。回退输入窄兼容也已验证，不再列为未修错误。

## 6. 已执行的验证及其限制

最近一次总控验证日期：2026-10-05；以下结果对应当时本地代码。命令均在仓库根目录执行，并从 Git 暂存区导出独立文件副本复核，副本不包含本机历史报告和未跟踪文件。

| 验证 | 可复现命令 | 最近结果 |
|---|---|---|
| 算法全量回归 | `python -m unittest discover -s algorithms/tests -t algorithms` | 242 项通过，包含本轮新增 32 项回归；历史报告依赖已移除 |
| A 原有适配器 | `python -m unittest discover -s apps/api/tests -p test_member_b_adapter.py -v` | 14 项通过，包含历史回退 |
| 正式契约 | `python -m unittest discover -s tests/contracts -p 'test_*.py'` | 8 项通过 |
| Schema/TypeScript 同步 | `python scripts/dev/generate_contract_types.py --check` | 通过 |
| 待提交文件独立验证 | 从 Git 暂存区导出全部受版本管理文件，在副本执行上述回归及下述审计、基础流程、统一实验 | 算法 242 项、A 适配器 14 项、契约 8 项、基础流程 14 项均通过；类型同步、审计和统一实验退出 0，确认不依赖未提交文件或本机历史报告 |
| 仓库结构与文档路径 | `python scripts/dev/verify_structure.py`（在上述副本执行） | 116 个目录、132 个文档检查通过 |
| 独立夹具审计 | `python algorithms/evaluation/audit_fixtures.py` | 退出 0，失败为 0；记忆与图回放形状正确识别，不重算算法评分 |
| 基础模块流程 | `python algorithms/evaluation/run_basic_smoke.py` | 14 项检查通过；模拟业务输入，0 模型/网络调用，无持久化 |
| 统一离线实验 | `python algorithms/evaluation/run_core_benchmark.py` | 总控调用同一 `run_core_benchmark()` 实现并按失败情况退出；当前方法/夹具失败均 0，两个 owner 子入口实际各执行一次并退出 0 |
| 记忆对照 | `python algorithms/evaluation/run_memory_benchmark.py` | 由统一入口实跑 13 案例 × 3 策略；当前范围账本 0 失败；两种弱基线共 45 条约束缺陷，独立报告 |

统一报告状态是 `measured_with_baseline_failures_and_not_run`：另外列出 10 项规划/Wiki 弱基线缺陷，8 项条件研究/消融未执行。弱基线缺陷不会让当前方法误失败；当前方法失败、非零子进程、超时或无效报告会传到统一失败状态。子实验指标由各模块负责，统一入口保留原始结果，不重复评分。

上述输入为手写模拟样例，尚待专家审核。单个合成资源场景当前 NDCG 为 0.8152，简单匹配基线为 0.8636；不能据此声称资源排序普遍提升。规划/图/Wiki 的小样例结果同样不构成真实学习收益证明。

本轮没有执行真实模型调用、账号 HTTP/PostgreSQL 联调、浏览器端到端、真实资源访问、用户学习效果或生产部署验收。代码可调用、结构合法、离线测试通过和用户服务上线需要分别记录。

## 7. 后续交接顺序

1. B 后续变更继续保持原句证据、实际评分覆盖、自包含失败测试和统一形状校验，复核现有调用、负向条件与干净检出；更新本文件的交付/验证状态。
2. 后续获得 A 修改安排后，保留并接入边条件及更正语义，再联调检查/评分/可信事件保存与账号账本状态。
3. 接入基于账本的规划、资源与 Wiki 业务，补正式契约、权限、版本/撤回及持久化验收；保留内部增强与历史证据。
4. 配置模型、合法资料和独立复核依赖，用真实调用记录与经审核数据验证方法，再评估条件研究；不因文档提到某模型而标记已经训练。

本文件随本轮 B 修复提交；后续同步第 5/6 节的实际实现与验证结果。历史 `review.md` 和原始运行产物继续作为本地留档，不强制加入版本管理。

## 8. 代码与方法说明

- [图生成与修订算法交接](图生成与修订算法交接.md)
- [能力记忆与检查算法交接](能力记忆与检查算法交接.md)
- [规划与 Wiki 算法交接](规划与Wiki算法交接.md)
- [数据与评测协议](数据与评测协议.md)
- [核心实验与消融方案](核心实验与消融方案.md)
- [能力记忆对照报告](能力记忆对照报告.md)
- [正式业务对象内部组合测试](../../algorithms/tests/test_member_a_module_wiring.py)
- [真实 A 图调用兼容测试](../../algorithms/tests/test_member_a_graph_compatibility.py)
- [正式检查与能力业务对象兼容测试](../../algorithms/tests/test_member_a_learner_compatibility.py)
- [记忆子入口失败传播测试](../../algorithms/tests/test_memory_failure_propagation.py)
- [统一/独立夹具审计回归](../../algorithms/tests/test_fixture_audit.py)

## 9. A 接入更新（2026-10-05，Web v0.10.1）

第 4 节保留对 b30ffb0 的审查快照。本轮已拉取 B 的 b7b58ba，A 当前进展如下，不覆盖第 6 节此前离线验证的历史记录。

- **U07 已修复展示缺陷**：保留 requirement/prerequisite_group；可选先修不阻塞展示排序，any 等一个前驱、all 等全部，地图/详情/路线显示条件。仍未实现 U09 的正式规划服务。
- **U08 已修复展示缺陷**：保留 supersedes_event_id；旧自述不点亮当前节点、不进入当前能力卡，历史保留并标明更正。更正只在同目标自述之间生效，检查证据不被自述撤回。更正链不复活旧范围；并限制检查覆盖大范围的显示，保留 inconclusive。未冒充 U06 的 B 正式账号账本接入。
- **U01 部分接入**：新增 member_b_model 工厂、按任务预算、模型 JSON/schema 生成/结构纠错、可选服务端材料文件和慢调用续租。Gemma3 4B 真实合成 HTTP→队列→PostgreSQL 候选链路 1 项通过；没有自动网络资料采集或独立复核 resolver，真实候选保持 pending。Qwen2.5 7B 有有效候选也有失败，不能宣称稳定。
- **U02 仅内部依赖推进**：适配器 clarify 可注入模型；会话状态、HTTP、多轮界面与用户确认闭环仍未接通。
- U03–U06、U09–U13 其余业务/研究事项继续按第 4/7 节推进。没有接入未经校准的 BKT、通用题库或真实学习效果结论。

B provider 增加兼容的可选 `response_schemas`（默认仍 JSON object，按 task 选择），243 项算法回归通过。A 22 项适配回归、原有 19 项真实 PostgreSQL 回归、前端 5 组模块语义/9 组 HTTP 夹具/7 组学习页面通过；区分一次真实模型链路、合成 UI 与未来上线验收。详情见 [模型说明](../部署运维/模型接入与本地测试.md)、[本轮验收](../测试验收/模型接入与展示语义验收.md)及 [ADR 0011](../架构设计/decisions/0011-model-provider-and-evidence-display.md)。

## 10. A目标澄清接入更新（2026-10-06，Web v0.11）

U02的新目标交流已接独立HTTP会话、用户草稿、刷新恢复、版本/幂等和显式确认，入口为 `/goal-conversations`。调用原B `clarify_goal`，未改变B算法方法。已有用户字段与模型建议分开保存，建议未确认不写正式目标/能力；确认时再次规则校验，随后沿用图候选流程。

mock/offline/未配置生成算法时使用确定性缺项追问，界面明确规则澄清；只有服务器显式member_b_model调用目标模型，预算1次/8秒/0重试。本轮模型失败与预算用合成provider验证，没有新的真实目标模型调用或自然语言质量结论。旧 `/goals/{goal_id}/clarifications` 单次修订预留继续planned，不表示所有目标修改均完成多轮流程。

A32项、契约8项及原算法243项回归通过；新前端6组真实HTTP/SQLite闭环通过。新PostgreSQL用例因无测试URL跳过1类，不计作通过；原第9节的PostgreSQL结果只代表当时版本。U01资料/独立复核及U04/U06评分/账本仍是后续工作。见 [目标澄清验收](../测试验收/目标澄清与确认验收.md)与 [流程](../前端设计/目标澄清与确认流程.md)。
