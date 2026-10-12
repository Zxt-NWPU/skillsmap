# B本轮修改与A接入交接

## 2026-10-12：在线个性化闭环与最新 A 合并

本节优先于下方历史记录。已同步 A 最新 `cc6b09b` 并合并本轮三个对话的修改，保留增量地图、私有工作 Wiki、服务器可信迁移证明及学习位置。旧记录中的“这两项尚未接线”已由 A 的本次实现更新；正式独立发布、公开 Wiki 和真实长期效果仍需验收。

当前共享契约0.2.29，迁移0009不变。B按当前证据重算规则建议，统一指纹绑定目标/地图/完整事件更正链/信任/映射/资料/练习反馈/明确偏好和算法版本；过期安排保留历史，迟到写入复验。普通练习和有题目绑定的AI反馈影响建议，反馈编号不混入正式事件，不授予掌握或跳过必要先修。同轮反馈与计划正确绑定，GET不调用模型。前端刷新及失败只读重试接通，A的节点资料进入排序，学习位置与节点选择独立。

最终25组离线检查全通过（API450/算法588/契约23），含两组低配环境复测。A最近三次CI失败已核对日志并修复浏览器节能展开/后台接受竞态；修复版未推送，尚不能称远端CI通过。本轮没有真实模型/项目搜索、训练、私有配置改动或日常库操作，web_B/web_C保持。详见[在线闭环与A合并验收](../测试验收/在线个性化闭环与A合并验收.md)。

无需训练的实验提案及公开来源目录保留，训练型算法继续按用户要求暂缓；不把合成测试称为学习收益。代码与本节记录仍在本地，未提交推送。

## 2026-10-11：收尾后的当前状态

本节优先于下方带日期的历史记录。已合入A的main `1bbd2c1`，保留学有所程 / Zhituvia品牌及地图反馈。技术标识仍为skillsmap，当前共享契约0.2.25、迁移0008；本轮未升级日常数据库。运行模型和普通搜索仅支持WorkBuddy代理的 `deepseek-v4.1-flash`，旧模型的历史签名与报告继续可读。

B完成账本、范围证据、先修路径预算、资料访问准入与难度排序、受控编排、Wiki编译及生命周期提案，并接通主Agent只读学习上下文和正式检查建议。此次补齐Wiki未知事件/个人事件授权校验、实验协议分母、目标备注格式兼容与截断防护、完整图映射/来源ID编译。不同身份替换不建立虚假关联，旧事件保持原历史、不自动迁移；任何等价/细分声明仍需现有B校验，模型自查不能升级独立证据。

真实联测和离线重放必须区分：四页官方正文已经重新捕获最终URL、原始与正文哈希及段落偏移；先前失败的三个目标案例均有修复后的有效模型轮次。三个领域保存的真实修订输出通过修复后编译器及B硬约束重放，随后三例在修复后的真实生成、自查与B校验链路均成功。这不是语义准确率、业务worker持久化、发布授权或学习收益。旧失败不覆盖。详细边界见[收尾验收](../测试验收/B收尾验收与A接线状态.md)。

### A仍需接入，B接口已经提供

1. `agent_evidence.proposal`传入服务器独立构造的`server_transfer_proofs`：认证owner后重验活动映射、签名、源正式检查、双方版本/范围、撤销/更正和统一截点。模型/浏览器载荷不能产生可信证明。没有完整证明时继续needs_review；不伪造目标本地FormalCheck。
2. Wiki业务接入：授权快照读取、Wiki及item版本、proposal_id幂等、锁定事务、审核决定及暂停/撤回/恢复界面。B函数只返回提案，不进行任何存储或发布。领域Wiki不能公开学习事件ID；私人依据放restricted_audit_event_refs，且恢复与事务均重新核当前同意和脱敏审阅。事件状态未知不能恢复。
3. 正常账号及worker联调：正式检查建议的创建/恢复/作答和主Agent的B上下文已接入。跨目标证据、Wiki生命周期及真实图修订还需A按上述生产入口验证权限、取消、迟到、并发版本、回滚与持久化。离线和重放结果不能替代该验收。

这些事项属于A的存储/鉴权/界面接线与联合验收；本轮没有为了演示绕过发布门槛。后文保留具体参数模板及历史交接。

## 2026-10-11：主Agent接入B算法与正式检查建议执行

