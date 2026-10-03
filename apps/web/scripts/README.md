# Web 开发脚本

`create-theme.mjs` 创建可自动注册的新主题目录。运行 `npm run theme:add -- <theme-id> "显示名" <game|water|galaxy>`，默认继承 game；参数采用 kebab-case，拒绝重写现有主题。

模板固定放 src/themes/templates，生成内容固定放 src/themes/<theme-id>；不是下载器，不写业务数据。
