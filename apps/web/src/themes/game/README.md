# 游戏天赋图

`theme.ts` 定义稳定身份 game 与地图连线配色；`tokens.css` 定义森林绿/浅金配色；`atlas.css` 保留游戏节点字体。批准的原型布局与手机位置已迁至 shared/atlas.css，由四种主题复用；原版菱形/圆形节点表面在 shared/surfaces.css。

下载的 Game Icons 在 public/game-icons，共享来源及 CC BY 3.0 标注保持有效。面板框使用 Arwes 原生工具，工具提示使用 Radix；节点外框未替换成多边形。

2026-10-17 展示待审版：`FocusBackdrop.tsx` 按实际节点图标和相机坐标定位完整背景；`showcase.css` 在共用样式之后加载，仅覆盖 `data-theme="game"`。新增的装饰在节能、减少动态与后台状态下停用。验收入口为 `npm run verify:game-showcase`。设计说明见 [游戏展示主题设计](../../../../../docs/前端设计/游戏展示主题设计.md)。

续修将坐标订阅抽到 `features/skill-map/useMapAnchor.ts`，游戏组件仅绘制徽记。四主题共用点击居中和可见区域避让，星空／粒子星系也跟随焦点；验收入口 `npm run verify:node-focus`。键盘焦点保留图标外圈，取消按钮大矩形框。
