# apps/web/src/features/skill-map

领域树切换、多尺度画布、节点关系、布局、展开动效及路线展示。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前已实现技能图内部模型与模拟样例、SkillNode、LuminousEdge、WaterSurface；其他业务域仍待接入真实接口。

v0.6：ThemeBackdrop 提供三主题背景；organic-layout 根据关系为游戏/星空生成错落环绕坐标，层级视图保留。SkillNode 保留原版菱形/圆形外框，图标、状态、事件和回调仍来自业务层。
