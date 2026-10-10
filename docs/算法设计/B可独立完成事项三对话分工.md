# B可独立完成事项三对话分工

日期：2026-10-10。依据原B专项审查B-AG-02/03/04/06/07，完成尚未收尾、能由B开发和验证的工作；人工领域标签、独立审题和学习收益数据按用户要求暂缓。

**这是待执行任务，不是完成报告。** 本次先提交本文件及A接入、人工暂缓说明；本文所述实现基准是共享本地工作区main `142579f`加未提交修改（契约0.2.15、迁移0007）。本次文档提交不携带已有未提交代码；GitHub上的代码与该工作区不能视为相同版本。三个对话应在当前共享本地工作区工作，不重新拉取覆盖；统筹验收后按本轮授权统一提交相关代码和更新文档。

## 所有对话共同要求

1. 项目根目录为D:/Code/AIC/skillsmap。先读AGENTS.md、docs/设计阶段/SkillsMap产品设计理念.md、docs/算法设计/B算法交付专项审查与整改清单.md和docs/测试验收/B整改与Agent闭环验收.md；原审查正文是10月8日历史截点，不能重复建设已补齐的主编排、正式检查、人工审核或账本接入。
2. 当前工作区有大量其他未提交成果，全部保留。禁止pull/reset/clean/stash，不创建分支，不提交或推送；本轮由统筹负责Git操作。不得读取/输出密钥值、修改.env、日常数据库、审核权限或重启日常服务。
3. 不修改web/web_B/web_C设计。共享schema、OpenAPI、生成类型、迁移、release检查入口、两个跨成员交接文档由统筹统一维护；需要变化时提交具体字段、兼容性和调用方建议。
4. 不组织真人、不伪造标签或观察记录。合成预期、模型判断、真实人员标签分别标识；模型忙碌、超时、非法输出或骨架回退均保留，不计作真实模型成功。不要求当前方法一定胜过基线。
5. 新源码目录需README；运行产物放artifacts/reports，测试输入放data/fixtures；报告含输入/配置/代码哈希、方法版本、预算、逐例结果与失败。
6. 默认离线。对话一完成每轮真实模型测试后，通知用户本次调用已结束；对话二的可选真实复核由统筹安排，不能与对话一抢同一模型锁。对话三不调用云模型或Tavily。所有搜索默认0，禁止自动重试或换模型。

已有最终回归：API173、算法377、契约13及固定浏览器检查通过；真实模型审核协议已可用，资料不足仍pending。新增8例目前只对最后一轮真实调用，前轮是规则构造快照；本轮需要补完整逐轮交互，不能继续将该限制写成已经完成。

## 对话一：完整逐轮理解联测与B字段问题收尾

对应B-AG-02，并完成A接入前的B字段交付。

### 先读

- D:/Code/AIC/skillsmap/algorithms/evaluation/run_goal_quality_acceptance.py
- D:/Code/AIC/skillsmap/data/fixtures/member-b-goal-quality-cases-v1.json
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/goal_understanding/field_proposals.py
- D:/Code/AIC/skillsmap/content/prompts/goal-field-proposals.md
- D:/Code/AIC/skillsmap/apps/api/src/skillsmap/services/goal_conversations.py（业务生产代码只读）
- D:/Code/AIC/skillsmap/algorithms/tests/test_goal_natural_language_quality.py
- D:/Code/AIC/skillsmap/algorithms/tests/test_goal_quality_acceptance.py
- D:/Code/AIC/skillsmap/apps/api/tests/test_goal_field_workflow.py

### 做什么、怎么做

1. 扩展现有验收入口，保留最后一轮模式，新增显式完整逐轮模式。每一轮均真实调用GLM-4.5-Air并保存当轮输入、输出、field_state、草稿、采纳动作、版本和调用记录。采用固定的合成用户采纳脚本，不能暗中自动采纳模型建议；明确测试用户与真人不同。使用全部8个冻结案例，调用上限事先由messages总轮数计算并落盘，0搜索、0自动重试。
2. 先离线验证脚本。区分原始消息传递、模型调用成功、机械字段一致性、待人工语义判断。失败或回退不算模型成功；退出码根据必需机械不变量和真实调用失败返回非零。
3. 通过正常GoalConversationService路径或隔离临时API/SQLite验证：否定、更正、清空不复活、领域切换使旧字段失效、未采纳更正不能确认旧草稿、部分采纳、恢复会话、并发旧版本拒绝。不写日常账号库，不要把已有业务模块重写一遍。
4. 如果结果暴露B字段解析、状态规则或提示词问题，用独立开发变体复现再修复。冻结案例的预期和原句不改，不用模糊语义评分伪造全通过。对需要人工理解的判定标deferred，不因此跳过引用、状态、权限和实际调用检查。
5. 交付给A的B侧内容：输入形状、字段操作含义、field_state_updates的失效/清空语义、错误与回退边界、隔离业务形状示例和可复现测试。A已有适配，不新增另一套协议。共享契约确需修改时只提出建议，由统筹统一处理。

