# 主题公共样式

`surfaces.css` 管理主题选择器、工具提示、深色表面与基础节点皮肤；`refinements.css` 保留已有交互动效；`journey.css` 管理路线、能力档案和历史时间线，颜色使用主题 token。

公共选择器按 `data-theme-base` 或 `data-color-scheme` 定义兼容能力。专属配色/装饰放成员自己的主题目录。不要在此加入新的学习业务状态或数据写入。

`transition.css` 管理左向右主题遮罩、幕布降级、操作锁定层和固定选择器位置；行为在 ThemeProvider。`agent.css` 管理跨主题 AI 分屏、拖动柄、输入和手机全宽，使用公共 token 与 --agent-width，不写学习数据。
