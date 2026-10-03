# 浅绿水面

`theme.ts` 保留 water 浅绿皮肤并显式 layout=atlas；`tokens.css` 提供配色，`styles.css` 保存水面/圆形节点及旧兼容样式。主界面几何来自 shared/atlas.css，背景 Canvas 为 features/skill-map/WaterSurface.tsx。

新版地图位置与缩放单独保存为 UI 偏好；旧业务 position、viewport、water-v1 标记保留，不作为新版显示坐标。切换和拖动不改写学习记录。

water-theme 仍是历史公共兼容类。实际皮肤由 data-theme/base/color-scheme 决定，布局由 data-theme-layout 和 atlas-layout 决定。
