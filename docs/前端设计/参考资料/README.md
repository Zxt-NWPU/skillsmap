# 前端组件与原型参考

整理日期：2026-10-03。供 SkillsMap 前端选型、原型设计和交互实现使用。

本目录集中保存官方文档、仓库和交互示例链接及适用分析。参考链接本身不代表组件已经引入。当前已在 `apps/web/` 采用 React Flow、Radix Tooltip、Arwes 原生 frames/tools 和 Game Icons 素材，并记录来源与许可；详见 [游戏主题与多主题实现](../游戏主题与多主题实现.md)。依赖按包管理器维护，不把整个组件仓库复制到资料目录。

## 资料索引

- [开源组件选型](开源组件选型.md)：React Flow、G6、Beautiful Skill Tree、react-d3-tree、roadmap.sh。
- [交互示例与原型参考](交互示例与原型参考.md)：缩放层级、主题容器、动效、自动布局和展开收起。
- [前端原型制作路线](前端原型制作路线.md)：原型范围、页面状态与试验顺序。

- [星空地图与图谱视觉参考](星空地图与图谱视觉参考.md)：50 个知识星空、空间地图、图谱与光效组件入口，附 SkillsMap 适配建议。
- [游戏风格技能树与地图参考](游戏风格技能树与地图参考.md)：27 个游戏技能树、星座与科幻地图、截图资料及组件入口，附访问限制与迁移建议。
- [星球节点与轨道动效参考](星球节点与轨道动效参考.md)：球面纹理、自转、椭圆卫星轨道及减少动效的官方资料与当前实现。
- [Vibe公开样本与展示主题研究](Vibe公开样本与展示主题研究.md)：20条公开样本、可查证的动效设计资料、已安装技能与新主题转化。

## 建议先看

1. [React Flow Contextual Zoom](https://reactflow.dev/examples/interaction/contextual-zoom)：按缩放级别显示不同内容。
2. [G6 官方示例库](https://g6.antv.antgroup.com/examples)：比较层状、径向、环形和脑图布局。
3. [Beautiful Skill Tree](https://github.com/andrico1234/beautiful-skill-tree)：游戏技能树视觉和状态参考。

React Flow 核心库为 MIT，但部分官方示例属于 Pro。Beautiful Skill Tree 仓库标注 GPL-3.0。授权区别与访问状态见各资料文件，实际引入时按选定版本重新核对。

需求以 [项目需求与设计基线](../../设计阶段/SkillsMap产品设计理念.md) 为准，资料中的参考功能不自动扩大首版范围。路径规则见 [项目结构与命名规范](../../开发协作/项目结构与命名规范.md)。
