# apps/web/src/styles

设计变量、全局样式、主题与减少动效设置。

目录与命名规则以 [项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md) 为准。

base.css、water-theme.css、refinements.css 依次加载，提供响应式浅绿水面与动效降级。

v0.6：themes.css 覆盖三种配色，game-atlas.css 提供游戏原型布局。water-theme 类暂为公共布局兼容类，根 data-theme 和 game/water/galaxy-theme 类决定实际主题。原水面及 refinements 样式保留。
