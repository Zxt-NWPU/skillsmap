# scripts/dev

v0.12.3：live验收支持DeepSeek native搜索（复用key），搜索同时占1模型+1搜索额度，审计仅一条网络请求且恢复扣除双计数重叠；search-limit=0时硬拒绝且不宣告搜索就绪。实际付费测试仍需用户另行授权，不因SEARCH_PROVIDER/ALLOW配置自动许可。最新协议/未实测边界见[验收](../../docs/测试验收/DeepSeek原生搜索接入验收.md)。

`run_self_test.py`：loopback8000持久真实测试入口，正常加载DeepSeek/Tavily配置，只迁移固定独立self-test库；使用共享模型锁和搜索预算，worker开启，缺搜索key时明确未就绪。启动/注册不推理，已有待处理图任务可继续消费。`create_self_test_account.py`仅在身份匹配时创建并验空，凭据保留runtime且拒绝覆盖。用户操作指南见[个人真实测试](../../docs/部署运维/个人真实测试使用指南.md)。

`serve_live_acceptance.py`：负责人明确许可后的独立DeepSeek验收服务，loopback8002、新报告目录内SQLite0006、隔离worker，正常加载凭据但不输出。固定DeepSeek flash/Tavily basic，默认12/2次、20分钟；显式`--model-limit`/`--search-limit`覆盖，模型0表示获准取消本地次数上限，搜索0表示彻底禁止；`--session-minutes`限定1–120分钟。失败先计数、不自动传输重试；`--resume`必须传原上限并保留累计计数，拒绝未完成任务。审计只存模型、模式、token及耗时等安全元数据，响应头时间与完整读取时间分开；不存原文/内部推理/密钥。测试状态/停止接口仅本机；不读写日常库、不自任审核人。手工前端用`apps/web/scripts/serve-acceptance.mjs`，自动浏览器见`live-agent-reasoning.mjs`。后续收费调用需新的明确许可；见[手册](../../docs/测试验收/测试成员从零完整操作手册.md)。

`check_deepseek_window.py`：仅限用户确认后的2026-10-09北京时间12:00–14:00一次性验收，最多3次DeepSeek/1次Tavily basic；逐次时间/预算限制、独立新SQLite、worker关闭、不显示配置。--user-ready不是自行授权；原子启动标记禁止重复付费测试，缺搜索时明确记录未接通。


初始化、检查和本地开发辅助脚本。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

`check_model.py`：明确 `SKILLSMAP_MODEL_ENABLED=1` 后发送合成学习目标，检查真实合法模型候选及来源/复核状态，不读取账号数据库。配置见 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。返回目标骨架或契约失败退出非零，不把回退当模型成功。

`serve_self_report_api.py`：明确设置SKILLSMAP_TEST_DATABASE_URL（PostgreSQL且库名以_tests结尾）后启动独立schema的8001合成mock/双项范围服务器；关闭自动清理该schema。可选--stop-file只接受artifacts/reports下不存在的信号文件；勿对日常账号库运行。前端verify:self-reports及账号/高级回归支持SKILLSMAP_TEST_API=http://127.0.0.1:8001，见学习记录闭环验收。

generate_contract_types.py同时从Schema x-contract-version生成CONTRACT_VERSION；版本来源统一，导出调用方不再独立硬编码。

`serve_rule_practice_api.py` 在127.0.0.1:8095启动合成账号/图和临时SQLite，仅供浏览器规则练习验收；模型和搜索调用被禁止，不读取日常数据库。测试后 POST `/__test__/shutdown` 关闭并清理临时库。

check_live_clarification.py：必须显式SKILLSMAP_LIVE_CLARIFICATION_TEST=1，只允许一次GLM文本请求，禁止搜索；凭据由正常Settings加载，独立临时SQLite/显式迁移/自动清理，不访问日常学习内容。只有模型输出实际通过且无规则回退才退出0；运行报告不含原始响应、cookie、CSRF或配置。本次规则回退退出1是未通过，不要自动重试消耗额度。

`run_experience.py`：loopback8000独立持久离线API工厂；固定新体验库、直接Settings，mock worker、AI/搜索关闭，不读取私有配置或改日常库。`create_experience_account.py`：仅在严格匹配该服务时注册新空账号/再次登录验证，凭据放忽略的runtime；已有交付文件时拒绝覆盖。见[指南](../../docs/部署运维/空白账号体验与剩余任务.md)。

- `run_api_tests.py`：隔离合成API回归，`--fast-passwords`仅修改测试进程的合成账号哈希，空测试集拒绝通过。
