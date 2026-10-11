# deploy/local

当前本地模型与搜索路径只支持 `workbuddy/deepseek-v4.1-flash`，通过本机127.0.0.1代理；provider配置必须为`workbuddy`，不支持GLM、官方DeepSeek、Tavily、`auto`或通用直连端点。文本、JSON、识图与普通搜索均经过代理；独立模型审核未配置，人工复核和旧历史报告保持原样。操作细节见[WorkBuddy反向代理接入与搜索实测](../../docs/部署运维/WorkBuddy反向代理接入与搜索实测.md)。

本地服务启动和环境模板。以下日期段落记录较早部署，现为历史材料，不是当前运行指引。

## 历史部署记录

2026-10-09：本地SQLite已备份并由0002升级0007，API8000启动；新增upgrade-with-backup.py（只操作workspace SQLite）及configure-human-review.py（只授权指定已存在账号）。GLM/Tavily密钥保持不变，新增独立私有审核签名密钥；审核账号仍空。后文0004部署说明为历史。

本地服务启动和环境模板。

v0.12.3原生搜索：SEARCH_PROVIDER默认auto，DeepSeek模式复用已允许的DeepSeek key使用native，无需Tavily key；GLM仍Tavily basic。仅需重启后端并刷新，真实账户权限尚未请求验证，搜索按额外model token计费，见[ADR0030](../../docs/架构设计/decisions/0030-deepseek-native-search.md)。下方缺Tavily为此前模式记录。

2026-10-09个人真实体验：`start-self-test.ps1`启动8000独立持久self-test库、DeepSeek live与worker；前端仍5173。原offline体验库和日常库保留，不自动导入。Tavily key缺失时搜索不就绪，补齐并重启后开启；正常共享额度和模型锁保留。见[使用指南](../../docs/部署运维/个人真实测试使用指南.md)，不能把不同模式的相同端口混同。

正常启动遵循用户配置，并显式迁移数据库；只联调答疑时可暂停后台图任务，避免自动搜索：

```powershell
powershell -NoProfile -File deploy/local/start-api.ps1
powershell -NoProfile -File deploy/local/start-api.ps1 -NoWorker
```

`-NoWorker`只覆盖本次进程环境，退出恢复原值，不修改配置。暂停时入队图任务不会消费，目标草稿保存/确认和答疑仍可使用。v0.11.8的答疑搜索勾选只用于当前发送尝试，失败/停止后的手动重试需重新勾选；正常图任务仍独立使用basic搜索。见[验收](../../docs/测试验收/云模型接入与搜索额度验收.md)。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

## 历史模型配置（2026-10-07，已停用）

以下GLM与Tavily型号/配置只解释旧验收记录，不能作为本机当前服务的配置或连接方式。

- 文本答疑、目标澄清、图谱生成与扩展：`glm-4.5-air`。
- 图片识别：`glm-4.6v`；识图后讲解仍使用 `glm-4.5-air`。
- 联网检索：Tavily `basic`，无自动升级或其他模型回退。

型号统一位于 `apps/api/src/skillsmap/integrations/ai_provider.py`，状态接口和作业记录读取同一常量，后端重启生效。前端请求不能指定型号。共享契约0.2.12兼容旧型号回复。

两款当前GLM型号都是付费API。赠送资源包的适用范围、余额、有效期以及实际扣费以平台为准，项目不会读取或保证平台剩余额度。保持本地 `deploy/local/.env` 的API密钥，禁止提交；其他开发者应在自己的机器配置密钥或通过私下安全方式共享，仓库仅包含空值 `.env.example`。

本次部署包含0004（规则练习表）；启动脚本会执行`upgrade head`。新增迁移已在临时SQLite验证，原用户/目标/事件记录保留；本轮没有升级日常库或验收PostgreSQL新迁移。验收结果见[云模型切换与无搜索联测](../../docs/测试验收/GLM模型切换与无搜索联测验收.md)。

## 独立空白账号体验（v0.12.1）

`powershell -NoProfile -File deploy/local/start-experience.ps1`启动固定新SQLite体验库与mock worker，不读取私有配置、不调用模型/搜索、不迁移原日常库。入口`http://127.0.0.1:5173/?start=account`。创建与只读验空脚本不预置目标或学习记录；凭据仅保存在忽略的runtime。见[完整操作及真实缺口](../../docs/部署运维/空白账号体验与剩余任务.md)。

Agent与云图有界推理配置：AGENT_MAX_ROUNDS/GRAPH_MAX_ATTEMPTS默认4（2–6），AI_REASONING_EFFORT默认high，AI_REASONING_TIMEOUT_SECONDS默认90（10–180）。变量均加SKILLSMAP_前缀；只影响显式获准发起的规划/图任务，不自动调用。上限增大可能增加费用和等待时间，见ADR0029。