用户要求先完成两项高优先级接入，本轮直接修改对应A业务与主web，不改web_B/web_C或三个对话各自负责的算法文件。共享契约更新至0.2.25，无新迁移、日常库操作、私有配置改动或Git提交。

1. **主Agent与学习工作台**：`learning_algorithm_context.py`在当前账号、目标及图快照上调用B能力账本、硬约束规划和资源排序。可信事件通过服务器审核签名校验，其他目标的记录只经有效显式映射复用；未知能力与工作草稿保持保守状态。`learning_context`不再对自主Agent返回空账本/规划/资源；模型的只读工具读取同一轮授权快照。主页面使用这些结果展示能力状态、下一步及资料顺序，保留原AI安排。AI安排第一步不能跳过B判定未满足的必要先修；保存时重新检查实际状态。刷新页面不调用模型。
2. **建议到检查的执行**：B的`propose_evidence_next_step`由`agent_evidence.py`接入。GET `/goals/{goal_id}/evidence-next-step?node_id=...`只返回公开建议，正式图发布需要实际accepted候选、可重现图内容及对应审核依据，图版本数字本身不够。POST `/goals/{goal_id}/evidence-next-step/start`显式执行，重新验证拥有者、目标/图版本、服务器节点范围、题库指纹、权限与待处理状态；同一建议的重试恢复同一检查，不重复出题。随后复用已有作答、帮助状态、人工观察、追加事件和历史恢复接口。主Agent可读取检查建议，节点面板与对话菜单可打开“范围检查”。

建议接口仅接收服务器构造的最小快照，不把私有rubric、参考答案、审核签名或用户答案传入模型工具。执行请求不接受浏览器提供的scope或可信观察标记。题目仅覆盖节点子范围时，明确说明不能代表整个节点已掌握。已答题、已拒绝、冲突或不支持的范围保持原状态，不自动重建题目或换成模型评分。

验收为离线合成环境：11项新增接入测试覆盖主Agent实际读取两个只读工具、建议不写入、执行/恢复/版本冲突、范围准入、跨账号隔离、签名/撤权、其他目标记录隔离、资源过滤和不能跳过必要先修。正式检查浏览器夹具通过开始、恢复、提交、重复阻断、待审阻断及隐私导出；原主Agent学习流程和四主题浏览器回归保持。最终后端340项、算法459项、契约21项通过；统一20组离线交付全部通过，记录在`artifacts/reports/delivery-20261011T051054431064Z/`（其后端338项截点之后补充两项保护回归，最终完整340项见专项`api-final.log`）；本轮专项最终记录在`artifacts/reports/agent-b-bridge-20261011/`。

**继续保留的边界**：当前WorkBuddy生成的工作草稿未经正式审核时只能普通练习，不能通过新增入口绕过发布门槛。真实独立观察、题目领域质量和学习收益仍按用户要求暂缓；合成观察测试不代表实际人员已经完成。授权的跨目标证据可进入账本，但若没有当前目标的正式检查记录，检查建议仍保守待审，不伪造一条本地检查。新的WorkBuddy真实全流程模型输出尚未在本轮实测，本轮实际模型/搜索调用均为0。

Wiki完整业务接入和规划优于简单基线的证明不属于这两项接入验收；三个对话的其余成果待统一检查。下方旧模型、空工作台和“待A接入”描述保留为历史截点，本节覆盖这两条当前状态。

## 2026-10-11：三个对话交付后的生产接入与统筹验收

本轮已将难度偏好和访问准入两个独立模块接入`resource_ranking.api.rank_resources`，而非只保留未使用的辅助函数。方法版本`resource-ranking-transparent-match-0.2.0`：同等条件下符合明确难度偏好的资源获得最多0.04分加成；满分封顶时仍按难度匹配打破同分；未知难度不被推断。明确不可访问资源进入rejected并记录原因，全部不可用时返回空列表/needs_input，不偷偷回退。简单基线与当前排序共用访问准入池，原始标签和相关性分母保持。

原缺陷复现的修复后结果：入门资源0.99分、高阶资源0.95分；不可访问候选被拒绝。代码与同分封顶、无偏好兼容、未知难度、全不可访问及公平候选池回归均通过。学习工作台的原规则接入继续消费同一排序入口；主自主Agent的AI安排/资源与B正式账本的贯通仍按下文接续，不把纯算法接入写成全UI流程已改变。

