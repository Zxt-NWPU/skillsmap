# apps/api/src/skillsmap/repositories

数据读写接口与实现，避免算法直接操作生产数据库。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

Database.read用于进度订阅，SQLite采用普通读事务，避免频繁读取取得写保留锁。业务写事务仍BEGIN IMMEDIATE；不改变现有幂等/拥有者/版本检查。
