# apps/web/tests

2026-11-17：`learning-history-export.mjs`通过拦截API验证实际导出弹窗的AI题目/项目/原答/反馈预览与下载内容、隐私排除、旧后端不完整响应保护；无真实模型、搜索或账号库写入。

`agent-round-folding.mjs`验证同标签页刷新后的未提交原答案/帮助选择，不发起模型调用；`practice-draft-model.mjs`检查按账号/领域/节点/会话恢复、清除、损坏和禁用存储。`agent-learning.mjs`验证专用practice_turn与完整原答案的分离，四主题沿用实际答题面板。

`learner-position.mjs`在四主题、聊天分屏和手机验收位置与选中态独立、可展开能力概况、定位、刷新及删除记忆后即时失效；全部API拦截，无模型/搜索/日常数据写入。已纳入固定交付检查。

`SKILLSMAP_TEST_SEARCH_PROVIDER=deepseek`运行`ai-assistant.mjs`可验证native状态/成本提示/来源/停止与关闭，所有API为拦截合成回复，不调用真实搜索。普通运行保留GLM/basic兼容回归；真实个人服务只读就绪证据见[原生搜索验收](../../../docs/测试验收/DeepSeek原生搜索接入验收.md)。

`SKILLSMAP_TEST_SEARCH_PROVIDER=workbuddy`运行`ai-assistant.mjs`可验证 WorkBuddy/basic 搜索的来源展示、图文请求、失败与停止，以及未知搜索额度不冒充免费或 Tavily/DeepSeek 原生搜索。所有 API 为拦截合成回复，不调用 WorkBuddy、真实模型或搜索服务。

2026-10-09直接验收：`live-zero-account.mjs`专门记录本轮获批的独立DeepSeek新账号，真实浏览器→5175→8002，无响应夹具；固定输出deepseek-zero-20261009，不能作为自动付费回归。--resume恢复原QA/计数，--finish-readonly只读取已保存消息和测试主题/恢复/隔离，不重发问答或图生成；先启动同轮审计服务。手工新一轮流程见[测试成员手册](../../../docs/测试验收/测试成员从零完整操作手册.md)。`agent-workspace.mjs`增加四主题手机空账号重新打开/输入及背景地图非零尺寸检查；`job-outcomes.mjs`增加四主题内嵌/弹窗明暗和文字对比度，均为合成HTTP/0模型。`theme-surfaces.mjs`先关闭默认Agent再打开详情，避免用过时面板假设定位知识关系；Markdown渲染回归显式关闭默认联网，默认选择另由AI/Agent回归覆盖。

2026-10-08：对话相关用例按桌面默认展开更新打开步骤；ai-assistant验证同目标跨节点消息/草稿保持、原上下文、迟到取消及当前搜索授权。ai-live-text仍是显式真实调用工具，本轮未执行。

本地规则练习验收：从仓库根目录配置 `PYTHONPATH=apps/api/src;algorithms/src;.`，运行 `scripts/dev/serve_rule_practice_api.py`（临时SQLite/合成账号/模型禁用，端口8095）。从apps/web执行 `SKILLSMAP_TEST_API=http://127.0.0.1:8095 npm run verify:rules`。不要改Vite的日常后端或使用用户数据库；测试后POST测试服务的`/__test__/shutdown`清理临时库。

前端单元和组件测试；跨应用端到端测试放根 tests/e2e。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。

smoke.mjs 运行20项模拟学习流程；refinements.mjs 运行6项界面检查；inspect.mjs 生成独立浏览器截图。先启动开发服务，结果存 artifacts/reports/web-prototype。

experience.mjs（npm run verify:experience）验证多尺度显示、空搜索恢复、状态真实性、分支入场、手机面板命中与滚动、运行中减少动效，共7项。

themes.mjs 覆盖四主题切换、学习事件与图一致性、偏好刷新、手机布局和账号空间共享主题。水面专属检查显式选择 water，业务流程默认验证 game。切换后的测试须等待 data-theme-switching 解除再采样，不在锁定过程中测试后续动作。

v0.7：journey.mjs 验证路线节点、能力聚合/筛选/搜索、统一时间线、返回画布、多主题和手机；theme-extension.mjs 验证成员新增目录的自动注册、覆盖保护、偏好及移除回退，结束清理已知合成文件。

