# apps/web/src/features/skill-map

领域树切换、多尺度画布、节点关系、布局、展开动效及路线展示。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

当前已实现技能图内部模型与模拟样例、SkillNode、LuminousEdge、WaterSurface；其他业务域仍待接入真实接口。

v0.6：ThemeBackdrop 提供三主题背景；organic-layout 根据关系为游戏/星空生成错落环绕坐标，层级视图保留。SkillNode 保留原版菱形/圆形外框，图标、状态、事件和回调仍来自业务层。

v0.7：展示能力根据主题配置 base 选择；地图连线、标签和遮罩从主题配置读取。正式主题文件统一位于 src/themes，新增主题不改变学习图。

v0.11.6：map-performance.ts定义显示策略，map-performance.css暂停装饰；visible-skills.ts只筛显示分支，完整图不截断；tree-layout.ts缓存层级坐标，organic/server布局索引关系。大图有界碰撞不承诺无重叠，React Flow视口裁剪配合完整列表/搜索。见[策略](../../../../../docs/前端设计/大图显示与性能策略.md)。
