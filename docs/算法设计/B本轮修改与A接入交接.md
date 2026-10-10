# B本轮修改与A接入交接

更新日期：2026-10-09。基准：main `142579f`加当前未提交修改；共享契约`0.2.15`、迁移`0007`。本文供A在B本轮修改后接入和验收，不能将尚未成功的真实调用当成上线许可。

> 2026-10-10文档提交说明：本次只提交分工与状态说明，已有本地实现代码不在此文档提交中。文中源码和报告指向共享本地工作区，不能仅凭GitHub出现本文就认定远端代码已同步；B后续可独立收尾工作见[B可独立完成事项三对话分工](B可独立完成事项三对话分工.md)，统一代码验收后再更新交接。

本轮按用户要求暂缓人工质量验收，具体原因另见[B无法通过代码替代的人工验收事项](B无法通过代码替代的人工验收事项.md)。本轮没有修改日常数据库、账号权限或私有模型配置，也没有修改web_B/web_C或提交GitHub。

## B本轮实际修改

| 修改 | 实现位置 | 与A的交接边界 |
| --- | --- | --- |
| 修复合法的“证据不足”被协议拒绝 | [review.py](../../algorithms/src/skillsmap_algorithms/graph_evolution/review.py) | 目标边界/目标节点选择insufficient时允许空引用；supported/contradicted仍必须提供合法证据。待审不是发布通过 |
| 整份返回包装处理与安全诊断 | [independent_graph_reviewer.py](../../apps/api/src/skillsmap/integrations/independent_graph_reviewer.py) | 只移除整份JSON的围栏或外层模型标记，不修补坏JSON或删除正文内的标记；诊断保存字符数、解析状态/位置，不公开密钥或整份资料 |
| 模型选择服务端正文片段ID | [审核提示词](../../content/prompts/independent-graph-review.md)及上述适配器 | 内部协议v4：reason_code/evidence_ids由适配器解析；ID只映射到当前材料的精确Unicode正文偏移或允许的目标/原图路径。未知、重复、不相关ID拒绝。知识及完整性主张不能只用用户目标当知识依据 |
| 实际验证固定模型的JSON约束请求 | 上述审核器与实际探测报告（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/review-json-mode-probe-20261009T132002897234Z/report.json`） | 审核器现用json_object；本机固定glm-4.6v已验证。仍做本地严格校验，平台拒绝时不自动降级普通输出或换模型 |
| 保持原公开审核契约 | [candidate_reviews.py](../../apps/api/src/skillsmap/services/candidate_reviews.py) | 适配器最终仍交付既有decisions/reason/citations给B严格校验。内部reason_code/evidence_ids不是新增浏览器字段；本轮不新增schema或迁移 |
| 新冻结案例真实联测入口 | [run_goal_quality_acceptance.py](../../algorithms/evaluation/run_goal_quality_acceptance.py) | 消费已有8个冻结案例，每例最后一轮最多1次真实GLM调用；旧轮次为原始文本，草稿是明确标记的合成采纳快照，不写用户库。机械验证与待人工语义判定分开 |

固定模型保持文本`glm-4.5-air`、视觉及独立复核`glm-4.6v`。不自动更换型号，不使用Tavily，不重建已有人工审核或评分流程。

## A已经接通，不能重复列为缺失

- [application.py](../../apps/api/src/skillsmap/api/application.py)中的`create_app()`已有`build_independent_review_dependencies(settings, ai_runtime)`，同一依赖交给BusinessService和worker。
- [jobs.py](../../apps/api/src/skillsmap/services/jobs.py)已有候选→prepare_review→私有报告保存，并传递取消、生成身份和输入版本快照。
- [candidate_reviews.py](../../apps/api/src/skillsmap/services/candidate_reviews.py)已有报告绑定、公共摘要和发布前检查，区分binding_valid与authorized_for_publication。
- [goal_conversations.py](../../apps/api/src/skillsmap/services/goal_conversations.py)已有草稿保存、逐项采纳、field_state_updates合并和显式确认。
- 29题目录、正式检查、账本/规划/资源及显式跨目标复用已存在；无需A重建服务或自动给练习授予掌握。

因此本轮A主要做现有业务路径的联合验收、必要适配和启用配置，不是从零接入算法。

## A需要接续的具体工作

### A-INT-01：联合环境启用条件

当前日常独立模型审核开关仍关闭，B未擅自开启。应先核对本文实际验收记录，再由负责部署的人设置：

- `SKILLSMAP_INDEPENDENT_REVIEW_ENABLED`：显式开关。
- `SKILLSMAP_AI_ENABLED`及服务端已有`SKILLSMAP_GLM_API_KEY`：模型就绪条件。
- `SKILLSMAP_INDEPENDENT_REVIEW_KEY`：至少32个UTF-8字节的独立服务端签名密钥，建议与人工审核密钥分开。

这里只列变量名，不提供真实值。密钥只在本机或部署环境保管，不写浏览器、共享样例或Git。不开启也应显示未配置/待审，不把HTTP200或密钥存在当审核通过。

启动时已有工厂自动建立依赖，通常不需重复手动注入reviewer；worker必须收到同一依赖。若B真实调用仍有阻塞，A先维持关闭状态并保留候选预览/否决。

本轮未重启日常API；接入环境须重新加载本轮代码后验证，不能以仍运行的旧进程作为最终新代码验收。真实模型测试使用新进程和临时内存审核密钥，没有赋予日常候选发布权限。

### A-INT-02：正文材料与调用预算

确认普通业务任务提供的是已保存、可读、与候选引用对应的正文快照。现有无搜索任务可通过运维材料配置供给；搜索模式的Tavily结果仍只能标summary_only，不能改标签冒充全文。

正文变更须使旧报告失效。审核正文片段ID只在当前请求有效，不存成可跨材料通用的引用；正式报告保存的是解析后的来源偏移和绑定，不是模型自报身份。

生成与审核分别计入预算、共用锁和取消机制；一次任务不得因为返回待审就偷偷再次生成、审核或搜索。检查模型审核未取消整轮总预算约束。

### A-INT-03：正常账号业务链路

用隔离测试账号/测试库验收：用户确认目标→真实job→候选→审核报告保存→摘要展示→用户接受/否决→发布前按当前候选、图/目标版本、材料、审核身份和密钥重新核验。

覆盖审核失败、insufficient、漏审、未知引用、版本过期、正文变化、签名变化、取消及迟到结果。失效时不能写图或清空学习记录。只验证算法函数或内存随机签名不能称真实业务发布验收。

### A-INT-04：多轮字段状态的消费

领域更换时旧字段失效通过field_state_updates传递，不一定表现为公开field_proposals中的一条可采纳操作。A已有合并逻辑，需验证主页面和恢复会话仍消费这一状态，不能只看提案数组或草稿是否非空就判断目标完整。

明确字段、更正、清空、needs_clarification和suggested保持区分；用户未采纳新目标/边界时，旧完整草稿不能自动确认。版本仍按现有契约控制，不为了本轮案例另建字段协议。

### A-INT-05：页面与公共说明

继续使用现有审核摘要字段：status、reviewer_kind、reviewer_configured、binding_valid、authorized_for_publication和检查计数。界面区分：模型能调用、协议可用、主张证据不足、审核失败、发布授权成立。

模型审核不是人工专家标签；结构通过和job succeeded不等于全部知识正确。若B需要新增公共错误分类，应先统一修改共享契约、示例和生成类型，再由A接显示；本轮没有要求新增前端字段或修改web_C设计。

## 实际验证与仍待完成

- 8个新增案例真实调用报告：goal-quality-acceptance（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/goal-quality-acceptance-20261009T131110204529Z/report.json`）。8次文本请求、0搜索，机械检查8/8；不是逐历史轮全部真实推理，也不是人工语义准确率。
- 独立复核修复后的两份候选报告：两候选运行（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/independent-graph-review-20261009T130843Z-f65f7f1f/report.json`）。Promise逐条协议有效，存在证据不足而保持pending；该轮CSV仍有引用协议错误。
- CSV单次定位：诊断报告（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/review-csv-post-fix-20261009T131348989411Z/report.json`）。问题为知识主张仅用目标字段作证据，已收紧内部可选ID及提示。
- 收紧后的CSV单次普通输出：失败保留（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/review-csv-post-fix-20261009T131659212619Z/report.json`）。仍出现JSONDecodeError；该问题属于B真实输出稳定性，不属于需要真人代替解决的事项。

### 最终修复后实测补充

上述普通输出失败均保留作历史诊断，当前请求方式已改为json_object：

- CSV：受约束JSON实测（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/review-json-mode-probe-20261009T132002897234Z/report.json`），协议有效；报告检查13项supported、1项insufficient、0项unavailable/omitted，整体pending。
- Promise：最终正常审核器实测（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/review-promise-post-fix-20261009T132531532932Z/report.json`），正常工厂与最终json_object请求，协议有效，存在insufficient而保持pending。
- 有效协议结果不等于所有领域主张已被支持；资料不能证明完整先修等主张时保留待审是正确行为，A不能手动改成passed来完成演示。
- 本轮统筹共10次视觉/审核请求（包括文本探测、格式/引用诊断及失败）、8次文本请求，0次搜索；没有自动服务重试、日常库写入或真实人工决定。多次诊断为显式开发测试，失败报告未覆盖。

A应接入最终代码并执行正常账号/worker持久化与发布门槛验收，不把内存随机签名的算法实测报告拿去授权真实发布。

最终整合回归：delivery报告（本地报告：`D:/Code/AIC/skillsmap/artifacts/reports/delivery-20261009T132559830688Z/report.json`）。API173项、算法377项、契约13项全部通过；生成类型、目录校验、web构建及固定候选/答疑/Markdown/交接/行动对话/证据工作台浏览器检查通过。浏览器用合成拦截HTTP，不作为新代码的真实模型业务发布验收；本轮未重跑PostgreSQL。新增两份说明后目录校验再次通过。

## A接入完成后的回传内容

请回传实际修改文件、启用条件、隔离环境、正常及失败路径、调用数/搜索数、报告路径，以及仍未验证的条件。共享契约变化须说明兼容方式；保留用户工作区和既有学习记录，不自动提交、推送或替用户配置真实审核人员。