目标验收入口已从实际Settings/AIRuntime记录GLM、官方DeepSeek或WorkBuddy身份，发现意外模型/端点时阻断；缺失usage保持null，失败/回退不算真实成功。统筹另修正完整逐轮模式中局部AIRuntime导入导致初始化失败的问题，并补无调用准入回归。8冻结案例/13轮预检通过，当前模型的13轮真实语义联测尚未执行；人工标签继续暂缓。`run_extended_acceptance.py`的图生成/修订验收仍有旧TEXT_MODEL/生成身份假设，需要下一轮单独适配，独立审核模型仍固定GLM-4.6V。

最终本轮算法421项、API369项通过。核心评测`artifacts/reports/20261011-021225-member-b-core-benchmark/report.json`失败0，基线失败10、未运行项保留；两法均过滤1条不可访问资料，剩4条，当前NDCG@5为0.7754、简单基线0.8238，仍无排序优于基线结论。与旧报告候选准入不同，不能把前后数值差直接归因于难度机制。本轮不改冻结预期，不作真人/学习收益结论。

本地统筹报告位于`artifacts/reports/b-round-integration-20261011/`。本轮0真实模型/搜索，不改私有配置、日常库、权限、共享契约或前端；契约0.2.24/迁移0008不变，未提交推送。下方较早模型/接口/验收数字保留为历史截点。

## 2026-10-10：用户要求启动后的运行状态

用户在合并验收后明确要求运行查看效果。已使用原生SQLite备份及原始记录指纹核对，将`runtime/storage/skillsmap.local.db`从0007升级至0008，原有记录保留。实际升级报告：`artifacts/reports/local-migration-20261010T084429Z/report.json`；备份留在忽略的`runtime/storage/backups`。下面“日常库未升级”描述的是先前合并验收截点，当前已经完成升级。

前端`http://127.0.0.1:5173/`、后端`http://127.0.0.1:8000`及前端代理health均HTTP200；启动前排队/运行地图任务0，后台worker正常启动。现有配置为GLM-4.5-Air文本、GLM-4.6V视觉，主Agent为live，文字/视觉/搜索就绪；只检查本地状态，不发送模型或搜索测试请求，不改变私有配置。未提交推送，web_C未修改。

## 2026-10-10：A最新版本与三个对话成果的合并状态

基准：A远端`e1c3a22`；本地main已同步，B累计实现及本轮三对话成果仍为本地未提交代码。共享契约`0.2.22`，唯一迁移头`0008`。下方10月9日段落作为历史保留；本节覆盖其旧接口、迁移编号和“只测试最后一轮”等状态。

### 三个对话实际交付

- 完整多轮目标联测：冻结8例、13轮，已保存全轮输入、逐轮输出、明确采纳脚本和实际成本。此前该对话实测13/13机械检查通过，15437输入/638输出tokens，0搜索和0自动重试；不能当作语义准确率。合并后再次离线验证13轮计划通过，没有重新调用模型。
- 图修订单因素消融：身份/范围、目标边界、无关修改惩罚各有1个配对合成案例；实际发布保持生产校验，三个消融轴均未发布危险候选。独立reviewer保留严格JSON、服务器正文片段ID与引用绑定测试，不把离线报告冒充真人或真实领域通过。
- 能力范围及公平基线：9个能力配对案例覆盖coverage、depth、context、identity、显式映射，9/9通过；6个同候选池、同硬约束和同预算规划场景。核心报告保留基线失败与未运行项，资源排序单案例低于简单匹配结果也未隐藏。

合并后核心复测：`artifacts/reports/20261010-082718-member-b-core-benchmark/report.json`，当前实现失败0，基线失败10，共有2项对比差异观察，资源排序单案例低于简单基线；整体状态仍为`measured_with_baseline_failures_and_not_run`。模型正文审核、完整重生成对照及条件复杂算法仍有未运行项；42项合成预期仍待独立领域审核。它不是研究质量已完成的证明。

### 与A的冲突及解决方式

