当前版本v0.2.43，2026-11-17：LearningHistory新增可选agent_practices及AgentPracticeHistoryEntry，导出全部已保存的AI题目、项目、原答与反馈，附来源会话/消息、原版本/范围和当前有效性。包含归档线程、旧节点与旧任务正文恢复；未知来源版本保持null，私有绑定和推理不出响应。records_included=false要求所有记录数组为空，旧响应仍可解析；新版前端在旧服务缺少AI数组时明确提示并禁用不完整下载。无迁移、不调用模型，不改变证据信任。

历史版本v0.2.42，2026-11-16：PatchRequest新增可选working_patch_id，校验手动补充所基于的工作稿；AgentPracticeRecord新增可选instructions，保存原始完整任务、数据和检查标准，并随反馈保留。旧请求、旧记录保持兼容，无数据库迁移。练习公开进度不返回出题推理，普通对话保留原有展示。

历史版本v0.2.39，2026-10-15：LearningFootprintMap/Node/Record/Counts及只读learning-footprints接口；完整历史摘要、当前/部分/过期/历史状态和20条快照绑定分页。event与practice运行时互斥由allOf约束，TS形状不替代运行时规则。Web0.15.0，0009无迁移；下方为历史。

历史版本v0.2.41，Web0.17.0，2026-10-15：StudyConstraints/StudyRoute、LearningSprint/Studio、BlindSpotMap、KnowledgeBridgeMap及其接口；AgentSprintUpdate用当前原句保存约束，AgentBridgeContext用标识/快照而非整账号数据参与讨论。OpenAPI和生成类型同步，新增0010冲刺表，原证据/未知/帮助/撤销门槛不变；下方是历史。

当前版本v0.2.38，2026-10-15：新增GoalMergeRequest和账号同领域地图结构合并接口；ApiError.reason新增unavailable，来源/能力证据原契约不放宽。Web0.14.1，0009无迁移。下方为历史。

当前版本v0.2.37，2026-10-15：AgentNodeResource可选validity与document（实际摘录/正文指纹/截断），私有绑定不出响应；AgentPracticeTurn/Record可选exercise/project活动，服务器复制项目身份、原任务/作品，不执行代码、不授予掌握。旧字段缺失仍兼容，类型/OpenAPI/样例同步，0009无迁移。详见AIC学习闭环验收。下方为历史。

历史v0.2.36，2026-10-14：AgentPracticeRecord可选PracticeValidity（current/needs_recheck、方法和原因）。它是服务端内容适用投影，不是掌握或签名证明；模型提案不接受validity/私有指纹。旧无此字段记录兼容，生成类型/OpenAPI/样例同步，0009无迁移。

历史v0.2.35，2026-10-13：AgentPracticeItem可选coverage，新增AgentPracticeItemFeedbackProposal/Feedback；proposal/record可选item_feedback，服务器复制原题范围/unverified。PracticeReviewItem可选item_id，PracticeReviewPlan兼容v1/v2。逐题完整性/总体一致性由后端核对；旧题/记录兼容，无迁移。

历史版本v0.2.34，2026-10-13：新增AgentPracticeItem/Option/Response，题目与记录可选items，反馈请求/记录可选responses；四题型、1–2分项、2–6选择项。出题不带答案，反馈绑定原题，AgentMessage可选display_content仅作展示，content保持原作答。旧Markdown题兼容，类型/OpenAPI/样例同步，无数据库迁移。

历史版本v0.2.33，2026-10-13：LearningWorkspace可选review_plan及PracticeReviewPlan/PracticeReviewItem；当前范围复习建议始终unverified，不携带原答案，不授予掌握。旧响应兼容，数据库0009不变。下方为历史记录。

历史版本v0.2.32，2026-10-13。AgentMessageRequest可选practice_turn（AgentPracticeTurn），明确question/feedback、question_id与help_used；反馈题号必须非空，出题不带题号和帮助标记。旧普通请求兼容，后端按题号/拥有者/节点/版本核对且禁止额外写操作。类型/OpenAPI/正负样例同步，数据库0009不变。

历史版本v0.2.31，2026-10-12。新增GoalMemoryImpact，只读相关记忆数量/版本；GoalDeleteRequest可选memory_handling（keep_shared/delete）及memory_versions，须成对出现。旧请求保留个人记忆，恢复不使用新字段。保留B在线个性化/完整决策依据指纹及A主动诊断协议。类型/OpenAPI/合成示例同步，0009不变。下方是历史版本。

历史版本v0.2.30：合并A的主动诊断/局部重规划协议和B的在线个性化/决策依据指纹协议；新增字段可选，数据库0009不变。

