<div align="center">

<img src="docs/assets/showcase/hero.png" alt="学有所程 — 知识与能力协同演化引擎" width="100%" />

### 一张会随学习更新的技能地图

从说出目标，到理解知识、动手练习，再根据反馈调整下一步。

**[在线体验](https://skillsmap-5ht.pages.dev/)** &nbsp; · &nbsp; **[观看演示](https://github.com/Zxt-NWPU/skillsmap/blob/main/docs/assets/showcase/demo.mp4)** &nbsp; · &nbsp; **[功能介绍](#跟着一次学习过程看功能)** &nbsp; · &nbsp; **[本地运行](#本地运行)** &nbsp; · &nbsp; **[算法与实现](#让学习持续下去的机制)**

</div>

---

## 先看它怎样工作

[![学有所程运行演示，点击观看完整视频](docs/assets/showcase/preview.gif)](https://github.com/Zxt-NWPU/skillsmap/blob/main/docs/assets/showcase/demo.mp4)

<p align="center"><strong><a href="https://github.com/Zxt-NWPU/skillsmap/blob/main/docs/assets/showcase/demo.mp4">观看完整演示 · 2 分 04 秒</a></strong> &nbsp; / &nbsp; <a href="https://github.com/Zxt-NWPU/skillsmap/raw/refs/heads/main/docs/assets/showcase/demo.mp4">下载 MP4</a></p>

学有所“程”（Zhituvia）是一款面向自主学习的 Web 应用。你可以告诉它想完成什么、已经会什么、每天能学多久。Agent 会围绕这个目标组织知识、追问基础，并把资料、答疑、练习和学习记录关联到一张可以继续调整的地图上。

演示以“理解并应用大模型”为例，展示目标设置、技能地图、Transformer 节点、短题、个人记忆，以及局部改图后的版本恢复。下面按实际使用顺序介绍。

## 跟着一次学习过程看功能

### 说清目标，让学习有一个具体起点

“想学人工智能”可以进一步变成“理解 Transformer，能够解释注意力机制”。系统会结合目标范围、当前基础和可用时间组织学习内容。你可以补充已经学过的知识，也可以在对话中修正目标。

地图中的节点表示知识，连线区分组成、先修与发展应用关系。例如，注意力机制和位置编码是 Transformer 需要展开学习的内容；机器学习与深度学习则提供先修基础。选择节点后，可以继续查看资料或围绕它提问。

![学习地图与当前节点，来自完整演示 42 秒](docs/assets/showcase/skill-map.webp)

### 在地图与层级视图之间切换

探索地图帮助你看清知识之间的联系，层级视图方便梳理学习结构。需要深入时，展开节点包含的知识点；需要整体安排时，回到目标及其先修关系。两种视图读取同一份学习内容。

知识图会随着反馈逐步展开。已有节点的身份继续保留，相关资料和历史记录可以跟着节点继续使用。

![层级结构展开后的学习路线，来自完整演示 50 秒](docs/assets/showcase/hierarchy.webp)

### 点进一个知识点，接着读、问、练

节点将相关资料、答疑与练习放在同一个学习上下文里。打开 Transformer，可以查看课程与文档，再围绕当前知识提出问题。对话支持 Markdown、代码和公式，图片输入取决于配置的模型能力。

短题有独立的答题界面，文本小作品保存原任务、提交内容和反馈。学习者可以回看自己当时写了什么、获得了什么帮助，再决定继续练习还是补学基础。

| 查看节点资料 | 完成一次短题 |
| :---: | :---: |
| ![Transformer 节点及课程资料](docs/assets/showcase/node-resources.webp) | ![Transformer 短题答题界面](docs/assets/showcase/practice.webp) |

### 把学过的内容留下来，也把变化记录下来

个人记忆保留目标、基础、困难和偏好，并关联原句与来源。再次讨论同一问题时，系统可以找回相关经历，让讲解接上之前的基础。学习足迹则集中保存原题、原答、作品、帮助条件和反馈。

发现薄弱点后，Agent 可以围绕已有节点提出局部修改。你可以预览图的变化、查看版本，或恢复之前的结构。结构恢复与学习记录分别处理，过去的作答继续留在历史中。

| 个人记忆与学习证据 | 学习记录与地图版本 |
| :---: | :---: |
| ![个人能力与证据界面](docs/assets/showcase/learning-memory.webp) | ![学习与图调整历史](docs/assets/showcase/learning-history.webp) |

<sub>以上画面取自项目演示视频。演示中的模拟检查沿用界面原有标记；自述、帮助下表现和独立证据按各自条件记录。</sub>

### 把下一步安排进自己的时间

路线沙盘根据先修关系和时间预算预览任务安排，容纳不下的内容顺延。目标冲刺帮助持续跟进任务，能力盲区汇集需要关注的薄弱点，跨目标知识桥用于发现已有学习经历与新目标之间的联系。

个人 Wiki 用于持续整理资料，完整学习记录可以导出。五种主题——游戏天赋图、浅绿水面、知识星空、粒子星系和光迹知识剧场——共用业务组件，可在右上角切换；界面支持分屏与手机适配。

## 让学习持续下去的机制

每次交流都读取当前目标、地图、记忆和学习证据。模型基于工具返回的实际结果提出行动，业务服务负责校验和保存，新的结果再供下一轮读取。

```mermaid
flowchart LR
    S[读取学习状态] --> T[工具计算与检索]
    T --> P[模型提出教学或改图方案]
    P -->|改图| R[工作副本与另轮复查]
    P -->|其他行动| C[服务端校验并保存]
    R --> C
    C --> S
    T -.具体问题反馈.-> P
```

| 机制 | 对学习过程的作用 | 实现入口 |
| --- | --- | --- |
| 主动诊断 | 结合预期信息增益、重要性和回答耗时，选择更有助于了解基础的追问。 | [问题选择](algorithms/src/skillsmap_algorithms/active_diagnosis/api.py) |
| 相关记忆检索 | 使用 BM25 式评分，在预算内选取完整记录，保留原句和来源。 | [个人记忆](apps/api/src/skillsmap/services/personal_memory.py) |
| 范围证据与内容指纹 | 结合实际作答、帮助条件及知识范围，核对旧反馈是否仍适用。 | [作答证据](apps/api/src/skillsmap/services/practice_evidence.py) |
| 局部图修订 | 以已有节点为锚点，检查修改范围、依赖和版本，保留其他结构与历史关联。 | [增量修订](algorithms/src/skillsmap_algorithms/graph_evolution/api.py) |
| 先修与预算规划 | 处理必要条件、可替代分支和共享先修，再安排时间段。 | [任务安排](algorithms/src/skillsmap_algorithms/planning/focus_slots.py) |
| 资料适配排序 | 综合目标范围、资料覆盖和难度等信号选择候选资料。 | [资料排序](algorithms/src/skillsmap_algorithms/resource_ranking/api.py) |

后台任务保存运行状态与检查点，刷新页面后可以继续查看。图命令先在工作副本中处理，经身份、版本与结构检查后提交。[Agent 任务实现](apps/api/src/skillsmap/services/agent_tasks.py) · [完整学习足迹](apps/api/src/skillsmap/services/learning_footprints.py)

## 选择你的使用方式

| 方式 | 如何开始 |
| --- | --- |
| 测试展示网站 | [打开网页](https://skillsmap-5ht.pages.dev/)，游客示例用于浏览地图和已有记录；网站 AI 能力由服务端配置。 |
| 本地离线体验 | 安装依赖后使用 `--offline`，查看示例地图与交互。浏览器本地体验与账号数据分别保存。 |
| 本地真实 AI | 填写自己的模型服务密钥，使用 `--ai`，注册账号后创建目标、对话和练习。 |

本地账号数据保存在 SQLite，重启后继续使用。普通练习和帮助下表现保留其来源与条件，正式能力复用依据对应范围和独立核验规则判断。合成测试用于验证机制，实际学习效果由独立使用评价衡量。

## 本地运行

<details open>
<summary><strong>安装依赖并启动离线体验</strong></summary>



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

</details>

<details>
<summary><strong>配置 DeepSeek，开启真实 AI</strong></summary>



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

</details>

## 开发与验证

<details>
<summary><strong>前端开发、构建与离线测试命令</strong></summary>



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

</details>

## 服务器部署

<details>
<summary><strong>Cloudflare Pages + Railway 部署参数</strong></summary>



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

</details>

## 项目结构

前端使用 React、TypeScript、Vite 与 React Flow。后端以 FastAPI、SQLAlchemy 和 Alembic 管理业务与持久化，纯 Python 算法通过共享契约与业务服务协作。

```text
skillsmap/
├── apps/web/             网页、主题、Pages Functions 与浏览器测试
├── apps/api/             身份、会话、Agent、学习记录和数据库迁移
├── algorithms/           诊断、图修订、证据、规划与资料适配
├── packages/contracts/   共享 Schema、示例及 TypeScript 类型
├── content/              提示模板、资料与 Wiki 内容结构
├── deploy/               本地启动器、容器与环境变量模板
├── scripts/              开发、验证与发布工具
└── tests/                契约和集成测试
```

前端 **0.17.1** · 共享契约 **0.2.41** · 数据库迁移 **0010**。技术标识为 `skillsmap`。