1. **Agent协议同名但格式不同**：A主接口`/agent-conversations`及自主工作台保持；B受控入口改为`/algorithm-agent-conversations`，服务文件为`bounded_agent_conversations.py`，实体表`bounded_agent_conversations`。碰撞的共享形状改用`AlgorithmAgent*`；独立保留确认、取消、队列和审查。前端“行动对话”“记录与复用”入口保留。
2. **重复0007迁移**：保留A已发布0006/0007，新增0008识别已知旧表、补齐缺表，完整核对后把旧B会话移入独立表。新库、A旧0007、B旧0007、未知结构拒绝、私有快照恢复均在临时SQLite测试。旧事件、检查和原会话内容不重写。日常库未自动升级；不得只凭版本号stamp或直接删除历史表。
3. **路由遮挡**：保留一个候选accept/reject通用路由，具体人工材料/逐项审核路由在其前面，避免被通用参数路由挡住。A指定账号人工审核和B用户名授权人工审核两条接口都保留；自动独立审核与人工入口可以共存，发布仍按实际签名身份复验。
4. **提供者身份冲突**：A主应用继续按已有配置选择GLM/DeepSeek；独立审核工厂固定使用GLM-4.6V，并核对真实provider/model，不能随主模型切换后仍贴GLM标签。审核开关、签名密钥和实际账户权限需要运维明确配置，本轮没有启用新调用或指定真人。
5. **旧草稿错误确认**：未采纳的最新明确更正及needs_clarification字段会阻止确认旧稿；用户明确保存所选字段后可继续。A自主Agent仍须有效拥有者、活动run及自己的完整/就绪审查。版本/幂等、精确原句引用和首轮手动稿兼容保留。
6. **图根节点检查**：进入业务模型修正阶段前，要求生成输出中的goal节点明确匹配已确认目标，不用B规范化自动补根掩盖错误标题。规范化纯算法入口及严格业务修正分别保留。
7. **前端兼容**：A自主学习安排优先；B证据状态、受控行动、检查及复用功能保留。旧拦截浏览器夹具补齐新只读端点，当前导出版本更新到0.2.22；不通过放宽测试把模拟检查标成真实掌握。

### 仍需接续的边界

- A自主对话中的开放题反馈/个人标签记忆仍是unverified，**没有自动转换为B正式checks或可信掌握证据**。B正式检查、私有rubric、独立观察及映射API/面板已存在；主Agent按业务决定是否增加工具接续，不能直接提升可信标签。
- B正式检查和跨目标复用以正式图与范围/版本为依据；A的版本0工作草稿能够展示和讲解，不等于已独立审核发布，也不能用它绕过正式测评门槛。
- Wiki编译算法/对照实验已保留，A个人标签记忆不是Wiki审阅/提交/发布业务，Wiki完整产品闭环仍未接入。
- 独立领域标签、真人审题、实际审核决定和学习收益按用户要求继续暂缓，原因见[人工事项](B无法通过代码替代的人工验收事项.md)。
- 本次合并0真实云模型/搜索调用，不读取展示密钥；web_C保留且未改设计。代码未提交/推送，私人运行报告只在本地。

### 合并验收

最终20组离线交付检查全部通过：API332、算法396、契约21、生成类型、目录链接、前端构建及14组模型/浏览器夹具检查。机器汇总：`artifacts/reports/main-a-b-merge-20261010/report.json`；API早期失败保留，最终332项完整复测替代关系已记录。临时SQLite验证0008，两种旧0007和快照恢复保留原始记录；本轮未测试PostgreSQL0008，也未升级日常库。

本地Vite已启动于`http://127.0.0.1:5173/`；日常API未擅自重启或自动升级。在原库使用新后端前，先执行有备份及记录校验的0008升级，不得把仅前端启动当作全栈已经验收。

---

更新日期：2026-10-09。基准：main `142579f`加当前未提交修改；共享契约`0.2.15`、迁移`0007`。本文供A在B本轮修改后接入和验收，不能将尚未成功的真实调用当成上线许可。

> 2026-10-10：交接说明继续保留，三个协作对话的任务仅通过对话中的可复制文本分配，不再维护任务分工文档。已有本地实现代码未随此前文档提交上传；文中源码和报告指向共享本地工作区，不能仅凭GitHub出现本文就认定远端代码已同步。B侧后续修改统一验收后更新本文。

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

## 2026-10-11：跨目标可信证据侧带与 Wiki 生命周期（接口说明）

本节是本轮 B 的后续交付，保留上方主控已接通的账本、规划、资源和正式检查流程状态。本轮没有改 A 服务/数据库/前端、公共 schema、正式检查创建/恢复/作答/事件保存，也没有执行实际模型、搜索或资料 HTTP 请求。