### 文件归属

你独占上述逐轮验收入口、goal_understanding字段实现、字段提示词、目标质量测试及你新增的目标API测试。可以修改test_goal_field_workflow.py，不修改goal_conversations.py生产业务逻辑；若缺陷在A侧，给出复现和建议。

不修改图实验、独立reviewer、账本、核心实验汇总或两个正式交接文档。

### 完成标准

8个冻结案例的每轮实际记录完整、调用数不超上限、无搜索；软件不变量通过，失败保留；完整逐轮效果与待人工语义判定分别报告。若模型平台临时失败，交付真实失败与运行入口，不标完成真实验收；统筹统一决定后续有限复测。

## 对话二：图谱单因素消融与独立复核的B侧验收

对应B-AG-03/04/07，补图身份/范围、目标边界和无关修改惩罚三个未运行的消融轴。

### 先读

- D:/Code/AIC/skillsmap/algorithms/evaluation/run_graph_benchmark.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/graph_evolution/api.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/graph_evolution/review.py
- D:/Code/AIC/skillsmap/algorithms/tests/test_graph_benchmark.py
- D:/Code/AIC/skillsmap/algorithms/tests/test_graph_review.py
- D:/Code/AIC/skillsmap/apps/api/src/skillsmap/integrations/independent_graph_reviewer.py
- D:/Code/AIC/skillsmap/content/prompts/independent-graph-review.md
- D:/Code/AIC/skillsmap/algorithms/evaluation/run_independent_review_acceptance.py
- D:/Code/AIC/skillsmap/apps/api/tests/test_independent_graph_reviewer.py
- D:/Code/AIC/skillsmap/apps/api/src/skillsmap/services/candidate_reviews.py与jobs.py（业务生产代码只读）

### 做什么、怎么做

1. 对同一冻结候选池补三个真正的一因子对照：身份/范围检查开关的隔离实验、目标边界检查的隔离实验、无关修改惩罚对选择结果的影响。每臂材料、候选、版本、随机种子及预算相同，一次只改一个因素。不能拿整个普通修改基线代替单因素消融。
2. 禁止给真实业务增加可绕过权限、签名、身份或边界的API开关。消融仅在独立实验适配器/测试注入运行；生产路径维持保护。若当前代码没有相应可消融的机制，先说明并给出机制层可审查实现，不能把未运行轴改名为已完成。
3. 将“输入坏候选风险”与“算法实际采纳/拒绝”分开：既有误合并3/3和边界违规1/1描述坏候选，本方法实际危险采纳0/5。新报告要明确分母、拒绝、待审、选中及出版门槛，失败传播到退出码。
4. 为最终v4独立reviewer补正常工厂→候选审核→标准decisions/citations→签名绑定的隔离验收。模型reason_code/evidence_ids只是内部传输，不能变成另一套公开schema。未知/重复/越权ID、仅用目标证明知识、空引用的supported、合法insufficient、正文变化、版本过期、错误签名、同模型自评均要覆盖。
5. A接入前先把B侧输入输出、真实正文前提、调用预算、取消、签名绑定和失败保留做完整。可以用隔离API/临时数据库证明业务形状；明确假传输测试与真实模型不同。默认不再云调用；确需真实复测，先把可执行入口和预计最多4次审核请求交统筹安排，仍0搜索。
6. 不通过放宽引用或签名规则、自动填supported、伪造专家标签来完成验收。材料不足是合法pending，不强求每个候选都passed。相应语义准确率保持待人工标签。

### 文件归属

你独占run_graph_benchmark.py、graph_evolution实现/测试、独立reviewer及其提示词/验收入口/测试。只读A生产配置/业务代码，需要改动交统筹。新增独立图消融配置与报告可独立命名，不改核心汇总、字段、账本或正式A交接文档。

### 完成标准

三个轴均有同输入一因子记录、预算/哈希/分母、真实运行结果和失败；reviewer标准协议与隔离绑定回归通过，不能只保留可注入接口。公开契约不分叉，生产保护不被消融关闭；交付可以交给A直接复现的B侧测试和接口说明。

