# Cloudflare 与 Railway 部署适配验收

2026-10-15。首次适配基线 `ff36ed5`；本轮已合并 `829dbf0`，Web 0.15.0/契约 0.2.39/迁移 0009。以下“首次适配”结果保留历史，本轮续验优先。

## 2026-10-16：已推送及真实 CI 复核

- 用户明确批准后，37 项公开文件已随 `5d6fc98` 推送 main，未包含真实配置/数据库/生成物/本地原型。Cloudflare health 实测为 JSON 503 且 `X-SkillsMap-Edge: pages`，已不再是 SPA 首页，后端全链路仍待配置。
- 已读取真实 GitHub Actions：`38747889459`（5d6fc98）的 core 和 Linux cloud-container 成功，web 仅 `service-resources-merge-browser` 失败；`38684131184`（829dbf0）同一测试同一按钮等待失败；`38676865897`（ff36ed5）还出现旧连线不可见失败。
- 当前反复失败是测试精确查找“显示知识点”，低配自动节能实际按钮为“显示全部知识点”。本机强制 2 核/2 GB 的合成浏览器已复现同一 12 秒超时，失败页面确实存在“显示全部知识点”。这不是后端、模型或 GitHub 权限错误，增加等待时间也不会修正错误文案匹配。
- 修复用例使普通/低配硬件提示明确可控，匹配两种合法显示文案；四主题、合并六节点、仅一次合并写入及刷新不重放全部断言保留。修后普通和低配专项均通过，0 外部模型/搜索；固定门禁增加独立低配合并检查。
- 原地图连线可见性失败对应产品缺陷，5d6fc98 保留节点实测尺寸的修复及断言；不通过删测试掩盖。CI 编排本身可运行，后端/算法/契约/构建、权限隔离及部署检查仍需保留；界面断言需随合法行为维护。
- Linux 容器从“待验”更新为首次真实云 CI 成功；本次测试修复后的云端全套结果另行核对，不能以本地专项通过提前宣称全绿。

## 829dbf0 合并与首次上线续验

- fetch 成功并快进 `ff36ed5 → 829dbf0`，不是双向分叉；解决恢复时 `AGENTS.md`/`App.tsx` 冲突，保留学习足迹和原节点测量修复。
- 项目外备份 `D:/Code/AIC/backups/skillsmap-before-829dbf0-20261015T124800Z`：21 个受跟踪路径、338 个未跟踪文件逐一校验，stash 保留。未修改真实配置、账号库或日常服务。
- 公网只读确认 `https://skillsmap-5ht.pages.dev/api/v1/health` 为 200 `text/html` 首页，不能当后端成功。Pages 已创建，Railway 尚无可核验地址；未推送和未重新部署。
- 本地新增 npm 构建前后 Function/路由完整性检查，隔离复制测试确认漏 Function 会失败；代理拒绝上游 HTML、错误自代理和非法密钥头，响应添加 `X-SkillsMap-Edge: pages`；修正部署索引指向仓库外文件的坏链接。
- API **549**、算法 **606**、契约 **32** 通过；首轮 core 报告 `delivery-20261015T125558308259Z` 的 structure 因坏链接失败，修复后独立复跑通过，不更改首轮报告。
- 最终 web **27 组全通过**：`delivery-20261015T132916096648Z`，含学习足迹/低配、地图、对话、代理与生产构建。代理额外定向复验 5 项通过，Wrangler 4.151.0 编译成功。
- 初次浏览器失败为两套端口变量不一致，后续又遇临时测试服务中断；门禁补齐两变量别名并恢复隔离服务后完整复跑，原失败报告保留，不弱化断言。自有 5192 测试服务已关闭。
- 合并版云入口在新的隔离目录两次进程启动通过：迁移 0009、安全 Cookie、代理拒绝与重启后同一账号登录；0 真实模型/搜索。Linux 镜像因本机 Docker 不可用仍待 CI，不能以 Windows 启动代替 Linux 验收。
- 待提交公开文件清单为 `artifacts/reports/pages-merge-829dbf0/public-file-list.json`，37 项；真实 Git index 留空，排除私有配置/数据/生成物/web_C/无关设计清理。本轮未提交推送，线上仍待代理提交和 Railway 配置后复验。

## 已实现

- Pages 同源 `/api` 代理、Cookie/Origin/CSRF 原样转发、可信客户端 IP、独立代理密钥、SSE 不缓冲及不自动重试。
- Railway 白名单镜像、监听平台端口、单副本、健康路径和挂载卷检查。
- 生产显式官方 DeepSeek live 配置与 SQLite opt-in；数据库/搜索用量/锁落在卷内，拒绝 mock、WorkBuddy 和临时存储。
- 单实例锁、首次迁移、已有版本升级前原生备份、完整性检查、在线备份、停服恢复并退出及恢复前快照。
- GitHub 新增禁外网 Linux 容器启动/重启检查；Web 门禁增加代理回归。

## 首次适配本地结果（历史）

| 检查 | 结果 |
|---|---|
| `check_delivery.py --suite core` | 7 组全通过；当轮 API 538、算法 606、契约 30；报告 `artifacts/reports/delivery-20261015T050000236689Z/report.json` |
| 后续完整部署专项 `test_cloud_deployment.py` | 7 项通过，包含新增恢复闭环、拒绝无版本库、代理身份、HTTPS Cookie/CSRF、重启账号保留与配置边界 |
| `npm run verify:cloud-proxy` | 4 项通过：写请求/认证头、SSE 分段及取消、错误/跳转不重试、无效配置不发请求 |
| `npm run build` | 类型与生产构建通过；保留既有 chunk 大小及第三方 use client 警告 |
| Wrangler 4.151.0 `pages functions build` | 官方工具编译 Worker 成功；产物在 `artifacts/reports/cloud-deploy-20261015/functions/` |
| `probe_cloud_runtime.py --data-dir 隔离新目录 --port 18746` | Windows 真实生产入口两次进程启动、0009、安全 Cookie/代理拒绝与同一合成账号重新登录通过；两进程均已停止 |
| 目录与 `git diff --check` | 通过 |

首轮专项发现 SQLite 连接未显式关闭造成 Windows 文件占用，已改为 `closing` 并复验。
首轮账号 fixture 的连字符不符合既有用户名契约，修正为合法下划线账号，未放宽契约或 CSRF。
自动完整核心回归先于新增恢复专项完成，因此上表分开记录；不把后续专项冒充原报告已含的测试。

## 首次适配边界（以本轮续验更新现场状态）

- 用户尚未创建 Pages/Railway 项目，未填写真实域名绑定或云密钥，未实际发布，也未验证公网速度和额度消耗。
- 本机 Docker 引擎不可用，Linux 镜像构建及容器探针等待新增云 CI 执行；官方 Pages 编译成功不能代替 Linux 镜像验收。
- 全部调用使用合成凭据；未发真实 DeepSeek、搜索或 WorkBuddy 请求。状态接口就绪不代表供应商可用。
- 未修改本地真实 `.env`、账号库、迁移状态或日常服务；未提交推送。
- 保留候选审核、正式证据和独立发布保护；不是多实例、高并发或真实学习效果验收。

实际上线按 [Cloudflare 与 Railway 部署](../部署运维/Cloudflare与Railway部署.md) 完成控制台配置及公网验收。