历史版本v0.2.28，2026-10-12。增加AgentLearnerStateProposal/AgentLearnerState及位置/维度协议，AgentMessageRequest可传track_learner，主客户端请求逐轮更新，旧客户端兼容。LearningWorkspace返回领域能力概况，依据仅unknown/self_reported/practice_observed，evidence_status固定unverified；节点、原句、实际反馈、删除/更正和版本由服务器检查。类型/OpenAPI/请求与正负合成示例同步，数据库0009不变。

2026-10-12共享契约0.2.29：LearningWorkspace与LearningAdvice增加可选decision_basis_id；LearningWorkspace增加agent_plan_stale_reasons。后端按目标/图/工作草稿、有效证据/信任、跨目标映射、来源、显式偏好槽位和算法版本生成内容指纹，读取始终本地计算；旧AI计划历史保留并按指纹标记过期。无数据库迁移，学习计划绑定元数据保存在现有AgentConversation JSON的私有action.data侧带中。OpenAPI版本、生成类型、工作台示例和契约测试同步。以下版本记录保留为历史。

2026-10-11共享契约0.2.25：新增EvidenceNextStep只读建议及EvidenceNextStepStartRequest显式执行请求。执行绑定目标/图版本、节点和当前模板指纹；范围从服务器节点读取，复用FormalCheckRecord及既有作答/审核流程。新增字段、OpenAPI、生成类型及合法/伪造信任字段样例同步，无数据库迁移。主学习工作台和Agent读取B账本、规划、资源排序，读取不调用模型。以下版本记录保留为历史。
历史版本v0.2.29，2026-10-12。新增DiagnosticQuestionProposals、DiagnosticResolutionProposal和LocalReplanProposal；Agent动作可选择实际诊断问题/记录回答或暂缓、说明局部路线调整依据。工具结果ID、真实原句/反馈、影响快照和并发保护由服务端验证；概率未校准，不是能力认证。数据库0009不变，旧字段兼容。下方是历史版本。

历史版本v0.2.28，2026-10-12。增加AgentLearnerStateProposal/AgentLearnerState及位置/维度协议，AgentMessageRequest可传track_learner，主客户端请求逐轮更新，旧客户端兼容。LearningWorkspace返回领域能力概况，依据仅unknown/self_reported/practice_observed，evidence_status固定unverified；节点、原句、实际反馈、删除/更正和版本由服务器检查。类型/OpenAPI/请求与正负合成示例同步，数据库0009不变。

历史版本v0.2.26，2026-10-12。合并A0.2.24/B0.2.25；新增GraphCommand命令族、GraphCommandRequest/Result/ModelOutput和GoalDeleteRequest，Goal状态支持deleted、Agent动作支持edit_graph。单图最多1,000节点/1,000关系，每批100命令，累计补丁4,000操作；类型/OpenAPI/合成示例同步。共享长链循环校验改迭代，22契约测试通过。模型只输出命令，完整结构由后端编译。正式证据与独立发布保护保持；旧格式/记录不重写。以下旧版本均为历史。

当前共享版本0.2.27：增加PrivateWikiCommands/PrivateWikiPage及Agent复查后的apply_wiki_changes，私有工作知识始终unverified。可信迁移证明是内部服务器侧载，浏览器不能提交；旧协议字段保留兼容。

当前版本v0.2.24，2026-10-11。AIChatResponse与AgentLearningPlan.sources统一最多10条，citation_id为S1–S10；ExecutionStep.attempt最多8，父Agent最大模型计数13（最多6规划+2收尾+2摘要+1图片+2原生搜索）、search_calls最多2。实际调用按发出计数，不强制耗满。输出字段延续0.2.23完整2000000字符，服务总正文/推理2MB保护更严格；迁移0007不变。Schema/OpenAPI/TS/导出元数据同步，新增全合成ai-chat-research-response.json，旧样例兼容。未知来源、拥有者/版本/原句审查保留，自我复查不代替独立审核。以下旧版本均为历史。

历史版本v0.2.22，2026-10-11。新增后台消息202、历史/目录/记忆分页与压缩元信息、节点资料、进度SSE、分布局视图；原数组/同步请求和旧单布局兼容，迁移0007不变。下方0.2.21为历史。新增ExecutionTrace第三方实际返回推理与UserMemory记忆/检索/删除、会话目录管理；0007持久化个人记忆，旧记录保留。历史：v0.2.20。新增原句能力线索proposal/record及LearningWorkspace.agent_abilities，默认unverified，禁止mastered/verified；ExecutionTrace计数上限10兼容子图+复查安排预算。无新迁移。历史：v0.2.19。AgentActionProposal增加ready_to_start、pause_creation、record_learning及rollback_request_quote，支持Agent决定开始/暂停、学习陈述与自然回退；Schema/OpenAPI/生成TS/示例同步，无新迁移。v0.2.16新增native搜索深度、可选search_provider和search执行阶段；原生搜索同时占模型/搜索预算，Agent图文最大8请求，旧basic回复兼容。此前v0.2.14新增有界Agent会话/运行/单行动、只读LearningWorkspace、人工审核包/决定提交，以及DeepSeek型号兼容；CandidateReviewSummary区分绑定与发布授权，账号导出1.0/1.1仍保留。此前0.2.13随142579f推送，本轮新增未提交/推送。

