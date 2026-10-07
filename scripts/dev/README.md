# scripts/dev

初始化、检查和本地开发辅助脚本。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前目录为结构骨架，README 不代表对应功能已实现。

`check_model.py`：明确 `SKILLSMAP_MODEL_ENABLED=1` 后发送合成学习目标，检查真实合法模型候选及来源/复核状态，不读取账号数据库。配置见 [模型说明](../../docs/部署运维/模型接入与本地测试.md)。返回目标骨架或契约失败退出非零，不把回退当模型成功。

`serve_self_report_api.py`：明确设置SKILLSMAP_TEST_DATABASE_URL（PostgreSQL且库名以_tests结尾）后启动独立schema的8001合成mock/双项范围服务器；关闭自动清理该schema。可选--stop-file只接受artifacts/reports下不存在的信号文件；勿对日常账号库运行。前端verify:self-reports及账号/高级回归支持SKILLSMAP_TEST_API=http://127.0.0.1:8001，见学习记录闭环验收。

generate_contract_types.py同时从Schema x-contract-version生成CONTRACT_VERSION；版本来源统一，导出调用方不再独立硬编码。

`serve_rule_practice_api.py` 在127.0.0.1:8095启动合成账号/图和临时SQLite，仅供浏览器规则练习验收；模型和搜索调用被禁止，不读取日常数据库。测试后 POST `/__test__/shutdown` 关闭并清理临时库。

check_live_clarification.py：必须显式SKILLSMAP_LIVE_CLARIFICATION_TEST=1，只允许一次GLM文本请求，禁止搜索；凭据由正常Settings加载，独立临时SQLite/显式迁移/自动清理，不访问日常学习内容。只有模型输出实际通过且无规则回退才退出0；运行报告不含原始响应、cookie、CSRF或配置。本次规则回退退出1是未通过，不要自动重试消耗额度。
