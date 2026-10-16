# Cloudflare Pages＋Railway＋SQLite 部署

2026-10-15。本轮合并基线 `829dbf0`，Web 0.15.0/契约 0.2.39；正式前端 `apps/web`，保留本地原型及 WorkBuddy 配置。
Pages 正式地址为 `https://skillsmap-5ht.pages.dev`。部署适配已随 `5d6fc98` 推送，后端默认构建入口修复见 `30a90ba`。2026-10-16 08:32 UTC，使用浏览器 User-Agent 的只读请求得到健康接口 JSON 200，包含 `X-SkillsMap-Edge: pages`，正文为 `status=ok`、`storage=sqlite`、`algorithm_mode=member_b_live`。此前的503属于历史状态；本轮另有一次默认脚本请求403，保留记录，未据此降低平台访问保护。健康链路已接通，云端注册、模型/搜索、重启持久化与其他设备使用仍须分别验收。

## 部署结构

```text
浏览器 → https://你的项目.pages.dev
          ├─ 页面/字体/JS → Cloudflare Pages 静态文件
          └─ /api/* → Pages Function → Railway Python API
                                      ├─ /data/skillsmap.db（SQLite 持久卷）
                                      ├─ /data/ai-budget.db（搜索计数）
                                      └─ 正式 DeepSeek API
```

浏览器始终请求 Pages 同源 `/api`，不重定向到 Railway。保留 HttpOnly、Secure、SameSite=Strict Cookie、Origin 和 CSRF 校验。
Function 直接转发流式正文，不整段缓存、不自动重试写请求或模型调用。
Pages 与 Railway 使用独立共享密钥；除最小只读健康检查外，直接访问后端会被拒绝。
认证后才接受代理转交的真实客户端 IP，避免所有用户共用代理 IP 的登录限流桶。

前后端都在云上，电脑可以关机。本地 WorkBuddy 桌面端和反代理不参与正式部署。
平台子域名不是独立注册的顶级域名；保持同一 Pages 项目即可持续使用正式地址，更新代码不换项目。

## 1. 创建 Cloudflare Pages 项目，确定前端地址

本项目已创建 Pages，请继续使用现有项目和 `https://skillsmap-5ht.pages.dev`，不重建项目或改变提交材料中的地址。以下创建步骤供新环境参考。

控制台进入 Workers & Pages，创建 **Pages** 项目，连接 GitHub 仓库 `Zxt-NWPU/skillsmap`。
如果首页优先引导创建 Worker，切换到 Pages；本配置依赖 Pages Functions，不能只上传静态文件。

| 设置 | 值 |
|---|---|
| 生产分支 | `main` |
| 项目根目录 | `apps/web` |
| 框架 | React / Vite，或手动设置下列命令 |
| 构建命令 | `npm ci && npm run build` |
| 输出目录 | `dist`（相对 `apps/web`） |
| 环境变量 | `NODE_VERSION=24` |

构建需要整个 Git 仓库，勿只复制 `apps/web`：TypeScript 仍读取 `packages/contracts/api/contracts.ts`。
`functions` 与 `dist` 位于同一项目根目录，由 Pages Git 构建识别。
`public/_routes.json` 构建后进入 `dist`，仅 `/api`、`/api/*` 经过 Function，静态资源不占 Function 调用。
`npm run build` 已包含构建前后部署文件检查；缺少 Function、路由或输出配置时会失败，防止漏交文件却再次发布静态空壳。CI 另外使用 Wrangler 编译 Function。
记下 `https://项目名.pages.dev`，不用带提交哈希的预览地址。
后端未配置时页面可发布，但账号/AI 请求明确返回服务暂不可用，不能当上线验收成功。
代理正常时响应包含 `X-SkillsMap-Edge: pages`；未接通后端返回 JSON 503，上游误返回 HTML 也转为 JSON 503。若仍是首页 HTML，应核对实际部署提交、Function 构建记录和路由。
不向预览环境复制生产后端和共享密钥，避免预览访问生产账号数据。

## 2. 创建 Railway 后端与持久卷

1. 用 GitHub 登录 Railway，确认账号为 **Full Trial**。Limited Trial 外网限制可能影响 DeepSeek。
2. 创建项目，添加该 GitHub 仓库的服务。**服务根目录保留仓库根目录**，不是 `apps/api`。
3. 添加一个 Volume，挂载 `/data`。Railway 提供 `RAILWAY_VOLUME_MOUNT_PATH`，不要手工伪造这个变量来绕过挂载检查。
4. 将 [Railway 变量模板](../../deploy/environments/railway.env.example) 填入服务 Variables，替换 Pages 正式地址并填写密钥。
5. 保持一个副本。根部 `railway.toml` 指定 Dockerfile、健康路径和副本数；不另设 Gunicorn、多进程 Uvicorn 或重叠副本。
6. 使用仓库根目录的 `Dockerfile`；默认发现和 `railway.toml` 都指向这一入口。启动沿用镜像 CMD，监听 `0.0.0.0` 和 Railway 注入的 `PORT`。
7. Networking → Generate Domain，取得 `https://某服务.up.railway.app`。成功后 `/api/v1/health` 返回 `status=ok`、`storage=sqlite`、`algorithm_mode=member_b_live`。

不要设置独立 Pre-deploy 迁移命令：该阶段无法使用业务卷，迁移已由持卷启动入口负责。

