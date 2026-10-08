# 免费多模态 AI 与基础搜索接入

2026-10-07更新（Web v0.11.8工作区，契约0.2.8；尚未提交/推送）。B的8710d75提供固定模型/搜索，A补请求级控制、阶段取消及单次搜索授权。A本机已用用户配置完成一次真实浏览器文字答疑；目标澄清仍规则回退，不代表整个AI工作流通过。见[本轮实际验收](../测试验收/云模型接入与搜索额度验收.md)。生产保护保持。

## 固定的调用方式

| 功能 | 实现 | 每轮调用 |
|---|---|---|
| 文字答疑 | `glm-4.7-flash`，智谱 Chat Completions | 1 次文本模型 |
| 图片答疑 | `glm-4.6v-flash` 先识别，再由 `glm-4.7-flash` 讲解 | 2 次模型 |
| 联网查资料 | Tavily `/search`，固定 `basic`、`auto_parameters=false` | 勾选时 1 次搜索 |
| 生成/扩展候选图 | `member_b_live`：基础搜索 → GLM → A 的 ContractJSONProvider → B 的生成/修订与校验 | 每任务最多 2 次文本模型，最多 1 次搜索 |

模型名与外部地址由后端固定，浏览器不能传入其他模型、地址或高级搜索参数。关闭思考输出，不开启智谱原生收费搜索工具，不自动升级模型或搜索深度。网络错误不自动重试；生成 JSON 有结构错误时允许最多一次修正，计入两次模型预算。扩展仍走 B 的既有修订约束。

