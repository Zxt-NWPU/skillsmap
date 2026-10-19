# 学有所“程”——知识与能力协同演化引擎 · Zhituvia

一个以自然对话为入口、会随学习过程更新的个人技能地图。用户说明目标和基础，Agent逐步建立路线、寻找具体资料、生成短题与文本小作品，并结合实际作答和相关记忆调整下一步。

当前版本：Web **0.17.1** / 共享契约 **0.2.41** / 数据库迁移 **0010**。技术标识继续使用`skillsmap`，页面名称使用学有所“程”。

## 可以使用的功能

- 地图包含先修、知识组成、发展与应用三类关系；支持逐步增量修改、撤回、路径变化回放、领域归档与恢复。
- 对话支持后台任务、流式回复、Markdown/代码/公式、图片输入、历史会话恢复和可调分屏。
- 节点可关联具体学习资料及实际读取的正文依据；短题有独立答题界面，文本作品保存原任务、原提交和反馈。
- 持久记忆按相关性筛选后进入上下文；原始对话保留，长会话摘要带出处，用户可删除记忆。
- 路线沙盘按先修与时间预算分配时段；目标冲刺、作品集、能力盲区与多目标知识桥共用真实学习记录。
- 五种主题共用同一套业务组件：游戏、浅绿、知识星空、粒子星系、**光迹 · 知识剧场**。光迹不是单独的演示页面；在右上角“界面主题”中选择。

AI反馈和用户自述可用于个性化，但不自动视为独立测评通过。普通AI工作图可以使用；正式可信能力迁移/发布仍有独立审核门槛。文本作品不在服务器执行任意代码。真实学习收益仍需独立试用研究，不能用合成测试或角色自查代替。

## 1. 环境要求

- Python 3.11；Node.js 24与npm（只有修改或重建前端时需要）。
- Windows、Linux或macOS；推荐Chrome/Edge。SQLite由Python使用，**本地评审不需要Docker或Ollama**。
- 首次安装Python/Node依赖需要联网。离线模式指不请求AI/搜索，不代表依赖能凭空离线安装。

## 2. 最快启动：编译页面 + 独立演示库

在项目根目录打开终端。建议先创建并激活虚拟环境：

```text
python -m venv .venv
```

Windows PowerShell激活：`.venv\Scripts\Activate.ps1`；macOS/Linux：`source .venv/bin/activate`。然后运行：

```text
python -m pip install -r apps/api/requirements.txt
npm --prefix apps/web ci
npm --prefix apps/web run build
python deploy/local/start-review.py --offline --port 8000
```

打开 **http://127.0.0.1:8000/**。若端口已被占用，改用`--port 8001`并打开对应地址。Ctrl+C停止。

参赛代码包已包含`apps/web/dist`，首次运行可以跳过两条npm命令，只需Python依赖与启动命令。仓库不提交编译产物，因此从Git克隆时需构建。

启动器默认也是离线模式；只在全新文件上初始化`runtime/storage/review-demo.db`。已有评审库不会自动升级；版本不匹配时会拒绝启动，先备份再按迁移说明处理。离线模式不会读取本机私有模型配置，也不会使用原体验账号库。

首页可以进入本地体验查看合成地图；也可以注册一个自己的账号。注册不会自动获得模型能力。账号模式的领域、对话与记录保存在本次评审库，重启后保留；本地体验的数据仅在该浏览器保存，两种数据不会自动互相导入。

## 3. 开启真实AI

1. 将`deploy/local/.env.review.example`复制为`deploy/local/.env`；只在本机填写自己的DeepSeek API key。不要覆盖已有配置，也不要把填好的文件放入分享包。
2. 保持模板中的AI启用、允许调用、搜索和worker开关为true。`auto`搜索会根据配置选择已实现的提供者；DeepSeek模式使用已实现的原生搜索接入，实际权限和可用性取决于提供者。
3. 运行：

```text
python deploy/local/start-review.py --ai --port 8000
```

