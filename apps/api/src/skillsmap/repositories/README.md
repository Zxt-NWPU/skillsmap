# apps/api/src/skillsmap/repositories

共享0.2.36：写事务收集Goal/Patch/GraphVersion及已产生结果的Job变动，结束前核对新练习内容依据，CAS同事务保存撤销。未提交批次不失效；read事务不写入。已返回的Agent对话投影同步到最终版本，原消息内容保持。详细边界见ADR0047；原始SQL绕过服务不在此协议内。

数据读写接口与实现，避免算法直接操作生产数据库。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

Database.read用于进度订阅，SQLite采用普通读事务，避免频繁读取取得写保留锁。业务写事务仍BEGIN IMMEDIATE；不改变现有幂等/拥有者/版本检查。
