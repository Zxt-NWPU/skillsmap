# apps/api/migrations/versions

当前唯一head为0009_private_wiki；只新增wiki_documents/wiki_revisions，降级禁止直接删除知识历史。历史迁移文件不追改，下方0005唯一head为当时记录。

0004_rule_practice只新增rule_practices表，保存独立练习；不重写既有目标、图或学习事件。

冻结的数据库版本迁移；已执行版本不得修改。

目录与命名规则以 [项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

0005_candidate_reviews兼容B练习0004与A旧复核0004，先验证已有表再补缺表，不修改原记录/签名，唯一head为0005。A旧脚本冻结于stash与私有handoff，B已发布0004未改变。异常结构拒绝，降级删除历史需另行审阅。见ADR0024；新PG与日常升级仍待验收。