### 跨目标证据与检查建议兼容

`propose_evidence_next_step(context)` 原有单参数入口不变。新增可选的关键字参数 `server_transfer_proofs=[...]`；它与 `context` 分离，不是 `CheckRequest` 或公共 API 字段。把 `server_transfer_proofs`、`reviewed_equivalence` 或其他可信标签塞入 `context` 仍因未知字段而失败。没有侧带时，账本为 `verified_independent` 但没有当前目标本地 `FormalCheckRecord` 的结果仍为 `needs_review`，维持原有保护。

侧带样例位于 `data/fixtures/member-b-trusted-transfer-proof-v1.json`，精简协议字段为：

- 根级：`protocol_version`、`owner_id`、统一 `history_cutoff`。
- `mapping`：`transfer_id`、`active` 状态、`source_to_target` 方向、源/目标目标 ID、节点 ID、目标/图版本、双方完整 scope，以及 `review`。
- `review`：只能由服务器调用 `capability_transfers.reviewed(link, session, settings)` 验签后构造，提供 `verified_by=capability_transfers.reviewed`、`status=valid`、审核者 ID 和映射绑定指纹。B 只校验字段和绑定，不持有密钥、不自行验签。
- `source`：同一所有者、当前源目标/图/节点/范围版本、源账本 `evidence_status=verified_independent`、`coverage_status=matched`、无冲突、事件引用、服务器 `trusted_event_ids`、最小正式检查记录、最小事件记录（无 note/答案）及同一历史截点。
- `target`：当前目标/图/节点/范围版本、当前目标事件引用、投影事件的 `{projected_event_id, source_event_id}` 对应和同一历史截点。

B 还验证：两侧目标确实不同、scope 的 coverage/depth/context 等价、映射方向正确；源正式检查为当前版本、已回答、passed、independent、deterministic 或 human-reviewed，覆盖整个源范围；支撑事件同时属于源账本和服务器可信事件集合；支撑事件没有撤销、更正或越过历史截点；投影 ID 与 `project_events` 的确定性 ID 相等，且确实出现在目标当前账本引用中。源/目标身份、映射状态、版本、owner、事件引用、冲突、来源和投影任何一项不完整均为 `needs_review`。

在目标账本已是 `verified_independent` 的前提下，有有效完整侧带时才返回 `already_supported`，并明确证据由经服务器核验的跨目标映射提供；不会伪造当前目标 `FormalCheckRecord`。本地当前正式检查原路径优先且保持不变。自述、assisted、普通未审映射、源检查失败/过期/更正、撤销映射、跨账号、范围不足、版本变化、截点不一致或无源事件/投影对应均不能满足“避免重复检查”。

### A 当前接线和需要新增的最小内部字段

A 已将跨目标事件投影并在当前账本中体现能力状态，但 `apps/api/services/agent_evidence.proposal` 当前只给 B 当前目标的检查记录，因此当目标节点仅有迁移证据时，B 缺少源检查佐证；本轮 B 没有改 A。A 应在身份验证后按如下顺序构造**服务器内部** sidecar：

1. `capability_transfers.active_inputs(session, owner, target_goal, current_graph)` 重验映射两端目标/图版本、节点身份与范围；对每条活动映射调用 `capability_transfers.reviewed(link, session, settings)` 验证当前审核签名绑定。不能信任持久行里的 `reviewed_equivalence` 布尔本身。
2. 读取源目标当前事件和正式检查。通过 `formal_checks.trusted_ids(session, owner, source_events, settings)` 得到服务器认可的可信事件集合；源检查按 `FormalCheck` 的当前目标/图/检查版本、公共题目、outcome 和 event_ids 最小化，不含答案、私有评分规则、reviewer 私料或 note。
3. 在同一历史截点计算源账本及目标账本。用现有 `learner_modeling.transfers.project_events(..., reviewed=True, trusted_event_ids=..., history_cutoff=...)` 生成投影，并保留其 origin 映射。新增 `projected_event_id(transfer_id, event_id)` 与投影函数共用 ID 推导。
4. 将 sidecar 独立传给 B：

```python
proposal = propose_evidence_next_step(
    minimized_current_target_snapshot,
    server_transfer_proofs=verified_transfer_proofs,
)
```