打开页面并注册账号，点击右上角对话入口，说出一个具体目标，例如：“我会变量和循环，想用两周学会用pandas清洗CSV，每天20分钟。”可以继续回答Agent的问题、点击节点学习和做短题、回到对话调整路线。切换主题不会更换数据；收起对话面板不停止后台任务，停止按钮可取消当前任务。

真实AI使用单独的`runtime/storage/review-ai.db`，不会使用离线库或日常体验库。启动时不主动调用模型；发起对话、练习、资料搜索等动作可能产生多轮模型请求及费用。未配置或服务不可用时会给出失败提示，不会伪造生成结果。不要把API key填到前端代码。

若已有评审库需要迁移，先停止该实例并做备份，按照[数据库迁移说明](docs/部署运维/README.md)核对；启动器不会替你覆盖或自动升级旧库。

## 4. 开发与验证

后端可使用上面的编译服务；开发前端另开终端运行：

```text
npm --prefix apps/web run dev
```

打开http://127.0.0.1:5173/，默认代理本机8000 API。正常模型配置由后端加载，前端不保存密钥。

```text
python scripts/release/check_delivery.py --suite core
python scripts/release/check_delivery.py --suite web --browser
```

第二条需要已运行的Vite开发服务，浏览器夹具拦截请求，不调用真实模型。Linux CI先安装Playwright Chromium，设置`SKILLSMAP_BROWSER_PATH`。可设置`SKILLSMAP_TEST_URL`指向隔离预览；需要源码导入的夹具可另设`SKILLSMAP_DEV_TEST_URL`。真实模型联测单独执行，不能把离线测试通过写成供应商可用或学习效果已证实。

## 5. 部署与目录

公网部署采用Cloudflare Pages前端与Railway后端；根Dockerfile、railway.toml为后端发现入口。生产HTTPS、跨代理密钥、SQLite持久卷及实例限制见[部署操作说明](docs/部署运维/Cloudflare与Railway部署.md)。本地评审入口只监听回环地址，不直接作为公网生产服务。

|位置|用途|
|---|---|
|`apps/web`|React/TypeScript前端、五主题与浏览器测试|
|`apps/api`|FastAPI、存储、鉴权、Agent编排、迁移与API测试|
|`algorithms`|规划、诊断、检索/资料排序及离线评价|
|`packages/contracts`|共享Schema、示例与生成类型|
|`content`|公开提示模板与内容接口|
|`scripts`|开发、验收和白名单发布工具|
|`deploy`|本地评审、容器和生产部署入口|
|`docs`|需求、架构、算法、部署、测试和比赛文档|
|`runtime` / `artifacts`|本机账号库、备份、模型权重和生成结果；不提交|

[项目结构规范](docs/开发协作/项目结构与命名规范.md) · [主题接入规范](docs/前端设计/主题开发与接入规范.md) · [完整操作手册](docs/测试验收/测试成员从零完整操作手册.md) · [AIC材料](docs/AIC/README.md)

## 6. 参赛包与安全边界

参赛包用`scripts/release/build_contest_bundle.py`从Git索引白名单构建，再附加当次编译前端及哈希清单。请先将应发布的新源码纳入暂存区；不从整个工作目录递归打包。

不包含：`.git`、实际`.env`、key/token/证书、个人数据库、账号密码、上传图片、原始模型过程、模型权重、node_modules、虚拟环境、本地其他成员原型和历史视频。填好密钥的配置文件与运行后的账号库均不可再次分享。

`contest_Commit`为本地提交物目录，整体由Git忽略。演示视频仅放最新版；公开仓库只保存制作说明，避免把大视频或内部账号数据推上云。

工程和合成测试记录见`docs/测试验收`。本轮实际回归、独立解压运行、模型实测及剩余事项以[参赛交付验收](docs/测试验收/参赛交付整理与独立包验收.md)为准。历史“尚未提交/未验证”等表述保留在各阶段验收文档，不能代替当前结论。
