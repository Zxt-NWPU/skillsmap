# scripts/release

版本打包与发布辅助脚本。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

database_backup.py：私有逻辑快照/新SQLite恢复，禁止覆盖，含个人数据不可发布。check_delivery.py：固定离线检查与可选拦截浏览器回归，不启用真实模型、安装或部署。见[运维步骤](../../docs/部署运维/请求控制与备份演练.md)。

check_delivery.py --postgres显式要求本机专用_tests数据库，固定执行*api.py及B适配，不选真实模型用例。私有快照PG一致读和新SQLite恢复在专用合成库已验收；不提供PG原生恢复。