A 必须把已经认证的 `owner` 绑定到 sidecar 两侧，在生成时复查撤销、范围变化、事件更正/撤销、源检查失效与并发版本变化；任何不完整条件都不传可信证明。B 的纯函数无法证明对象来源于数据库或验证服务端签名，侧带不得来源于浏览器、模型输出、客户端 `reviewed_equivalence` 或事件正文。签名和访问权责任仍完全在 A。

### Wiki 版本、失效、撤回与恢复

旧 `compile_wiki(context)` 和 `existing_wiki` 调用仍兼容。新内部入口应传 `wiki_snapshot={wiki_id, owner_id, visibility, version, history_cutoff, items, applied_proposal_ids?}`、同值 `base_wiki_version`/`history_cutoff`、授权事件/知识来源和显式候选。B 不写数据库或发布。

完整快照要求 Wiki ID、owner、private/domain visibility、非负 Wiki version、带时区的历史截点和唯一条目 ID；每个当前条目需有正数 `version`、status、匹配可见性/所有者以及分开的学习事件/知识来源引用。重复或冲突的 `item_id`、跨 Wiki owner/visibility 条目或错误版本返回确定错误，不按输入顺序选赢家。编译时 `base_wiki_version` 必须与授权快照一致；较旧基线返回 stale/needs_review，较新基线返回 conflict/needs_review。给定历史截点后的事件、缺少有效时间戳的事件不会进入候选依据，并有单独警告。

每个 append 提案新带 `proposal_id`、`wiki_id`、`wiki_owner_id`、`base_wiki_version`、`history_cutoff`、引用的 `event/source` 版本和更正目标 `supersedes_item_id + supersedes_item_version`。缺版本仍为 unknown；不会从当前值倒推旧版。`validate_wiki_proposal_binding(proposal_item, current_wiki)` 返回 `accepted / expired / conflict / duplicate / needs_input`；accepted 仅表示身份、owner、可见性、基线/截点、更正对象版本可继续进入 A 审阅事务，不表示保存、审核通过或发布。

`propose_wiki_invalidation_updates(current_wiki, events=..., knowledge_sources=..., authorization_context=...)` 逐条给出 `pause_for_review`、`pause_and_recompile` 或 `propose_withdrawal`。明确 revoked/invalid/更正/内容版本变化有独立原因；`verification_status=unreachable` 只说明访问不可用，建议暂停/重编译复核，不证明知识内容错误。来源不在本次快照中只会“pause/待刷新，状态未知”，不作失效结论。历史条目和原始 evidence refs 始终保留。

`propose_wiki_restore(current_wiki, item_id=..., base_wiki_version=..., events=..., knowledge_sources=..., authorization_context=...)` 只对暂停/撤回等生命周期条目产生新的 `proposal_ready`。它检查当前 owner/发布权限、Wiki/条目版本、引用当前状态与内容版本、更正冲突、私人事件授权及当前公共发布同意；缺数据为 `needs_input`，显式 false/撤销同意为 `blocked`，冲突为 `conflict`，资料版本变化为 `needs_review`。即使 ready，恢复后的新版本仍是 `pending_human_review`，不恢复旧审核状态，不执行写入。

A 的顺序：读取当前授权快照→B 编译提案并展示引用/冲突/基线→人工审核→在锁定事务中重读权限、Wiki version、条目版本、来源/事件截点及幂等 proposal ID→调用绑定校验→仅追加新版本、保留旧版本。失效建议写入暂停/撤回状态也须由 A 重新校验当前引用和权限；恢复须重新审核，且事务中再核同意、来源版本和当前冲突。并发更新要求刷新后重新编译；失败事务不改历史。

### 本轮离线验收边界

离线测试覆盖可信迁移成功与失败、无当前本地检查、不完整/伪造字段、方向/owner/scope/version/cutoff、源检查状态、事件更正和投影来源；Wiki 覆盖快照/提案版本、并发更正、重复/冲突身份、截点、来源撤销/缺失/改版、事件更正、恢复权限、现行冲突与隐私同意。夹具 `member-b-wiki-lifecycle-v2.json` 与 `member-b-trusted-transfer-proof-v1.json` 均为模拟协议样例，不是领域质量标签。人工知识正确性、Wiki 人工审核、真实账号隔离、A 事务持久化和真实学习收益仍需人工/业务验收，B 纯函数通过不代表完成。
