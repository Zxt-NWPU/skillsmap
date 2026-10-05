# apps/api/src/skillsmap/integrations

算法适配、模型 API、搜索与资源提供方；内部资料库只预留边界。

目录与命名规则以 [项目结构与命名规范](../../../../../docs/开发协作/项目结构与命名规范.md) 为准。

- `algorithm_adapter.py`：明确选择 mock / member_b_offline / member_b_model / member_b_live；未配置或禁止演示时失败，不偷偷回退演示。
- `mock_algorithm.py`：既有确定性演示图，仅供显式模拟模式。
- `member_b_algorithm.py`：将授权业务快照交给 B 的目标澄清、图生成和修订纯函数，保留语义状态和方法版本。目标澄清暂仅有内部入口，HTTP 端点仍 planned。

默认 member_b_offline 无模型、网络或数据库操作；未配置 provider 时初始生成仅为 source_missing 目标骨架，扩展明确不可用。手动补充和回退产生重新校验的候选，不自动成为已核验知识。materials_resolver / review_resolver 是服务端依赖注入接口，不能读取浏览器自报的复核字段。

`model_runtime.py` 保留 A 的本地模型及 ContractJSONProvider。`ai_provider.py` 固定 GLM-4.7-Flash 文本/JSON、GLM-4.6V-Flash 识图及 Tavily basic 搜索，支持被忽略的本机配置；没有独立复核时仍 pending。详见 [免费接入说明](../../../../../docs/部署运维/免费多模态AI与基础搜索接入.md)。
