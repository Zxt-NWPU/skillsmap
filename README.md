# 学有所“程” · Zhituvia

**知识与能力协同演化引擎**

学有所“程”是一款面向自主学习的 Web 应用。用户通过对话说明学习目标、已有基础和可用时间，系统将目标组织成技能地图，并把节点答疑、资料阅读、短题、文本作品和学习记录连接起来。学习过程中，Agent 根据实际反馈补充知识、调整路线，帮助用户看清正在学什么、下一步做什么，以及过去的学习怎样支持当前任务。

例如，你可以告诉系统：“我会 Python 的变量和循环，想用两周学习 CSV 数据清洗，每天二十分钟。”随后补充基础、浏览地图、围绕节点练习，再根据遇到的困难调整安排。

[测试展示网站](https://skillsmap-5ht.pages.dev/) · [本地启动](#本地启动) · [开启真实 AI](#开启真实-ai) · [服务器部署](#服务器部署)

代码标识为 `skillsmap`。前端版本 **0.17.1**、共享契约版本 **0.2.41**、数据库迁移版本 **0010**。

## 功能与体验流程

| 功能 | 用户可以做什么 |
| --- | --- |
| 目标交流 | 用自然语言说明目标、基础、困难和时间限制，继续回答 Agent 的追问，修正学习需求。 |
| 技能地图 | 在地图与层级视图中浏览知识，区分知识组成、先修、发展与应用关系，查看当前学习位置。 |
| 节点学习 | 打开具体节点，查看资料、围绕节点答疑，完成短题或提交文本小作品，保存原题、原答与反馈。 |
| 局部调整 | 根据新发现的薄弱点细化地图，预览变化、撤回调整或恢复结构版本，保留原有学习记录。 |
| 学习探索 | 在路线沙盘中按可用时间预览安排，使用目标冲刺、能力盲区和跨目标知识桥继续探索。 |
| 记忆与知识整理 | 回看带原句和来源的个人记忆，整理私人 Wiki，让后续讲解接上之前的基础。 |
| 历史与导出 | 恢复历史会话，查看学习足迹、作品与图版本，导出完整学习记录，包括 AI 练习和项目反馈。 |
| 界面与任务 | 五种主题共用业务组件，支持可调分屏、手机适配、Markdown、代码、公式、图片输入及后台任务状态恢复。 |

演示中的典型流程是，先查看“理解并应用大模型”的技能地图，打开 Transformer 节点与相关资料，展开层级知识，再进入对话、个人记忆和历史记录。实际使用时，可以从自己的学习目标开始，完成练习后继续反馈困难，观察下一步安排和局部图变化。

主题包括游戏天赋图、浅绿水面、知识星空、粒子星系和光迹知识剧场，可在右上角切换。

### 三种使用方式

| 方式 | 使用入口与数据 |
| --- | --- |
| 测试展示网站 | 访问上方展示链接，游客示例用于浏览界面、地图和示例记录。网站模型能力受服务端配置与服务状态影响。 |
| 本地离线体验 | 按下文启动 `--offline`，使用示例地图浏览界面。浏览器本地体验与注册账号的数据分别保存；离线模式下 AI 和搜索关闭。 |
| 本地真实 AI | 配置自己的模型服务密钥后启动 `--ai`，注册账号，创建目标并进行真实对话、建图和学习操作。 |

本地账号记录保存在 SQLite 中，重启后继续使用。用户自述、帮助下表现和 AI 反馈会保留各自的来源与条件；正式能力复用按对应证据范围和独立核验规则判断。

## 核心机制

| 环节 | 实现思路 | 代码位置 |
| --- | --- | --- |
| 主动诊断 | 比较候选问题的预期信息增益，结合重要性与预计回答耗时选择追问。 | `algorithms/src/skillsmap_algorithms/active_diagnosis/` |
| 记忆检索 | 按当前目标与问题检索相关经历，保留原句、来源和记录身份，在上下文预算内选取。 | `apps/api/src/skillsmap/services/` |
| 范围证据 | 结合授权范围、实际作答、帮助条件和内容指纹，判断历史记录的适用范围。 | `algorithms/src/skillsmap_algorithms/learner_modeling/`、`apps/api/src/skillsmap/services/` |
| 增量建图 | 以已有节点为锚点细化局部结构，检查修改范围与版本，保留其余节点和历史关联。 | `algorithms/src/skillsmap_algorithms/graph_evolution/` |
| 反馈重规划 | 检查必要先修、可替代分支与共享依赖，再结合时间预算形成后续安排。 | `algorithms/src/skillsmap_algorithms/planning/` |
| 资料适配 | 根据目标范围、资料覆盖和难度等信号排序候选资料。 | `algorithms/src/skillsmap_algorithms/resource_ranking/` |

Agent 的一次执行先读取学习状态，通过工具取得实际结果，再形成行动提案。图修改保存在工作副本，经另轮复查及服务端身份、版本和结构检查后提交。执行记录、检查点和新反馈继续供后续任务读取。

算法模块计算建议与提案，业务后端管理授权、版本、事务和持久化。合成案例用于检查机制和边界，实际学习效果需要通过独立使用评价。

## 技术架构

```mermaid
flowchart LR
    U[浏览器] --> W[React / TypeScript]
    W --> A[FastAPI 业务与 Agent 服务]
    A --> B[Python 算法模块]
    A --> M[模型与资料服务]
    A --> D[(SQLite / SQLAlchemy)]
    C[共享 JSON Schema 与 TypeScript 契约] -.-> W
    C -.-> A
    C -.-> B
```

| 目录或入口 | 用途 |
| --- | --- |
| `apps/web` | React、Vite、React Flow 前端，主题、Cloudflare Pages Functions 和浏览器测试。 |
| `apps/api` | FastAPI 后端，身份、会话、Agent、学习记录、存储与 Alembic 迁移。 |
| `algorithms` | 诊断、图修订、证据、规划、资料适配与离线评价。 |
| `packages/contracts` | 前后端及算法共享的 Schema、示例和生成类型。 |
| `content` | 提示模板、资料及私人 Wiki 的内容结构。 |
| `deploy` | 本地启动器、容器、环境变量模板和生产入口。 |
| `scripts`、`tests` | 开发、离线验证与发布工具。 |
| `Dockerfile`、`railway.toml` | Railway 后端构建、启动与健康检查配置。 |

## 本地启动

环境要求为 **Python 3.11、Node.js 24 和 npm**。首次安装依赖需要联网。以下命令在仓库根目录执行。

```sh
git clone https://github.com/Zxt-NWPU/skillsmap.git
cd skillsmap
python -m venv .venv
```

激活虚拟环境，按操作系统选择。

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```sh
# macOS / Linux
source .venv/bin/activate
```

安装依赖、构建前端并启动。

```sh
python -m pip install -r apps/api/requirements.txt
npm --prefix apps/web ci
npm --prefix apps/web run build
python deploy/local/start-review.py --offline --port 8000
```

浏览器打开 **http://127.0.0.1:8000/**。端口被占用时可改为 `--port 8001`，按 Ctrl+C 停止服务。

从 Git 克隆后需要执行前端构建。离线启动器使用 `runtime/storage/review-demo.db`，在新库上初始化结构，自动设置 Python 模块路径。已有库的迁移版本不匹配时，需要先备份并按迁移说明处理。

## 开启真实 AI

把 [本地配置模板](deploy/local/.env.review.example) 复制为 `deploy/local/.env`，填写自己的 `SKILLSMAP_DEEPSEEK_API_KEY`。已有配置可直接核对并补充所需字段。

模板中的主要开关如下，其他配置沿用模板。

```dotenv
SKILLSMAP_AI_PROVIDER=deepseek
SKILLSMAP_AI_ENABLED=true
SKILLSMAP_DEEPSEEK_API_KEY=YOUR_OWN_DEEPSEEK_API_KEY
SKILLSMAP_DEEPSEEK_ALLOW_CALLS=true
SKILLSMAP_ALGORITHM_ADAPTER=member_b_live
SKILLSMAP_SEARCH_PROVIDER=auto
SKILLSMAP_GRAPH_SEARCH_ENABLED=true
SKILLSMAP_RUN_WORKER=true
```

```sh
python deploy/local/start-review.py --ai --port 8000
```

打开 **http://127.0.0.1:8000/**，注册并登录自己的账号，从一个具体目标开始。真实 AI 使用独立的 `runtime/storage/review-ai.db`。发送消息、生成练习、建图和搜索会请求配置的服务，可能产生调用费用；启动阶段仅检查配置就绪情况。

密钥保存在本机或后端环境变量中。配置文件、账号数据库、上传内容和模型权重由使用者自行管理。图片和搜索能力以配置的提供者、权限和实际响应为准。

## 开发与验证

开发前端时，在上述后端运行期间另开终端。

```sh
npm --prefix apps/web run dev
```

浏览器打开 **http://127.0.0.1:5173/**，开发服务器将 `/api` 代理到本机 8000 端口。

现有验证入口如下。

```sh
# 后端、算法、契约和结构检查
python scripts/release/check_delivery.py --suite core

# 前端构建与云代理检查
python scripts/release/check_delivery.py --suite web

# 在运行 Vite 开发服务后，执行拦截式浏览器用例
python scripts/release/check_delivery.py --suite web --browser
```

浏览器用例需要 Playwright Chromium；可在 `apps/web` 目录执行 `npx playwright install chromium`，或通过 `SKILLSMAP_BROWSER_PATH` 指向已有浏览器。使用隔离预览端口时设置 `SKILLSMAP_TEST_URL`，涉及源码导入的夹具另设 `SKILLSMAP_DEV_TEST_URL`。上述离线验证与真实模型联测分别执行。

## 服务器部署

仓库提供 **Cloudflare Pages 前端 + Railway 后端 + SQLite 持久卷** 的部署入口。

| 项目 | 配置 |
| --- | --- |
| Cloudflare Pages 项目根目录 | `apps/web` |
| 前端构建命令与输出 | `npm ci && npm run build`，输出 `dist` |
| Node 版本 | `NODE_VERSION=24` |
| Railway 服务根目录 | 仓库根目录 |
| 后端构建与启动 | 根 `Dockerfile` 和 `railway.toml`，沿用镜像启动命令及平台 `PORT` |
| 数据存储 | 持久卷挂载 `/data`，SQLite 保持单实例 |
| Pages Functions 变量 | `SKILLSMAP_BACKEND_ORIGIN`、`SKILLSMAP_PROXY_SECRET` |
| 后端模型配置 | `SKILLSMAP_DEEPSEEK_API_KEY` 及后端环境变量模板中的启用项 |

Pages 与后端使用一致的代理共享密钥。前端构建依赖 `packages/contracts`，部署时保留仓库完整目录关系。模型密钥和共享密钥在服务端配置，使用环境变量模板填写。

[完整部署步骤](docs/部署运维/Cloudflare与Railway部署.md) · [Railway 变量模板](deploy/environments/railway.env.example) · [Pages 变量模板](deploy/environments/cloudflare.env.example)

其他服务器可沿用 Dockerfile 构建后端镜像，并配置反向代理、HTTPS 和持久存储。升级数据库前先备份，按 [部署与迁移说明](docs/部署运维/README.md) 核对版本。
