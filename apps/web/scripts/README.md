# Web 开发脚本

`verify-pages.mjs`：构建前验证 API Function 与路由文件，构建后验证静态输出中的 Pages 配置，避免漏交代理文件后发布静态空壳；不连接后端或模型。

`serve-acceptance.mjs`：真实测试的手工前端，loopback5175代理独立8002（含脱敏审计接口），不启动后端、不改日常代理/数据库。须先由负责人获准并启动`serve_live_acceptance.py`；Ctrl+C关闭前端。详见[测试成员手册](../../../docs/测试验收/测试成员从零完整操作手册.md)。

`create-theme.mjs` 创建可自动注册的新主题目录。运行 `npm run theme:add -- <theme-id> "显示名" <game|water|galaxy>`，默认继承 game；参数采用 kebab-case，拒绝重写现有主题。

模板固定放 src/themes/templates，生成内容固定放 src/themes/<theme-id>；不是下载器，不写业务数据。
