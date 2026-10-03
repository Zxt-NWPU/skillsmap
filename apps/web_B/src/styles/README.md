# apps/web_B/src/styles

`tokens.css` 定义颜色、字体栈、圆角、阴影和动效时长；`app.css` 维护沉浸地图、语义节点、功能面板、弹窗、响应式布局及减少动效样式。

字体使用本机字体与系统回退，不依赖网络字体。装饰性星系由 `features/skill-map/GalaxyCanvas.tsx` 渲染，学习状态与关系还应通过文字、图标和不同线形表达。设计记录见 [Design DNA](../../../../docs/前端设计/skillsmap-design-dna.json)，变更 tokens 时同步其对应值。

目录与命名规则以 [项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md) 为准。
