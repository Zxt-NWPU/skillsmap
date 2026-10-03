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
  shared/                 通用表面、兼容样式、三个工作台页面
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

修改生成的配色与描述后即可使用，**不用修改 App.tsx、ThemeProvider.tsx、选择器或 main.tsx**。目录名与 `id` 必须相同，采用唯一的英文小写 kebab-case；生成器拒绝覆盖已有目录。`base` 决定继承布局、节点图标及背景：game 为天赋图，water 为浅色水面工作台，galaxy 为深色星空工作台。

新增主题的 CSS 必须使用 `:root[data-theme="<theme-id>"]` 作用域；只覆盖视觉变量和展示，不改学习数据、事件、API、节点 ID、关系类型或持久化键。公共样式用 `data-theme-base` 或 `data-color-scheme`，避免为每个主题在业务层加条件。当前复用三个基础布局；全新布局/背景需要扩展基础展示能力并另记 ADR，不承诺只靠配色文件实现任意布局。

素材随构建放 `<theme-id>/assets/`，保留 README 和来源/作者/许可证/修改说明。已有下载图标仍在 `public/game-icons/` 共享，不复制许可证或素材。不要提交私人素材、运行截图和临时验证主题。