搜索返回最多 5 条摘要，不调用 Extract/Crawl，也不请求原文、图片或 Tavily 生成答案。依据 [Tavily 官方 Search 文档](https://docs.tavily.com/documentation/api-reference/endpoint/search)，基础搜索通常消耗 1 credit；使用 `include_usage=true` 记录服务端实际返回值，没有用量数据时记为未知。模型免费状态见 [GLM-4.7-Flash](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.7-flash)、[GLM-4.6V-Flash](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.6v-flash) 与 [智谱价格页](https://docs.bigmodel.cn/cn/guide/start/pricing)。免费模型仍会遇到限流、访问量过大或网络故障。

## 本机配置与启动

开发环境自动读取被忽略的 `deploy/local/.env`，进程环境变量优先；不自动加载 `.env.example`。生产环境不自动读取本地文件。

### 两人协作时如何配置密钥

仓库只包含 API 调用代码、变量名和空密钥配置示例，不包含真实 GLM/Tavily 密钥。`deploy/local/.env` 及运行数据库不提交；前端也不接收或保存提供商密钥。

推荐 A 使用自己的测试密钥，在自己的机器创建 `deploy/local/.env` 后填写 `SKILLSMAP_GLM_API_KEY` 与 `SKILLSMAP_TAVILY_API_KEY`。双方配置格式相同，代码无需修改；各自额度、数据库和使用记录独立。先保留已有数据库配置，避免误切到另一数据源。

```powershell
# 在仓库根目录运行，仅在不存在时复制，避免覆盖已有数据库或密钥配置
if (!(Test-Path -LiteralPath 'deploy/local/.env')) {
    Copy-Item -LiteralPath 'deploy/local/.env.example' -Destination 'deploy/local/.env'
}
# 用本机编辑器填写密钥和数据库配置，然后重启 API
```

如确实需要共用一个提供商账号，可通过双方认可的密码管理器私密共享专用测试密钥，由 A 自行填写本机 `.env`；不要放进代码、Markdown、GitHub Issue、提交正文或前端环境变量。共用额度时，本机搜索计数器不能汇总另一台电脑的消耗，需要同时关注提供商控制台。

需要统一限额时，可部署一个共享后端，密钥只注入该服务器；A 的前端调用 SkillsMap 的业务 API，不直接调用 GLM/Tavily。正式开放前需补 HTTPS、身份/访问控制、允许来源及统一预算存储，不能把本机开发 API 直接开放作为生产服务。本版本没有完成共享部署。

[GitHub Actions Secrets](https://docs.github.com/en/rest/actions/secrets#get-a-repository-secret) 可用于 CI/部署期间注入服务器环境变量，但其读取接口只返回密钥元信息，不返回密钥值，也不会自动配置 A 的本地开发环境。本版本没有新增 Actions 工作流或向 GitHub 上传密钥。

```dotenv
SKILLSMAP_AI_ENABLED=true
SKILLSMAP_GLM_API_KEY=填写自己的智谱密钥
SKILLSMAP_TAVILY_API_KEY=填写自己的Tavily密钥
SKILLSMAP_ALGORITHM_ADAPTER=member_b_live
SKILLSMAP_ENABLE_MOCK=false
SKILLSMAP_RUN_WORKER=true
SKILLSMAP_AI_TIMEOUT_SECONDS=45
SKILLSMAP_SEARCH_DAILY_LIMIT=30
SKILLSMAP_SEARCH_MONTHLY_LIMIT=900
```

同一个智谱密钥用于文本与视觉模型。模型超时可设置 5–60 秒，搜索固定 20 秒。搜索预算按北京时间按日/自然月持久记录在 `runtime/cache/ai-search-budget.sqlite`，所有答疑与图任务共享，失败请求也保守计数。这个计数器只覆盖本项目，不能代替 Tavily 控制台的账号额度和其他应用的使用记录。

已有 PostgreSQL 账号数据继续使用原 `SKILLSMAP_DATABASE_URL`。未设置时开发配置沿用 SQLite fallback，属于不同的数据源，不自动导入原 PostgreSQL 账号。

Python 要求与 API 一致（3.11+）。本机已安装的测试环境位于 `runtime/cache/ai-api-venv`；启动脚本优先使用它，否则使用 PATH 中的 Python。

```powershell
# 仓库根目录：显式迁移后启动 API
powershell -NoProfile -File deploy/local/start-api.ps1
# 另一个终端：启动前端
npm run dev --prefix apps/web
```

改密钥或后端配置后重启 API。前端初次加载及开关 AI 面板时读取 `/api/v1/ai/status`；ready 只代表配置存在，实际调用仍可能失败。未配置时免登录页面明确显示模拟，账号模式提示服务未配置；真实请求失败不会偷偷换成模拟回答。

## 用户操作及业务边界

打开“与 AI 一起规划”，输入文字；需要识图时“添加图片”，需要最新资料时勾选“联网查资料”。支持 PNG/JPEG/WebP 单图，原图最大 8 MB，浏览器缩放到最长 1600 像素并转为 JPEG，传输图片最大 2 MB。后端只接收内联图片，不下载任意图片 URL。

回答展示实际 Tavily 返回的来源链接；模型虚构的链接或未提供的引用编号被隐藏。搜索摘要未经过独立资料复核，`verification_status` 保持 `unverified`，不据此宣称来源可靠或课程已读完。

本轮答疑为无状态接口，不持久化聊天、图片或评分；切换账号、目标或节点清空上下文，旧请求回复不能进入新会话。失败时保留当前文本和附件供用户手动重试。登录后的目标/节点上下文必须属于当前账号，由数据库读取；浏览器提交的上下文不替代授权数据。免登录答疑也需要本地会话、Origin 与 CSRF。

## 请求级控制与停止（2026-10-06）

同一后端进程的GLM/基础搜索整轮共用一个处理资格，答疑、live图生成/扩展与目标澄清的GLM调用共同遵守。答疑及live图任务在搜索前准入；忙碌返回可重试429，没有发出搜索、没有扣本机搜索计数。图片轮最多2模型/1搜索，文字轮最多1模型/1搜索（未勾选则0搜索）；live图初始/扩展最多2模型/1搜索，修正计入预算。不会因嵌套调用增加预算，失败也不自动重试。

答疑处理中点击“停止请求”或关闭面板，保留文本和附件并中止浏览器请求。服务端监听HTTP断开，在开始后续识图/搜索/文本阶段前检查取消；最终已过期回复不进入前端对话。已有外部调用会继续到返回/超时，不能保证撤销或返还额度；期间新请求仍可能收到429，用户可稍后手动重试。被取消请求内部使用空499结束，浏览器断开后未必接收该状态。

已经发出的失败搜索仍计数；若在本地计数事务期间取消，跳过网络但保守预留的计数不退款。控制槽仅覆盖单进程，不覆盖多Uvicorn worker或另一台开发电脑；需要共享部署时必须另补分布式准入和统一预算。

已经入队的图任务不因关闭页面自动取消；本轮只传播答疑请求断开。真实图候选仍pending；公开骨架降级状态见下节，独立复核仍待实现。规则/本地模型不声称已受GLM额度控制；详细边界见 [ADR0013](../架构设计/decisions/0013-ai-request-control.md)。

答疑不点亮技能、不写学习事件、不直接修改图。图候选继续遵守 B 的来源、边界与结构约束，没有独立复核依赖时 `semantic=pending`，只可预览或否决。图任务保存实际模型调用数、合法草稿数与脱敏错误；发生透明降级时合法草稿数为 0，不能记为真实生成成功。A 的 `member_b_model` 本地模型模式仍保留，本次固定 GLM 接入使用 `member_b_live`。

## 验证

```powershell
runtime/cache/ai-api-venv/Scripts/python.exe -m unittest discover -s apps/api/tests
runtime/cache/ai-api-venv/Scripts/python.exe -m unittest discover -s tests/contracts
python -m unittest discover -s algorithms/tests -t algorithms
python scripts/dev/generate_contract_types.py --check
npm run build --prefix apps/web
node apps/web/tests/ai-assistant.mjs
```

最后一项需要 Vite 5173，使用拦截 HTTP 的合成夹具，不消耗云端额度。后端新增测试使用模拟外部传输和一次性 SQLite，覆盖固定模型、基础搜索、预算持久化、图片限制、鉴权、来源编号、授权上下文及学习状态不变。

真实调用与 A 更新复核结果记录在本机 `artifacts/reports/ai-integration-20261005` 和 `artifacts/reports/member-a-review-20261005-update`，生成产物不随代码自动提交。真实单例只能确认接口连通，不证明领域知识、排序质量或学习效果。

## 图任务公开状态与手动重试（v0.11.2）

queued/running为处理中；succeeded只代表模型或修订候选已保存，不代表知识核验通过。生成模型调用失败但B有目标骨架时为degraded，带result_patch_id、安全error与warnings，页面明确“仅保留目标骨架”。搜索失败、扩展不可用或候选结构修复耗尽时为failed，无结果patch。离线无provider的初始骨架同样degraded。

固定GLM保留RATE_LIMITED/ALGORITHM_TIMEOUT等已知code与retryable；鉴权、额度等不可直接重试状态不伪造retryable=true。未知本地provider只返回通用安全说明，不猜原始HTTP状态。四主题和高级管理读同一公开状态，刷新后原因保留。

用户手动重新生成用新幂等键和新任务，旧候选保留；响应丢失的传输重试复用旧键。初始可重试骨架提供快捷按钮，扩展沿节点细分入口；无自动重试/新增retry接口。pending不因确认警告或重新生成自动通过。旧历史状态不追改，新终态需要前后端同步升级；数据库列不变。见 [验收](../测试验收/图任务降级与失败恢复验收.md)。

## A本机随后恢复与联调（2026-10-06）

原PostgreSQL已恢复并显式升级0003，账号等五类记录数量保持。常规PG38项与实际HTTP浏览器18组通过，测试库/schema独立且已清理。Gemma3:4b本地图候选链路单独通过；一次目标澄清8秒超时后保留规则结果，不能记模型澄清成功。

10月6日验收当时A本机没有GLM/Tavily密钥，日常API仍mock；此处是历史记录，10月7日实际状态见下节。Ollama启动不自动改变算法模式或让本地权重联网，B当时的真实调用记录也不替代A的验收。见[PG/本地模型验收](../测试验收/PostgreSQL与本地模型联调验收.md)。

## A用户配置后的真实文字接入（2026-10-07）

未直接查看或输出实际配置；应用正常加载，选择member_b_live/SQLite空库，显式迁移0003。原PG没有迁入或覆盖。本轮3次模型请求：文字第一次超时、第二次浏览器完整链路成功，目标澄清一次规则回退。Tavily和内置搜索均0次，图片/联网/图候选未重新验收。

“本次联网查资料”默认关闭，发起时消费勾选；成功/失败/停止后不自动继续搜索，切换上下文清除，重试要重新勾选。图生成/扩展的basic搜索仍是独立任务流程，不受聊天checkbox控制。可使用`powershell -NoProfile -File deploy/local/start-api.ps1 -NoWorker`暂停后台消费，仅做文字联调；不修改配置。目标澄清错误使用固定安全说明、保留规则问题和草稿，mode=model不代表推理通过。详见[本轮验收](../测试验收/云模型接入与搜索额度验收.md)。

## v0.11.10请求控制与新B协议

固定模型/basic不变，未更改本机配置，本轮0模型/搜索。字段提案仍单轮一次/8秒/无搜索；队列停止、同机整轮锁及阶段错误/有界Retry-After接入。公开复核摘要和签名验证已接，默认无真实reviewer，Tavily摘要不能支持全文核验。备份/运行边界见[运维步骤](请求控制与备份演练.md)，新协议状态见[A验收](../测试验收/A可靠性与B协议接入验收.md)。
