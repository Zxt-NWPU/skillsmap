# 默认联网与 DeepSeek 午间验收

2026-10-09；Web v0.12.1工作区；契约0.2.14/数据库0006保持。

## 用户确认与范围

用户要求搜索默认开启，询问 `SKILLSMAP_RUN_WORKER`，并要求操作完成后在当天北京时间12:00–14:00简单测试。12:05前已明确确认“配置已完成，按上述上限测试”：最多3次DeepSeek请求、1次Tavily basic搜索，失败停止、不自动重试、不扩大额度。

只通过 `Settings.environment()` 正常加载配置，不打开或显示真实 `.env`、私有运行配置、key、授权头或模型原始回复。预检0请求：DeepSeek/provider/许可/worker/图搜索有效，但Tavily key未检测到；不能把搜索开关开启当作搜索服务就绪。

## 界面结果

- 搜索服务和真实模型就绪时，联网默认勾选。成功、失败、停止、切换节点/会话保留本次页面会话的选择；用户关闭后不会被下一次发送重新打开。刷新页面恢复默认，无新增本地存储或API协议。
- 没有搜索服务或真实模型不可用时，不显示有效勾选、不发搜索请求；配置恢复时保留用户当前选择。没有自动重试、定时搜索或每节点查询。
- 联网按钮按四主题变量显示开启状态；DeepSeek就绪时对话栏显示DeepSeek，悬停显示实际模型标识。回复继续使用现有Markdown/GFM/代码/公式渲染。
- `GRAPH_SEARCH_ENABLED` 控制普通图入口的资料检索；Agent父轮的 `use_search` 是对话检索开关，子图任务仍禁用重复搜索。当前未新增搜索材料向子图任务的传递协议。

## 已完成的离线检查

- `npm run build`：通过。
- `npm run verify:ai`：8组通过，覆盖默认开启、失败/停止/切换保持选择、手动关闭、无隐式学习写入。
- `npm run verify:agent`：8组通过，覆盖四主题、DeepSeek合成状态、默认联网、原对话/待审卡/隔离/禁止未授权发送。
- `python -m unittest discover -s apps/api/tests -p test_deepseek_window.py -v`：4项通过，覆盖北京时间边界、模型/搜索总上限、未知端点/模型拒绝、失败计数及不重试。
- 首次浏览器检查受沙箱loopback网络限制，获准本机访问后重跑通过；不是实际云模型调用。界面报告在 `artifacts/reports/ai-default-search-1791518573977/` 与 `artifacts/reports/agent-workspace-20261009/`。

## 真实检查执行规则与结果位置

`scripts/dev/check_deepseek_window.py` 仅在取得上述人类确认后使用 `--user-ready`；标志本身不是授权。脚本每个外部请求重新检查时间和累计预算，写入发出次数后才调用运输层，发生错误立即停止。`attempt-started.json` 原子标记保证此轮只启动一次；失败不重试，预算不是成功请求数。

新测试库位于 `artifacts/reports/deepseek-window-20261009/isolated-test.sqlite`；显式连接迁移只指向这个新文件，worker关闭，不访问日常库/现有交付账号。应用配置里worker为true也不能驱动该测试消费旧任务。

2026-10-09 **12:09:45–12:10:09** 实际执行3次DeepSeek、0次Tavily，三项均HTTP200：

| 项目 | 实际结果 |
|---|---|
| 短Markdown答疑 | 文字成功，含Markdown；该次用量218输入/382输出token |
| B字段提案 | 实际模型回复、无规则回退；8项字段提案，状态7项suggested/1项needs_clarification/1项explicit，3个追问 |
| 持久Agent答疑 | 无搜索回答成功，运行计数model_calls=1/search_calls=0；回复只读恢复一致 |
| 业务写入 | 未确认草稿，正式目标/学习事件均0，日常库与交付空白账号保持 |
| 联网 | 未配置Tavily key，未发送搜索；`search_check_passed=false`，整体验收`passed=false`，模型部分`model_checks_passed=true` |

字段提案不等于完整可确认GoalSpec，空草稿尚未采纳，所以`ready_to_confirm=false/has_suggestion=false`不是这次模型失败证据。未做用户逐字段采纳或真实图候选生成，不能宣称目标到图的真实AI全链路通过。其他两次请求token用量未汇总，不能用文字单次用量冒充总成本。结果以同目录 `results.json` 为准，未保存原始模型回复、密钥或授权头到公开报告。脚本退出1准确表示联网部分未通过，不是假装全面成功。

用户在测试前询问能否使用DeepSeek搜索。核查当前[Claude Code官方接入说明](https://api-docs.deepseek.com/zh-cn/quick_start/agent_integrations/claude_code/)确认Anthropic兼容入口支持原生Web Search，并产生额外模型token费用；[Responses兼容说明](https://api-docs.deepseek.com/zh-cn/guides/responses_api/)明确其web_search内置工具被忽略，不能跨协议直接套用。SkillsMap目前普通聊天/JSON计划与Tavily适配未实现这条搜索路径；另建适配、计数/来源/超时/取消并经过有限真实验收前，不宣传已经可用。此轮没有切换搜索接口或额外收费试探。

本轮设置了当前对话的有期限跟进 `skillsmap-deepseek`，原计划在12:15/13:15检查确认和一次性标记；实际已在本对话提前完成，跟进已停用（PAUSED），不会再自动测试。跟进保留人类确认门槛，机制参考[OpenAI官方说明](https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop)。

没有修改实际配置、迁移日常数据库或切换当前离线体验API。真实模型的小范围结果不能证明图语义通过、多Agent研究效果、开放领域评分或生产验收。本轮不提交/推送Git。
