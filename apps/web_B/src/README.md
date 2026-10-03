# apps/web_B/src

前端原型源代码。`main.tsx` 挂载 React 应用并引入全局样式，`app/App.tsx` 组织页面和交互面板；`features/skill-map/` 维护独立的本地演示状态与粒子渲染；`styles/` 提供 tokens 和响应式布局。

当前数据由 `data/fixtures/skillsmap-demo.json` 初始化，本机档案保存在浏览器存储。这里没有账号接口、模型密钥或业务后端调用。演示模型不是跨工程契约。

目录与命名规则以 [项目结构与命名规范](../../../docs/开发协作/项目结构与命名规范.md) 为准。