v0.8：theme-agent.mjs（npm run verify:theme-agent）8 组检查：成员真实粒子渲染、切换期间实际鼠标/键盘锁定、四主题按钮位置/数据一致性、半屏地图分离、拖动/键盘/刷新宽度、模拟发送和讲解偏好、手机、无 WebGL/View Transition 降级及减少动效。均使用独立合成浏览器上下文。theme-extension 创建/清理目录会触发热更新，必须最后串行执行。

v0.9：refinements.mjs（verify:ui）6 组改为统一 atlas 的实际几何检查：四主题桌面元素、三页面、背景/圆形节点、浅绿历史数据与 UI 缩放、AI 分屏、减少动效及手机。旧侧栏不再展示，原侧栏展开采样不再作为主界面验收。页面入场动画结束后比较边界，合成旧 viewport/position 用于验证无迁移/覆盖，不读取个人数据。

v0.9.1：server-algorithm.mjs（verify:server-algorithm）4 组 UI 契约夹具检查：B 模式提示、待复核不允许接受、警告确认不能绕过、刷新保持限制以及旧演示接受兼容。默认先构建并启动 npm run preview（4173）；可用 SKILLSMAP_WEB_TEST_URL 指向其他端口。通过拦截 HTTP 返回合成契约验证组件，实际 PostgreSQL 接入另见 tests/integration，不把夹具结果当真实后端或模型验收。

v0.10.1：`account-semantics.mjs` 在 Vite 5173 导入编译模块，5 组验证边条件、更正链、部分测评及 any/all/optional。`server-algorithm.mjs` 扩为 9 组，增加 UI 夹具中的模型模式、更正后节点/能力/审计历史；仍不调用真实模型。`journey.mjs` 节点定位按标题元素匹配，避免关系说明重复包含标题导致歧义。

`theme-surfaces.mjs`（verify:theme-surfaces）检查四主题三页面说明、知识关系分组/卡片标题/说明/空状态、详情答疑入口、候选子行、自查答案/结果、导出、设置和账号表单的配色；关系卡片覆盖悬停及键盘焦点，检查焦点轮廓。补充打开知识关系和设置弹窗时切换四主题，业务数据不变；390px 手机检查关系卡片可读性、无横向溢出及点击导航不改写学习记录。共 7 组，关系截图含四主题桌面和粒子星系手机。文本对比度按实际 computed color 与逐层 alpha 背景计算，保持 4.5 下限；渐变、全屏背景与透明效果仍须人工检查，不能视作整站可访问性认证。账号请求全部拦截为匿名合成响应，没有真实账号写入。截图/采样存忽略的 artifacts。

v0.11：`goal-conversation.mjs`（verify:goal-conversation）要求显式 `SKILLSMAP_GOAL_TEST_API` 指向已迁移、可丢弃的测试API；浏览器转发真实HTTP，创建合成账号，6组验证交流/恢复/同键重试/旧窗口冲突/确认锁/四主题与手机/模拟候选闭环。不伪造业务响应；数据库类型按健康检查记录。`account-atlas.mjs` 的创建流程同步改为目标交流与确认；其真实PostgreSQL运行仍需要正常测试环境。

`ai-assistant.mjs` 在 Vite 5173 使用合成 HTTP 夹具，验证图文/搜索请求、来源链接、失败草稿与附件保留、手动重试历史、节点切换隔离、图/证据不变及模拟标识，不消耗真实额度。已配置密钥的 API 运行时，原 `theme-agent.mjs` 的发送步骤可能调用真实服务；离线视觉回归应停用 AI 或拦截 `/ai/status`。

v0.11.1：ai-assistant增加主动停止保留草稿/附件，6组；account-semantics增两组any/可选的边界，6组；prerequisite-groups（verify:prerequisite-groups）使用新建浏览器存储的合成关系，四主题和390px共5组，地图/路线呈现不同必需组，浏览不改图或事件。smoke/theme-agent已经拦截关闭AI状态，不会消耗实际额度。

`npm run verify:job-outcomes`（Vite5173）执行5组合成HTTP浏览器验收：降级轮询、四主题预览、重试新幂等键、刷新恢复失败、不可直接重试原因与高级管理。夹具不调用真实模型/账号数据库，报告和截图写忽略的artifacts。

