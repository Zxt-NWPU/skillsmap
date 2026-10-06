# PostgreSQL 与本地模型联调验收

2026-10-06，当前工作区 v0.11.2 / 契约 v0.2.6；尚未提交、推送。本轮延续图任务恢复阶段，补真实 PostgreSQL 与本地模型验收，没有更改 B 算法或开放 pending 发布。

## 环境恢复

已启动 Docker Desktop 和 Ollama，复用 `skillsmap-stage-one-postgres` 容器及原持久化目录；PostgreSQL 18.6、Ollama 0.20.0。没有新下载权重或删除容器/数据。

回归与模型调用使用专用 `skillsmap_tests` 库，每类测试迁移唯一 `test_<UUID>` schema，结束只清理自己的 schema。浏览器另启隔离 API 8001，测试完成已关闭并清理；未更改 Vite 的日常 8000 代理配置。原账号库恢复为 PostgreSQL，启动前显式升级到迁移 head，原用户/目标/图版本/学习事件/任务数量保持一致。没有把测试账号导入原库，没有改写本机配置文件。

日常网页为 `http://127.0.0.1:5173/`，原账号 API 为 `http://127.0.0.1:8000/`，健康检查返回 postgresql。当前日常后端维持 mock 模式，页面须继续标模拟；Ollama 的真实调用是在显式启用的独立测试中完成，不把本机启动状态冒充页面已经使用真实模型。

本机未配置 GLM/Tavily 密钥，本轮云模型/搜索调用均为 0。固定 GLM/Tavily 真实联合联调仍未完成，不能把 Ollama 验收替代它。

## 已执行检查

| 检查 | 实际结果与边界 |
|---|---|
| PostgreSQL 常规联调 | 38 项通过：12 业务、12 目标交流、7 图任务恢复、7 B 接入。初次发现共39项，其中真实模型1项跳过；跳过不计通过 |
| Gemma 3 4B 图候选 | 单独启用 `test_live_model.py`，1 项通过。真实 HTTP→队列→本地模型→PostgreSQL；2次模型调用、1份合法草稿、JSON schema启用，候选pending且禁止接受；0搜索/云调用 |
| Gemma 3 4B 目标澄清恢复 | 单独启用 `test_live_goal_model.py`，1项预算/草稿/用户确认边界测试通过。实际模型1次、8秒、0重试，触发ModelTransportError后保留规则结果；不是模型澄清成功或自然语言抽取质量通过 |
| 浏览器目标交流 | 6组真实HTTP/PostgreSQL通过：草稿/旧版本拒绝/刷新恢复/丢响应同键重试/确认稿修改/四主题与手机/显式确认。规则澄清、mock候选 |
| 浏览器账号工作台 | 12组真实HTTP/PostgreSQL通过：隔离、候选审阅、事件幂等、未接测评拦截、四主题地图/路线/能力/历史、视图恢复、否决/扩展/回退/手动补充/边界、退出/手机。图生成与审核为mock，不能算真实知识发布 |
| API单元/独立SQLite回归 | 73项通过；图任务用例提为可复用Cases，SQLite与PG均调用相同业务断言 |
| 契约 | 8项通过；生成类型检查通过，无新增协议或数据库迁移文件 |

PostgreSQL常规回归结束后，测试schema残留为0，原账号库五类记录数量与测试前一致；真实模型及浏览器使用其他独立schema，结束也只清理自己生成的schema。原库启动迁移记录单独保存，未删除已有数据。运行结果保存在忽略的 `artifacts/reports/postgres-acceptance-20261006/`；浏览器报告与截图仍在 `artifacts/reports/web-prototype/`。

## 可复现方式

设置专用 `SKILLSMAP_TEST_DATABASE_URL`，保持正常账号连接配置独立，再运行：

```powershell
python -m unittest discover -s tests/integration -v
```

默认跳过两类真实模型用例（图生成、目标澄清）；需要真实调用时显式设 `SKILLSMAP_LIVE_MODEL_TEST=1`，参照 [本地模型配置](../部署运维/模型接入与本地测试.md) 设置 Gemma/Ollama，并分别执行两个测试文件。图任务本轮预算2次、无传输重试；目标澄清强制1次/8秒/0重试，不通过提高超时掩盖恢复结果。

```powershell
python -m unittest discover -s tests/integration -p test_live_model.py -v
python -m unittest discover -s tests/integration -p test_live_goal_model.py -v
# apps/web工作目录；8001必须是独立且已迁移的测试API
$env:SKILLSMAP_TEST_API='http://127.0.0.1:8001'
node tests/account-atlas.mjs
$env:SKILLSMAP_GOAL_TEST_API='http://127.0.0.1:8001'
node tests/goal-conversation.mjs
```

账号工作台新增可选测试API转发，真实响应保留；丢响应用例仍访问相同测试API，不回退到日常8000。仅接受本机HTTP目标，不需要修改日常代理或泄露数据库连接字符串。

## 下一步

1. A+B先明确不完整字段提案、原句依据与累积协议，再接自动目标草稿更新。现有结构化草稿可多轮保存，不等于自由文本已自动累积。
2. 配置本机 GLM/Tavily 密钥后，进行受限的一次真实联合验收，并记录限流/超时/取消。当前无配置，不要求用其他来源的密钥代替。
3. 补独立来源/语义复核身份、证据和接受事务，完成真实候选到正式图；pending不能直接改passed。
4. B先修已确认的先修闭包/资源账本/实验BKT差错，A随后接正式路线、资源、自查/帮助记录与范围账本。

本轮通过的是工程恢复与指定用例，不是开放领域知识准确性、专家复核、共享部署或学习效果结论。
