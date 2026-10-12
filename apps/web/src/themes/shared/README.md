# 主题公共样式

`surfaces.css` 管理主题选择器、工具提示、深色表面与基础节点皮肤；`refinements.css` 保留已有交互动效；`journey.css` 管理路线、能力档案和历史时间线，颜色使用主题 token。

`atlas.css` 是四种主界面统一几何的唯一位置，按 data-theme-layout=atlas 与 atlas-layout 应用导航、目标、画布、详情和手机位置；颜色来自主题 token。公共皮肤按 data-theme-base 或 data-color-scheme 定义，专属配色/装饰放成员自己的目录。不加入学习业务状态或数据写入。

`transition.css` 管理左向右主题遮罩、幕布降级、操作锁定层和固定选择器位置；行为在 ThemeProvider。`agent.css` 管理跨主题 AI 分屏、拖动柄、输入和手机全宽，使用公共 token 与 --agent-width，不写学习数据。

`controls.css` 最后加载，管理四主题嵌套控件、知识关系卡片、详情答疑入口、弹窗候选行、导出/合并说明、自查反馈、原生选择框、状态提醒和高级账号输入。关系卡片的分组标题、底色、标题、说明、箭头及悬停/键盘焦点分别使用主题 token，不能只覆盖父面板；悬停和焦点时说明文字加深，保留浅绿主题的可读性。颜色从主题 token 读取；`--theme-positive`、`--theme-warning`、`--theme-danger` 提供可读的状态色，未定义时回退到主题强调色。浅绿定义 `--theme-control-text` 作为按钮文字色，避免强调色在半透明浅色按钮上的对比度不足。

v0.11.9：agent.css的发送者span样式只作用直接子元素，避免覆盖公式/高亮；AI正文的跨主题样式由features/tutor/markdown-answer.css按需加载，仍使用共享主题token。

2026-10-09实测修复：`controls.css`统一页面内嵌与弹窗的info-box/JobOutcome背景、标题、正文、诊断颜色，覆盖旧water皮肤的固定浅绿配色；账号主界面和高级管理共用，不能只在modal内适配。`agent.css`分屏地图几何仅用于桌面，手机保留完整地图尺寸并提供页头对话入口，避免关闭后无法恢复/背景地图被挤成0宽。任务状态与发布门槛不变，新增回归为合成HTTP，不调用模型。

v0.12.5：agent.css统一双方聊天背景/16px正文、菜单/手机及折叠摘要；可选--agent-copy/secondary/assistant-bg/user-bg由主题tokens提供，游戏以浅正文/绿色气泡覆盖，不改变地图几何。

2026-10-10 v0.12.8 / 契约0.2.20：渐进目标起点、原话能力线索、实际规划/教学复查、收起继续执行和来源/布局修正；详见docs/测试验收/渐进Agent与后台对话验收.md与ADR0035。本轮仅合成验证，0真实模型/搜索，迁移0006不变。

2026-10-11 Web0.12.12 / 契约0.2.23：主文字真实SSE推理增量、供应商默认输出额度及完整保存、助手无外框和主题轻渐变。云图以cloud-working-graph.md/output_schema统一source_ids与复查格式，保留来源/版本/权限保护。实际16模型尝试/2原生搜索HTTP，余额拒绝后停止，最终建图与中文全文仍待复测；详见docs/测试验收/流式推理与地图失败排查验收.md和ADR0040，不自动提交推送。