版本v0.2.14（2026-10-09，本地未提交）：新增受控Agent行动/持久会话、学习建议与人工复核请求；绑定有效和发布授权分别返回。旧字段兼容，TypeScript由Schema生成。

2026-10-09当前契约0.2.15：新增FormalCheckRecord、LearningHistory、CapabilityTransfer及人工出题/观察协议；human_reviewed评分与draft题目状态；共享示例和生成类型同步。

版本 v0.2.13，2026-10-08。工作区快进合入 B 1901b79，并保留 A 尚未提交的 JobCancelRequest、错误诊断、CandidateReviewSummary 和 GraphPatch.review_summary。新增候选绑定图审核报告及 `{candidate, review}` 成对结果；规则练习、旧模型回复兼容和多轮字段协议均保留。TypeScript 从合并后的 Schema 生成，本段不表示这些工作区扩展已发布到远端。

模型输出AgentPlan不等于工具已经执行；服务端绑定账号/版本并返回实际草稿、job、patch。LearningWorkspace的账本/计划和行动data为B拥有的有界投影，TS中为Record<string, unknown>；调用方不能把不透明字段当作发布或掌握授权。API仍要验证身份、版本、当前材料及签名，前端展示不替代校验。人工包返回可审阅材料和主张，不暴露私有签名key/报告；默认未配置真实审核账号。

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

v0.2.14：新增Agent/学习上下文/人工审核合成示例，生成器对不透明object输出Record<string, unknown>；权限和跨字段检查仍以服务端为准。

v0.12.1调用方补Agent动作record-learning/dismiss；分别复用SelfReportRequest/EmptyRequest与AgentConversation，无新Schema/迁移，契约仍0.2.14。修正Agent/学习上下文/人工审核路径相对servers的唯一/api/v1前缀，避免URL重复；路径回归已加入。

0.2.15：Job/AgentRun/AgentMessage可选ExecutionTrace（安全阶段和检查码，不含原始推理），AgentActionProposal可选同目标target_node_id。旧记录兼容，无数据库迁移。示例execution-trace.json与生成types同步。

0.2.17增加可选autonomous于Agent会话创建/消息/返回，缺省false兼容历史；current_level_quote保存当前用户连续原句依据；Job公开automatic与automatic_publication（pending/published/stale）。不增加浏览器发布授权字段，不变更数据库迁移。

v0.2.18：AgentActionProposal新增可选ready_to_start、pause_creation、record_learning、rollback_request_quote。live自主流程由Agent负责语义，服务端校验完整结构/用户原句/权限/版本；字段缺省不自动授予新动作。旧手动/离线兼容、0006不变，模型ready不是地图发布/掌握授权。

v0.2.19新增AgentLearningPlanProposal/AgentLearningPlan、AgentPracticeProposal/AgentPracticeRecord；LearningWorkspace可恢复Agent计划、练习、工作patch及stale状态（正式版本0允许）。AgentActionProposal可选learning_plan/practice/target_working_patch_id/supersedes_event_id/correction_request_quote，kind增加practice。工作历史ID不冒用正式版本；AI反馈independence只允许unknown/assisted，不能自授可信掌握。旧样例兼容，0006不变。

历史v0.2.21：AgentMemoryProposal/AgentMemory/MemoryDeleteRequest及ConversationSummary/ConversationManageRequest；当时可选ExecutionStep.reasoning_text（65536字符）/reasoning_truncated，AIChatResponse.execution；SkillGraph工作图版本0必须带working_patch_id，正式版本仍为正数。迁移0007是业务存储变化；当前字段上限见下方0.2.23。

历史协议0.2.23：AIChatResponse.answer、AgentPlan.answer、AgentMessage.content和ExecutionStep.reasoning_text放宽至2000000字符，服务层以2MB总正文/思考预算保护。正常思考完整保存，reasoning_truncated保留为兼容字段，新输出false。元数据、OpenAPI、TS与导出示例同步；迁移0007不变。

2026-10-12工作区：Web0.13.0/共享契约0.2.26/迁移0008。增量地图、领域归档与历史恢复见`docs/测试验收/增量地图与B合并验收.md`；B采纳边界单独记录。当前未提交/推送。
