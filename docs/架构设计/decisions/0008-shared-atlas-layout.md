# ADR 0008：天赋图布局与主题皮肤分离

- 日期：2026-10-04
- 状态：已采用，Web v0.9.0
- 接续：[ADR 0007](0007-cosmos-theme-and-agent-split.md)

## 背景

用户要求浅绿水面和知识星空的布局与游戏主题一致。原实现通过 base=game 同时选择外壳、节点和背景；直接将两种皮肤改成 game 会丢失水面、圆形节点，并改变旧浅绿视图的存储行为。

## 决策

ThemeDefinition 新增可选 layout=atlas/workbench。base 保留皮肤语义，layout 负责页面几何；注册器校验未知布局，ThemeProvider 提供 data-theme-layout。未指定布局时兼容旧规则，game 默认 atlas，其他基础默认 workbench；内置浅绿/知识星空显式设为 atlas，生成器也显式创建 atlas。

将批准的天赋图布局提取到 themes/shared/atlas.css，按 data-theme-layout 和 atlas-layout 作用域应用。GameChrome 被四种内置主题共同复用，名称与历史 CSS 类保留以减少调用改动。公共颜色来自主题 token，游戏节点字体仍在 game/atlas.css。桌面导航独立居中，避免品牌字体改变导航位置。JourneyViews、详情和 AI 分屏使用相同几何；glyph 详情主图与游戏徽章占相同空间。

atlas 地图统一采用已有错落布局，保留层级视图；这是展示坐标，不是算法创新。所有 atlas 主题的免登录坐标和视口写入 skillsmap.ui.map-views.v1，按主题/目标分开保存。浅绿旧业务中的 position、viewport、water-v1 标记原样保留，不迁移、不清空、不用于覆盖新版地图；首次进入新版浅绿显示图时自动适配，可重新调整。显式 workbench 的旧兼容逻辑保留。

## 验证与影响

verify:ui 替换不再出现在主界面的旧侧栏动画检查，改为四主题地图/搜索/详情、三页面、AI 分屏和手机的几何比较，以及旧浅绿数据保护、缩放保存、皮肤和减少动效检查。既有学习、主题、账号、接入测试继续运行。验证只使用合成数据。

不改变业务协议、节点身份、学习证据、撤回和账号 API；默认游戏、原主题、web_B 及 temp 原型均保留。账号空间保持其已有统一服务器布局，此次不改账号外壳。对话/生成仍为模拟，跨浏览器和真机性能待测。
