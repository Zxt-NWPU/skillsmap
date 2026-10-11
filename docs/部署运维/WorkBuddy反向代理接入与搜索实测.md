# WorkBuddy反向代理接入与搜索实测

当前运行说明（2026-10-11）：本地只支持 WorkBuddy 反向代理，当前契约0.2.24、数据库迁移0008。下方2026-10-10的真实请求数字是历史验收记录，不代表本轮重新调用；本轮只做离线适配和测试。

## 当前运行方式

SkillsMap浏览器5173 → 业务API8000 → `127.0.0.1:8787/v1` WorkBuddy代理 → WorkBuddy后台 → `deepseek-v4.1-flash`。

联网路径：SkillsMap主Agent或答疑服务调用本地代理`/v1/search` → WorkBuddy普通网页搜索 → 标题、链接和摘要 → `workbuddy/deepseek-v4.1-flash`生成并复查回答 → 展示来源编号。

文本、目标/图谱JSON、Agent及图片理解都经上述WorkBuddy代理，模型身份为小写`deepseek-v4.1-flash`。不配置官方DeepSeek API密钥。运行时明确拒绝GLM、官方DeepSeek、Tavily、自动选择及旧通用模型端点；失败不会换模型或重试。

实现参考用户指定的[Tom6814/WorkBuddy2API](https://github.com/Tom6814/WorkBuddy2API)。本项目适配其WorkBuddy登录文件与`https://copilot.tencent.com/v2/chat/completions`协议，增加当前V4.1型号、SSE聚合、实际usage、每请求隔离和固定错误信息。没有直接运行上游默认监听所有网卡、共享conversationId或自动重试的服务器。

这里接入模型API和普通网页搜索服务，没有对整套桌面Agent/文件操作/浏览器做UI自动化。聊天返回一个工具调用请求不表示工具已经执行；普通搜索由SkillsMap受控流程实际调用。没有调用仅适用金融研究的`agentic_search`。

## 运行与私有配置

先启动`deploy/local/start-workbuddy-proxy.ps1`，再启动`deploy/local/start-api.ps1`，前端使用`apps/web`的`npm run dev`。

`deploy/local/.env`配置：

```dotenv
SKILLSMAP_AI_PROVIDER=workbuddy
SKILLSMAP_SEARCH_PROVIDER=workbuddy
SKILLSMAP_WORKBUDDY_BASE_URL=http://127.0.0.1:8787/v1
SKILLSMAP_WORKBUDDY_API_KEY=<本地代理访问密钥>
SKILLSMAP_WORKBUDDY_AUTH_FILE=<可选：桌面端登录文件路径>
```

本机实际登录文件在`%LOCALAPPDATA%/CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info`；代理会只读加载，且每次重新读取，桌面端重新登录后无须把令牌复制到仓库。桌面令牌失效且文件尚未更新时需要重新登录；本实现不承诺独立自动刷新或无限免费额度。

当前只接受`AI_PROVIDER=workbuddy`与`SEARCH_PROVIDER=workbuddy`；旧`auto`、`glm`、`deepseek`、`tavily`配置启动时明确拒绝。文本/视觉JSON走本地`/v1/chat/completions`，普通搜索走本地`/v1/search`。运行时配置状态和请求记录来自服务端Settings/AIRuntime，不相信浏览器声明。

普通搜索固定`type=text2text`、最多5条、20秒上游超时；代理本机鉴权、共享模型并发锁、无传输重试。用户检索词中的明确`site:`域名会作为结构化`allowed_domains`转发，并在来源接收时再次过滤。标题、链接和摘要均有大小上限，链接复用项目URI规范化、去重和私有地址拒绝规则。

本地代理只绑定127.0.0.1，要求单独密钥；桌面登录令牌只发给固定WorkBuddy后台，不返回浏览器、不写日志、不提交Git。任何私有登录文件只由本地代理读取，不能复制到仓库或验收报告。模型运行清理不改写历史模型标签、用户事件、旧候选、签名报告或历史验收结果。

## 首次模型接入实测（0.2.23，历史记录）

| 检查 | 实际结果 | 证明范围 |
| --- | --- | --- |
| 型号最小请求 | HTTP200并正确回复OK | 当前登录能调用该型号，不只是桌面标签存在 |
| 严格JSON | 目标测试对象解析并匹配预期 | 一例JSON协议可用，不证明全部目标/图谱语义正确 |
| 图片理解 | 正确读出测试图片的7×8算式并给出56 | 一例图片识别可用，不证明所有复杂图像准确 |
| 普通答疑服务 | 两步生成/复查返回非空结果，AIChatResponse完整校验通过，model_calls=2 | 实际业务答疑路由使用新模型，未写入学习事件 |
| 原生web_search声明 | 当前请求返回502，未获得可确认的搜索结果 | 这次原生联网尝试未接通，不据此断言所有其他协议都不支持 |
| 普通web_search函数声明 | HTTP200，返回两个工具调用请求、finish_reason=tool_calls，0来源注释 | 模型能够提出检索动作；代理没有执行它们，不能算联网成功 |

本次累计7次上游请求尝试（包括此前最小请求、JSON、图片、两类搜索探测、答疑两步），无传输自动重试，无可确认执行的联网搜索。部分实际token用量已保存；缺失的用量保持未知，不填虚构成本。

私人机器报告：`artifacts/reports/workbuddy-integration-20261010/live-probe.json`和`ai-service-live.json`。合成API回归339项、契约21项、生成类型与前端构建通过；这不替代真实建图、独立语义审核或学习收益验收。

## 联网结论（历史记录）

0.2.23的原生工具声明与函数提案测试没有真正执行搜索；这个历史失败仍保留。0.2.24通过单独接入桌面普通搜索接口补齐了缺失步骤。业务文本入口仍拒绝把未执行的`tool_calls`当最终回答，不把模型生成网址当搜索证据。

历史切换报告中的检索均为WorkBuddy，0次Tavily调用、0次官方DeepSeek API调用。旧联网调用路径现在已从本地运行时移除；历史搜索协议/模型标签只用于解释旧报告，不代表当前仍可配置。

## 搜索补齐后的真实验收（0.2.24，2026-10-10历史实测）

| 检查 | 实际结果 | 调用情况 |
| --- | --- | --- |
| 普通搜索接口 | 返回5条Python官方/相关网页及非空摘要 | 1次搜索、0次模型 |
| 隔离账号主Agent | 模型生成检索词，收到搜索观察，最终回答以[S4]引用实际Python官方教程；AgentConversation和AIChatResponse校验通过，无目标创建 | 3次模型、1次搜索 |
| 主8000普通答疑HTTP | JavaScript Promise问题返回HTTP200、5条MDN来源和有编号引用的最终回答 | 2次模型、1次搜索 |

本轮合计5次模型请求、3次普通搜索请求，8次上游请求尝试，全部成功，无自动重试、1305或额度错误。主答疑返回输入8489、输出4759 tokens；主Agent目前不汇总token量，保持未知，不能把这部分记为0。WorkBuddy搜索不返回Tavily credits，因此`search_credits=null`，只记录实际`search_calls`，不推断账户扣费或无限免费。

离线回归：API369项、契约21项、生成类型检查与前端构建通过，导出模型7组，WorkBuddy浏览器10组及旧DeepSeek/Tavily各9组通过。后续检索词最小长度提示修正后，Agent专项7项和目录检查再次通过。失败权限/额度不再被当作模型JSON格式错误消耗后续模型轮数；取消后不继续下一步，失败来源不进入回答，安全错误不会发送给模型。

本轮材料保存在本地`artifacts/reports/workbuddy-search-20261010/`，含搜索探测、隔离Agent、主HTTP答疑和API回归报告。测试账户及对话只在隔离库；主普通答疑是游客无目标请求，不写用户学习事件或图谱。主库已有0008，本轮没有新增/改变业务迁移；web_B和web_C未改，真实密钥及桌面令牌未发布，代码未提交。

## 仍需注意的实际边界

- 搜索摘要与来源状态始终为`unverified`，不是阅读全文或独立语义审核。
- Python实测返回过2.x、3.9以及不同语种的页面。模型在回答中说明使用了3.9英文教程，不能据此宣称获取了最新稳定版资料；搜索结果的版本、语种和相关度仍需改进。主MDN实测成功不证明所有复杂研究问题都会得到足够资料。
- 服务的免费额度、账号权限和拥堵情况由WorkBuddy管理，本次无错误不保证以后永远可用。鉴权、权限、额度与超时都有明确错误分类，没有静默付费回退。
- 主服务5173/8000与本地代理8787已启动，状态就绪只反映配置；上表中的真实测试另行证明本轮联网链路可用。
