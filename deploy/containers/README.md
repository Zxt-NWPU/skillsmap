# deploy/containers

仓库根目录的 [Dockerfile](../../Dockerfile) 是 Railway 自动识别的后端镜像入口：只复制运行代码、公共契约、算法配置和提示词，不包含本地配置或用户数据。

仓库根目录构建：`docker build -t skillsmap-api .`。
`api.Dockerfile` 保留为旧路径兼容入口，与根 Dockerfile 内容一致，CI 检查两者不得漂移。
默认 `railway_start.py` 校验生产变量和挂载卷、持独占锁、备份升级 SQLite，再启动单进程 API。
`--backup-only` 在线备份后退出；`--restore-backup /data/backups/文件.db` 需要停服，恢复后退出。

原 `compose.yaml` 为本地 PostgreSQL 开发配置，不是本轮云部署入口。
控制台、密钥和验收见 [部署说明](../../docs/部署运维/Cloudflare与Railway部署.md)。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。