如果构建日志出现 `using build driver railpack`、`Script start.sh not found` 或 `Railpack could not determine how to build the app`，说明平台没有选中后端 Dockerfile，尚未执行数据库或模型代码。根目录现提供标准 `Dockerfile`，`.dockerignore` 也保留它与 `railway.toml`，避免过滤构建快照时丢掉发现入口。检查服务 Root Directory 为仓库根、Railway Config File 指向根 `/railway.toml`，并应用配置变更后部署最新提交。若服务保留了自定义 Dockerfile 路径，使用 `Dockerfile` 或兼容的 `deploy/containers/api.Dockerfile`；必要时在 Railway Variables 设置 `RAILWAY_DOCKERFILE_PATH=Dockerfile`。不需要添加空 `start.sh` 或在仓库根伪造 Node/Python 项目来绕过识别错误。

首次启动创建**新的空白云端库**并迁移，不复制本地账号、学习数据或真实 `.env`。
升级既有云库时先原生备份旧版本，再迁移；无版本非空库、未知版本或完整性失败会阻止启动。
服务持有 `/data/server.lock`，避免同卷第二进程同时升级或运行。
业务库、模型锁和搜索计数必须在卷内。这是当前单实例演示方案，不代表已完成多副本或高并发验收。

## 3. 两个平台的密钥

| 平台 | 名称 | 内容 |
|---|---|---|
| Railway | `SKILLSMAP_DEEPSEEK_API_KEY` | 正式 DeepSeek API 密钥，仅后端持有 |
| Railway | `SKILLSMAP_PROXY_SECRET` | 新生成的随机值，至少 32 字符 |
| Pages **生产** Functions | `SKILLSMAP_PROXY_SECRET` | 与 Railway 完全一致，设为 Secret |
| Pages **生产** Functions | `SKILLSMAP_BACKEND_ORIGIN` | Railway HTTPS 根地址，不带 `/api`、查询或路径 |

在本机生成代理随机值：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

直接填入两平台，不写 Git 或聊天。它不是 DeepSeek 密钥。
Pages 修改变量后重新部署。禁止以 `VITE_*` 保存密钥，避免进入浏览器代码。参考 [Pages 变量与密钥](https://developers.cloudflare.com/pages/functions/bindings/)。

生产文本/图任务走官方 `deepseek`，原生联网搜索复用官方凭据及既有调用开关，不自动切换 GLM 或 WorkBuddy。
`SKILLSMAP_GRAPH_SEARCH_ENABLED=false` 保留图任务默认搜索策略，不关闭用户主动选择的联网问答。
不增加未经验证的模型能力：图片及原生搜索的真实可用性，需用正式账号主动测试。
云部署不会伪造独立审核/人工签名配置，也不会解除原有能力证据、候选图与发布门槛。

## 4. 更新、备份和恢复

升级入口自动保存迁移前业务库备份，**不是定时备份服务**。当前 schema 的普通重启不会重复备份。
可在 Railway 服务终端进行在线原生备份：

```sh
python deploy/containers/railway_start.py --backup-only
```

备份位于 `/data/backups/`。重要演示和更新前备份，并另存到云卷之外；同卷备份无法应对卷被删除。
不直接复制正在写入的 `.db` 文件。备份含私人资料，不上传 Git。
搜索用量账本独立保留，不随业务数据回退清零；灾难恢复应另行保留 `/data/ai-budget.db` 的原生快照。

确需恢复时：

1. 停止正常服务，保留原 Volume，确认无运行中的 AI 请求。
2. 临时启动命令设为 `python deploy/containers/railway_start.py --restore-backup /data/backups/实际备份文件.db`。
3. 单次恢复取得独占锁、验证备份，额外备份现有业务库后恢复，随后**正常退出，不启动 API**。存在 journal/WAL/SHM 时拒绝直接覆盖，应先停写并处理日志恢复。
4. 确认 Restore completed，清除临时启动命令，恢复镜像默认 CMD 后正常部署。
5. 检查健康、登录、领域与历史。不要降低 schema 版本或自动删除旧备份。

代码回滚不等于数据库回滚；旧代码不认识新 schema 时停止部署，改用匹配版本和备份维护。
监控卷空间及额度，备份不自动删除；先下载，再由维护者清理确认无用的历史文件。

## 5. 上线验收顺序

1. 打开固定 Pages 正式地址，检查页面与地图资源。
2. 访问 **Pages 域名下** `/api/v1/health`，确认 Function 到达 SQLite 后端。
3. 注册测试账号、退出和重新登录；Cookie 为 Secure/HttpOnly，刷新不丢账号。
4. 新建测试领域，确认非本地演示模板；主动测试目标交流、建图、继续对话与流式回复，调用按平台计费。
5. 主动测试联网搜索与图片输入，检查来源及错误。健康接口不能替代模型能力验收。
6. 重启 Railway，确认账号、领域、学习记录保留；完成一次备份下载和维护恢复。
7. 关闭本机 API、Vite、WorkBuddy 和电脑，从其他设备访问同一地址，确认完全云端运行。

部署和注册检查不会主动试调用模型。助手的离线验证不等于公网及收费 API 验收。

## 免费条件与官方依据

- [Railway 试用](https://docs.railway.com/pricing/free-trial)：新用户 5 美元额度，最长 30 天；额度提前耗尽则试用提前结束。能否撑到月底取决于实际消耗。
- [Volumes](https://docs.railway.com/volumes)、[定价](https://railway.com/pricing)：试用/免费档持久卷 0.5 GB；计算、存储消耗额度，更新代码不要删除卷或重建项目。
- [Dockerfile](https://docs.railway.com/builds/dockerfiles)、[Railway 配置](https://docs.railway.com/config-as-code/reference)、[公网域名](https://docs.railway.com/networking/public-networking)。
- [Pages Functions 路由](https://developers.cloudflare.com/pages/functions/routing/)、[配额与计费](https://developers.cloudflare.com/pages/functions/pricing/)：API 转发受 Functions 免费请求配额约束。

托管额度与 DeepSeek API 计费相互独立。
