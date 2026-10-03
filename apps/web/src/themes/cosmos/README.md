# 粒子星系

从成员提交 04026e9 的 apps/web_B 移入实际 GalaxyCanvas 粒子渲染、冷色 token 与信标节点视觉。原独立应用继续保留；本主题复用主应用业务、账号、学习记录及三个工作台页面，不复制 web_B 的另一套存储。

ParticleGalaxy.tsx 保留成员程序化几何、GLSL、后台暂停、减少动效、WebGL 上下文丢失及静态 Canvas 降级；适配主应用按需加载。原始来源及参考见 [星系技能地图原型说明](../../../../../docs/前端设计/星系技能地图原型说明.md)。代码来自本仓库成员，无新增外部品牌素材。Three.js 0.186.1 MIT 原始许可保存在 public/licenses/three-MIT.txt，署名页已同步。

theme.ts 使用 game 基础固定导航/地图/详情位置，backdrop 指定粒子星系，nodeIcons 使用线性图标。tokens.css 和 styles.css 只提供视觉，不修改业务图。
