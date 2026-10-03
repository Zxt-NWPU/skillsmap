# 主题公共样式

`surfaces.css` 管理主题选择器、工具提示、深色表面与基础节点皮肤；`refinements.css` 保留已有交互动效；`journey.css` 管理路线、能力档案和历史时间线，颜色使用主题 token。

`atlas.css` 是四种主界面统一几何的唯一位置，按 data-theme-layout=atlas 与 atlas-layout 应用导航、目标、画布、详情和手机位置；颜色来自主题 token。公共皮肤按 data-theme-base 或 data-color-scheme 定义，专属配色/装饰放成员自己的目录。不加入学习业务状态或数据写入。

`transition.css` 管理左向右主题遮罩、幕布降级、操作锁定层和固定选择器位置；行为在 ThemeProvider。`agent.css` 管理跨主题 AI 分屏、拖动柄、输入和手机全宽，使用公共 token 与 --agent-width，不写学习数据。