## 对话三：能力范围消融、匹配强基线与实验汇总

对应B-AG-06/07，完成仍未运行的capability_scope单因素消融和B侧业务形状验证。

### 先读

- D:/Code/AIC/skillsmap/algorithms/evaluation/run_memory_benchmark.py
- D:/Code/AIC/skillsmap/algorithms/evaluation/run_core_benchmark.py
- D:/Code/AIC/skillsmap/algorithms/evaluation/fairness_audit.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/learner_modeling/api.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/learner_modeling/transfers.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/planning/api.py
- D:/Code/AIC/skillsmap/algorithms/src/skillsmap_algorithms/resource_ranking/api.py
- D:/Code/AIC/skillsmap/algorithms/tests/test_memory_benchmark.py
- D:/Code/AIC/skillsmap/algorithms/tests/test_evaluation_fairness_audit.py
- D:/Code/AIC/skillsmap/docs/算法设计/核心实验与消融方案.md
- D:/Code/AIC/skillsmap/docs/算法设计/数据与评测协议.md

### 做什么、怎么做

1. 在相同事件、可信身份、历史截点、图版本和输入上，只改变能力范围匹配这一因素，比较与完整方法的差异。分别构造局部/完整coverage、不同深度或情境、同名不同能力及跨目标显式映射；父子不能自动继承。各子试验一次只改一个维度，不能把共用勾选整个弱基线当作范围消融。
2. 消融隔离在实验环境，不对真实账本增加跳过范围/身份/历史保护的公开开关；不改学习记录本体。涉及未映射、help、unknown、assisted、更正、撤销、版本变化与历史截点，验证账本→规划→资源同版本输出，保持旧事件原样。
3. 补匹配强基线场景：规划先共享硬过滤、同候选与预算，再比较排序；资源在同可用候选池中比较显式映射/范围匹配与当前排序。固定开发/验收划分，不改冻结相关性标签来获得优势。新增合成场景明确pending_expert_review，不报告真实领域准确率。
4. 当前规划两法在6个合成场景打平，资源单例NDCG当前0.815、简单基线0.864。分析与修复实际实现缺陷可以进行，但没有优势也必须如实交付，不能把“必须打败基线”当完成条件。
5. 核心汇总接入另外两个对话的新报告，通过owner入口读取结果，不复制他们的算法。输入哈希、模型/材料/预算、逐轮费用、实际调用成功、失败/骨架和人工deferred清楚区分。不能继续把只看历史缓存的审计写成本轮完整逐轮实测。
6. 三个图轴和capability_scope只有真正跑完、结果可读取才从not_run移除。人工标签与学习收益仍deferred/not_measured，不组织真人、不改试点分析器来生成虚拟参与者。

### 文件归属

你独占run_memory_benchmark.py、run_core_benchmark.py、fairness_audit.py、learner_modeling/planning/resource_ranking实现与相关测试、独立记忆/核心实验配置及核心实验说明。只读对话一/二入口，不改他们的提示词或报告原值。共享契约和两个正式交接文档由统筹维护。

### 完成标准

capability_scope消融实际运行，同版本业务形状及匹配强基线结果可复现；核心汇总能读取新报告，失败非零，缺标签/真人数据仍明确未测量。真实模型0、搜索0；结论不超过合成数据与软件验证范围。

## 每个对话的最终交付格式

- 已修复或完成什么，对应哪个原审查编号；未完成具体是哪一项及原因。
- 修改文件、方法/协议版本、测试命令和实际结果。
- 实验输入/源码/配置哈希、逐例结果、指标分母及失败报告位置。
- 真实请求数、tokens、耗时、搜索次数；没调用就写0。
- A需要配合的具体输入、状态、接口或权限条件，及B已经完成的部分。将建议发回统筹，不同时编辑正式A交接文档。
- 人工项目继续列入正式人工暂缓文档，不把可开发事项推给真人，也不把未验收写成已解决。

## 统筹与后续提交

三个对话执行后，统筹检查文件冲突与接口、运行固定交付回归及必要的有限真实联测，更新A接入和人工暂缓说明，然后将本轮授权范围内的代码、必要契约和正式文档提交到main。模型密钥、日常数据、原始资料与运行产物不提交。

现在提交的是任务和状态说明；没有把上述待执行任务提前登记为完成。本轮代码未通过统一验收前，A不按文档将尚未验证的模型审核直接启用。
