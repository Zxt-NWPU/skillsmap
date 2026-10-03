# apps/web/src/app

应用入口、路由、全局提供方与页面布局；具体业务逻辑放 features。

目录与命名规则以 [项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前 App.tsx 实现工作台页面和模拟业务流程；后续按 features 拆分。

v0.6：GameChrome 沿用批准的游戏原型外壳并接收 App 业务回调；ThemeProvider 管理 game/water/galaxy 和偏好保存。主默认游戏版，账号空间复用同一个 ThemeProvider。

v0.7：ThemeProvider 使用 themes/registry 的自动发现配置；GameChrome 根据基础皮肤复用，不按新增主题 ID 写分支。路线/能力/历史共用 learner/JourneyViews。
