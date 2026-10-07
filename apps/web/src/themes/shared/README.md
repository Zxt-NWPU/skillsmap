# 主题公共样式

`surfaces.css` 管理主题选择器、工具提示、深色表面与基础节点皮肤；`refinements.css` 保留已有交互动效；`journey.css` 管理路线、能力档案和历史时间线，颜色使用主题 token。

`atlas.css` 是四种主界面统一几何的唯一位置，按 data-theme-layout=atlas 与 atlas-layout 应用导航、目标、画布、详情和手机位置；颜色来自主题 token。公共皮肤按 data-theme-base 或 data-color-scheme 定义，专属配色/装饰放成员自己的目录。不加入学习业务状态或数据写入。

`transition.css` 管理左向右主题遮罩、幕布降级、操作锁定层和固定选择器位置；行为在 ThemeProvider。`agent.css` 管理跨主题 AI 分屏、拖动柄、输入和手机全宽，使用公共 token 与 --agent-width，不写学习数据。

`controls.css` 最后加载，管理四主题嵌套控件、知识关系卡片、详情答疑入口、弹窗候选行、导出/合并说明、自查反馈、原生选择框、状态提醒和高级账号输入。关系卡片的分组标题、底色、标题、说明、箭头及悬停/键盘焦点分别使用主题 token，不能只覆盖父面板；悬停和焦点时说明文字加深，保留浅绿主题的可读性。颜色从主题 token 读取；`--theme-positive`、`--theme-warning`、`--theme-danger` 提供可读的状态色，未定义时回退到主题强调色。浅绿定义 `--theme-control-text` 作为按钮文字色，避免强调色在半透明浅色按钮上的对比度不足。

v0.11.9：agent.css的发送者span样式只作用直接子元素，避免覆盖公式/高亮；AI正文的跨主题样式由features/tutor/markdown-answer.css按需加载，仍使用共享主题token。
