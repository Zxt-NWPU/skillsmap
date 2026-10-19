# 主题系统

主题代码唯一存放在 `apps/web/src/themes/`。正式接入规范见 [主题开发与接入规范](../../../../docs/前端设计/主题开发与接入规范.md)。

```text
themes/
  registry.ts             自动发现一级子目录的 theme.ts，校验并排序
  theme-types.ts          ThemeDefinition 类型
  index.css               内置基础样式的固定加载顺序
  game/                   游戏天赋图：theme.ts、tokens.css、atlas.css
  water/                  浅绿水面：theme.ts、tokens.css、styles.css
  galaxy/                 知识星空：theme.ts、tokens.css
  cosmos/                 成员粒子星系：配置、配色、按需渲染和降级
  lumen/                  光迹知识剧场：知识光场、圆形节点和展示视觉
  shared/                 atlas 公共外壳、通用表面、页面、切换和分屏
  templates/              生成器模板，不参与运行时注册
  <theme-id>/             成员新增主题：theme.ts、tokens.css、styles.css、README.md
```

在 `apps/web/` 执行：

```powershell
npm run theme:add -- aurora "极光" galaxy
npm run build
npm run verify:journey
npm run verify:themes
```

修改生成的配色与描述后即可使用，**不用修改 App.tsx、ThemeProvider.tsx、选择器或 main.tsx**。目录名与 `id` 必须相同，采用唯一的英文小写 kebab-case；生成器拒绝覆盖已有目录。`base` 决定皮肤、节点及背景；`layout` 决定外壳。五种内置主题及生成器统一使用 atlas，公共位置在 shared/atlas.css；workbench 为旧兼容能力，不作为新主题默认稿。

新增主题的 CSS 必须使用 `:root[data-theme="<theme-id>"]` 作用域；只覆盖视觉变量和展示，不改学习数据、事件、API、节点 ID、关系类型或持久化键。公共几何用 data-theme-layout，公共皮肤用 data-theme-base 或 data-color-scheme，避免为每个主题在业务层加条件。全新布局/背景需要扩展公共展示能力并另记 ADR，不承诺只靠配色实现任意布局。

可选能力 backdrop（stars/water/particle-galaxy/knowledge-field）与 nodeIcons（game/glyph）可覆盖基础默认展示。cosmos 继承 game，采用成员的真实粒子背景；lumen继承game并使用knowledge-field。新主题可复用已有能力。公共 transition/agent 样式统一选择器位置、锁定过渡与分屏尺寸，专属主题不要改写锁定和宽度规则。

v0.9 layout（atlas/workbench）由 resolveThemeLayout 解析。旧配置缺省兼容 game=atlas、water/galaxy=workbench，新主题显式写 atlas。所有 atlas 主题的免登录图坐标/视口单独保存为 UI 偏好，新版浅绿不覆盖原业务记录中的旧视口及坐标。

素材随构建放 `<theme-id>/assets/`，保留 README 和来源/作者/许可证/修改说明。已有下载图标仍在 `public/game-icons/` 共享，不复制许可证或素材。不要提交私人素材、运行截图和临时验证主题。

2026-10-18新增第五主题[光迹 · 知识剧场](lumen/README.md)，默认game和其他主题保留；当前本地供用户审看。专属验证入口为`npm run verify:lumen-showcase`，能力决策见[ADR0051](../../../../docs/架构设计/decisions/0051-lumen-knowledge-field-theme.md)。
