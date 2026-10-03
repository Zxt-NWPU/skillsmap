# apps/web/src/shared/components

通用按钮、弹窗、面板等基础组件。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前 Modal.tsx 提供焦点管理，HoverTooltip.tsx 提供折叠图标提示。

GameIcon：带来源的游戏徽章，只进行外观映射，不用于能力对齐。ThemeFrame：使用原生 Arwes 生成面板装饰裁剪，节点不用多边形外框。

SkillGlyph：统一浅绿、星空及粒子星系的节点/详情 Lucide 图标映射。仅负责展示，不判断能力或改变知识节点。
