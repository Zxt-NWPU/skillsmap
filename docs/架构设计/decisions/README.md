# docs/架构设计/decisions

- [0050：路线沙盘、冲刺与学习探索](0050-learning-sandbox-sprints-and-insights.md)：时段分配、原始作品、真实候选桥与离散盲区。

- [0046：相关记忆预算与先修导航](0046-memory-budget-and-learning-queue.md)：先筛选再由Agent总结，删除选择与版本事务，正常空正文修正和未掌握节点导航。


- [0044 学习位置与持续能力探索](0044-grounded-learner-position.md)：Agent动态维度、原句/实际反馈、记忆/范围失效、位置与选择独立，0009不变。

- [0030 DeepSeek原生搜索](0030-deepseek-native-search.md)：Messages协议、结构化来源、付费双计数、取消与兼容边界。

- [0027 范围检查与证据复用](0027-scoped-checks-and-evidence-transfer.md)

编号 ADR：0001-topic-name.md。

目录与命名规则以 [项目结构与命名规范](../../开发协作/项目结构与命名规范.md) 为准。功能完成状态以当前代码与对应日期的验收记录为准，目录或文档存在不代表功能已完成。

- [前端原型与真实服务边界](0001-frontend-prototype.md)

- [共享契约与持久化边界](0002-contracts-and-business-transactions.md)

- [默认游戏主题与业务分离](0004-game-theme-and-layout.md)。

- [主题注册与工作台页面](0006-theme-registry-and-workbench-pages.md)。

- [成员星系渲染接入与 AI 分屏](0007-cosmos-theme-and-agent-split.md)。

- [天赋图布局与主题皮肤分离](0008-shared-atlas-layout.md)。

- [成员 B 基础算法适配与待复核候选](0009-member-b-algorithm-adapter.md)。

- [共用主工作台的账号数据接入](0010-account-atlas-workbench.md)。

- [开发模型接入与证据展示修复](0011-model-provider-and-evidence-display.md)。

- [目标澄清草稿独立持久化](0012-goal-conversations.md)。

- [GLM整轮准入与答疑阶段取消](0013-ai-request-control.md)。

- [0014 候选保存、骨架降级与服务失败](0014-job-outcomes.md)（v0.11.2工作区）

- [0015 学习自述确认与单链更正](0015-self-report-corrections.md)。

- [0016 目标建议逐项采纳与独立草稿保存](0016-user-reviewed-goal-drafts.md)。

- [0017 共用候选审阅与只读差异投影](0017-shared-candidate-review.md)。

- [0018 大图局部分支与显示成本控制](0018-map-rendering-budget.md)。

- [0019 账号目标导出格式与字段投影](0019-account-goal-export.md)。

- [0020 显式模型验收与单次搜索授权](0020-opt-in-model-smoke-and-search.md)。

- [0021 共享AI回复的安全按需Markdown渲染](0021-safe-lazy-markdown-answers.md)。

- [0022 同机准入、任务取消与私有备份](0022-local-admission-cancellation-and-backup.md)。
- [0023 B字段提案与候选绑定复核接入](0023-b-field-proposals-and-candidate-review.md)。

- [0024 两种0004数据库状态合并](0024-merged-migration-convergence.md)。
- [0025 对话作为Agent工作台主入口](0025-conversation-led-agent-workspace.md)。

- [0026 持久Agent与有界行动/模型路由](0026-bounded-agent-and-provider-routing.md)。
- [0027 人工决定/发布授权与旧快照兼容](0027-human-review-and-compatible-snapshots.md)。

- [0028 独立空白账号体验与提议完成](0028-isolated-empty-account-experience.md)。

- [0029 工具反馈、行动复查与完整候选修正](0029-agent-tool-feedback-and-full-graph-repair.md)。

- [0030 DeepSeek原生搜索与来源URL契约](0030-deepseek-native-search.md)。
- [0031 自然对话与后台自动整理](0031-natural-dialogue-autonomy.md)。

- [0032 Agent对话呈现与只读本轮变更](0032-agent-conversation-presentation.md)。

- [0033 Agent语义与服务端审查](0033-agent-semantic-decisions.md)。

- [0034 Agent工作地图与持久学习安排](0034-agent-working-map-and-learning-artifacts.md)。

- [0035 渐进目标地图、后台对话与真实复查](0035-progressive-agent-and-background-dialogue.md)。

- [0036 第三方逐轮推理、工作图和个人记忆](0036-provider-reasoning-and-personal-memory.md)。

- [0037 自动视图与原生搜索多批兼容](0037-automatic-view-and-native-search-batches.md)。

- [0038 地图入口、统一反馈与来源ID编译](0038-map-first-feedback-and-source-ids.md)。

- [0039 持久Agent、上下文压缩与正文工具](0039-durable-agent-context-and-source-tools.md)。

- [0040 真实增量推理与统一云图协议](0040-provider-stream-and-cloud-graph-protocol.md)：完整输出、资源保护和实测失败边界。

- [0041 资料研究收尾与真实页面链接](0041-agent-research-completion-and-observed-links.md)：两次不同查询、回答预留、原生搜索SSE、观察链接和十来源持久化。

- [0042：增量地图工具与领域归档](0042-incremental-graph-tools-and-domain-lifecycle.md)。

- [0043：私有工作Wiki与可信迁移证明](0043-private-working-wiki-and-transfer-proofs.md)。

- [ADR0045：主动诊断与局部重规划](0045-active-diagnosis-and-bounded-replanning.md)：未校准信息增益选择、实际问题历史、结构影响闭包和依据竞态保护。

- [ADR0047：节点内容与普通练习持续适用](0047-node-content-practice-continuity.md)：无关改图保留、同事务撤销及旧版本兼容，不授予掌握。

- [ADR0049：Cloudflare 同源代理与 Railway SQLite](0049-cloudflare-railway-sqlite.md)：正式 DeepSeek、持久卷、单实例与备份恢复，公网待验。
- [ADR0051：光迹主题与知识光场](0051-lumen-knowledge-field-theme.md)：第五主题、背景能力、焦点几何、静态降级与字体授权。
