# apps/web/tests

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
