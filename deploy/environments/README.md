# deploy/environments

开发、测试、生产的非敏感配置模板，实际凭据放环境变量或部署平台。

- `railway.env.example`：正式 DeepSeek、HTTPS 来源、单实例 SQLite 持久路径。
- `cloudflare.env.example`：Pages Function 后端地址与独立代理 Secret。
- 操作见 [Cloudflare 与 Railway 部署](../../docs/部署运维/Cloudflare与Railway部署.md)。

模板密钥留空，在平台填写；不复制本地 `.env`，不使用 `VITE_*` 保存秘密。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。
