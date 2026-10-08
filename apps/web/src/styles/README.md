# apps/web/src/styles

设计变量、全局样式、主题与减少动效设置。

目录与命名规则以 [项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md) 为准。

base.css 保存通用结构；server-workspace.css 保存账号工作台基础布局。主题专属文件统一迁入 [src/themes](../themes/README.md)，禁止在此新增主题皮肤。

原 water-theme、refinements、themes、game-atlas 内容分别保留在 themes/water、themes/shared、themes/game，业务与存储保持兼容。

server-workspace.css为高级管理JobOutcome设独立地图叠层，避免React Flow遮挡停止按钮；主工作台布局不变。