2026-10-06：account-atlas支持SKILLSMAP_TEST_API，通过test-api.mjs转发真实HTTP至本机独立测试服务；模拟响应丢失时也使用该目标。日常Vite代理不变。本轮在PG独立schema/8001完成账号工作台12组、目标交流6组；规则/mock/真实模型边界见 [验收](../../../docs/测试验收/PostgreSQL与本地模型联调验收.md)。

`self-reports.mjs`需要SKILLSMAP_TEST_API=http://127.0.0.1:8001及独立PG合成两项coverage fixture：确认/取消、局部更正/历史、未对齐原文、刷新、丢响应同键恢复、四主题和390px。server-workspace/account-atlas等已有脚本同步确认动作；forwardTestApi支持专用服务器，不创建真实用户记录。

goal-draft-review.mjs：专用8001真实PG接口写入/刷新/重试/冲突/确认，只有一次完整模型建议的UI响应是明确合成fixture；7组通过，四主题及390px。对应npm run verify:goal-draft-review，不能称为真实B模型提取效果。

- candidate-review-model.mjs：合成补丁顺序/净变化、历史归属、不变性、版本/身份及安全链接，Node --experimental-strip-types运行。
- candidate-review.mjs：拦截HTTP的主/高级审阅、四主题/手机/键盘/否决，只验证显示与调用边界，不写日常数据库。candidate-review-fixture.mjs提供共用合成样例。运行npm run verify:candidate-review。

v0.11.6：verify:map-rendering运行纯策略/布局/证据8组与合成GET浏览器6组；map-performance-fixture.mjs用于100/500/1000/3000节点测量，measure:map-performance独立运行、不得与其他浏览器计时并行。报告/截图在忽略的artifacts；基线需切换旧代码另测，本脚本不会自动还原代码。默认报告名current，SKILLSMAP_PERF_LABEL指定报告名，千节点截图默认跳过，可选SKILLSMAP_PERF_SCREENSHOT=1；数字采样与截图验收分开。

v0.11.7：npm run verify:account-export执行account-export-model纯数据6组与account-export浏览器6组；复用共享合成导出示例，GET分页全部拦截、其他写请求与外部请求被阻止。四主题/手机、下载、原始历史及隐私选项/失败保护；无需配置或真实后端。产物在忽略的artifacts/reports/account-export-20261007。

v0.11.8：verify:ai运行ai-assistant合成7组（含搜索单次授权/失败重试/停止/上下文切换），无真实调用。verify:ai-live-text必须显式SKILLSMAP_LIVE_TEXT_TEST=1，每次最多一次真实文字请求，无搜索/图片/账号写入，fresh浏览器使用正常5173→8000代理；输出只保存非敏感结果摘要。不要纳入默认离线套件。

v0.11.9：verify:ai-markdown使用全API/外部请求拦截的合成回复，8组覆盖代码复制（Windows换行）、公式、危险链接/HTML/图片、脚注唯一性、四主题、手机与数据不变。报告在忽略artifacts；verify:ai原7组回归通过。ai-live-text的显示断言适应Markdown排版，不要求DOM文字等于原始语法；本轮不运行真实脚本。

verify:handoff：完全拦截HTTP的10组请求恢复/双入口取消/字段采纳/四主题/手机验收；不触达真实账号库、模型或搜索。

v0.12.2 verify:agent增加真实渲染的执行记录/检查类别/轮次、四主题24处对比度（包括小字opacity）和截图；全HTTP拦截，0业务模型/搜索。

`live-agent-reasoning.mjs`/`live-agent-followup.mjs`为2026-10-09明确获批的DeepSeek完整浏览器实测脚本：独立8002/5175、新QA/目标及累计审计恢复，实际20模型/0搜索；覆盖字段、候选、工具、答疑/图片、自述、更正、主题/隔离、停止及未发布导出。固定报告路径/恢复计数仅对应该次案例，不纳入默认交付、不直接重复执行；后续测试成员用手册和新授权。失败路径与最后通过结果分开留证，见[实测报告](../../../docs/测试验收/DeepSeek推理修正与全入口实测报告.md)。

`agent-autonomous.mjs`（`npm run verify:agent-autonomous`）拦截全部API/外部请求，验证普通聊天不显示字段卡或审查表单、自动绑定不清消息、AI草稿/四主题、刷新不重复推理；纳入固定离线交付，不接真实服务。

v0.12.5：agent-autonomous.mjs增加菜单、折叠资料/开发说明、只读本轮变更、四主题字号/对比度及手机9组；截图移至artifacts/reports/agent-chat-polish-20261009/browser，保留上轮旧报告。会话/图文/主题/停止夹具按新菜单和折叠操作调整，实际服务脚本不自动执行。

agent-autonomous.mjs增加整段复制、长输入和历史阅读滚动；全部HTTP拦截。live-agent-natural.mjs是需本轮人工授权的收费演示：原5173/8000、普通账号，--user-authorized必需；--continue恢复自己的原演示账号，--exercise-existing只读已建地图再试教学/自述。凭据只写runtime，不打印或放公开报告；不纳入默认离线交付。

agent-learning.mjs完全拦截API/外部请求，检查Agent路线四主题、草稿节点上下文、开放领域练习历史、刷新不重复推理、本轮局部撤销变化及手机导航；纳入固定离线交付，绝不运行真实DeepSeek。

2026-10-10 v0.12.8 / 契约0.2.20：渐进目标起点、原话能力线索、实际规划/教学复查、收起继续执行和来源/布局修正；详见docs/测试验收/渐进Agent与后台对话验收.md与ADR0035。本轮仅合成验证，0真实模型/搜索，迁移0006不变。

Web0.12.9：ai-assistant增加返回推理逐轮展开/HTML文本安全与发送停止不重复提交；agent-learning覆盖四主题记忆、删除及会话重命名/归档/恢复。agent-workspace使用会话目录打开原线程，不再用主入口历史下拉；所有该组API拦截均无真实模型/搜索。
`live-agent-memory.mjs`是明确授权后使用的收费主软件QA脚本，不纳入固定交付。阶段保留同一QA账号、实际回复/执行轨迹/截图，凭据仅写runtime；各阶段的实际题目必须匹配，不能把固定答案套给新模型题目。`view`/`verify-map`/`verify-rollback`不发模型；`search-check`会重新联网。新报告名用于新账号，不重复运行付费阶段制造通过。

`agent-workspace.mjs`新增自动视图在途串行、后续选择、空闲无写入、版本冲突有限恢复和刷新不增版本。`account-atlas.mjs`由手动保存改为自动选择/拖动恢复；`account-export.mjs`故意让自动视图同步失败，验证导出仍明确使用已保存视图。均保持模型/网络夹具或专用测试API身份。

agent-workspace.mjs新增202接收后刷新继续、SSE拦截、原文历史加载、上下文整理提示和双布局坐标切回恢复；所有外部请求均拦截。固定19项交付仍保留旧行为检查，不运行收费脚本。

2026-10-11 Web0.12.12 / 契约0.2.23：主文字真实SSE推理增量、供应商默认输出额度及完整保存、助手无外框和主题轻渐变。云图以cloud-working-graph.md/output_schema统一source_ids与复查格式，保留来源/版本/权限保护。实际16模型尝试/2原生搜索HTTP，余额拒绝后停止，最终建图与中文全文仍待复测；详见docs/测试验收/流式推理与地图失败排查验收.md和ADR0040，不自动提交推送。

- `workspace-navigation.mjs`：四主题、历史打开、固定层级/编辑地图及领域删除；导出暂时隐藏，旧导出浏览器脚本保留但不进入本版固定主入口验收。

2026-10-12在线闭环：`evidence-workspace.mjs`覆盖局部证据、自述更正、规则练习后刷新、保存成功而读取失败的重试和跨节点迟到响应；`agent-learning.mjs`从账号高级工具查看当前规则建议和过期安排。主导航保持A的简化设计。Agent两组可用`SKILLSMAP_TEST_LOW_POWER=true`复现CI低配提示，不修改产品环境；固定离线检查已纳入。
`learning-queue-model.mjs`验证下一站先修排序、可信掌握过滤、any/all/optional、目标容器及坏依赖；`workspace-navigation.mjs`补领域删除的相关记忆选择和版本载荷。均为合成模型/拦截HTTP，0真实模型/搜索，进入固定交付检查。
