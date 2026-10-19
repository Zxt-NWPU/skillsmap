"""Create the documented SkillsMap directory skeleton without overwriting files."""

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DIRECTORIES = {
    "apps/api/migrations": "显式数据库迁移与 Alembic 配置，不在服务启动时隐式建表。",
    "apps/api/migrations/versions": "冻结的数据库版本迁移；已执行版本不得修改。",
    "apps": "可部署应用。Web 和业务后端分别维护，算法研究放在 algorithms。",
    "apps/web": "Web 应用。后续在此初始化前端工程，依赖清单和构建配置也放在这里。",
    "apps/web/public": "直接按 URL 访问的 favicon 等静态文件；界面图片优先放 src/assets。",
    "apps/web/functions": "Cloudflare Pages Functions；仅 API 经过服务器代理，密钥不进入前端。",
    "apps/web/functions/api": "同源 API 转发、代理身份与流式正文；不自动重试模型或写请求。",
    "apps/web/src": "前端源代码。按业务功能组织，避免所有页面逻辑集中在一个组件。",
    "apps/web/src/app": "应用入口、路由、全局提供方与页面布局；具体业务逻辑放 features。",
    "apps/web/src/features": "业务模块。跨模块复用代码放 shared，各模块对外暴露明确入口。",
    "apps/web/src/features/auth": "注册、登录、会话与账号界面。",
    "apps/web/src/features/goals": "目标输入、澄清、学习边界与实践目标转换。",
    "apps/web/src/features/skill-map": "领域树切换、多尺度画布、节点关系、布局、展开动效及路线展示。",
    "apps/web/src/features/learner": "共享能力、用户自述、学习进度与个人历史。",
    "apps/web/src/features/resources": "外部资源卡片、分类、筛选、关联章节与推荐理由。",
    "apps/web/src/features/tutor": "站内答疑、用户讲解偏好与学习进展对话。",
    "apps/web/src/features/assessment": "主动自查、AI 检查邀请、作答与问题反馈。",
    "apps/web/src/features/graph-changes": "用户及 AI 扩展的差异预览、接受、否决与退回。",
    "apps/web/src/shared": "跨业务模块的组件、API、工具与类型；业务专用代码留在对应 features。",
    "apps/web/src/shared/components": "通用按钮、弹窗、面板等基础组件。",
    "apps/web/src/shared/api": "业务 API 客户端与请求适配；浏览器端不保存模型密钥。",
    "apps/web/src/shared/hooks": "跨模块复用的前端 hooks。",
    "apps/web/src/shared/lib": "无业务归属的复用工具。",
    "apps/web/src/shared/types": "前端展示类型和共享契约的类型适配；不另定义冲突的协议。",
    "apps/web/src/assets": "随前端构建的图片、图标、字体等授权素材。",
    "apps/web/src/styles": "通用结构和账号基础样式；主题专属皮肤放 src/themes。",
    "apps/web/src/themes": "正式主题唯一目录；配置自动注册、主题类型与公共样式入口。",
    "apps/web/src/themes/game": "游戏天赋图皮肤配置、配色及节点字体；公共布局放 shared/atlas.css。",
    "apps/web/src/themes/water": "浅绿皮肤配置、配色、水面及旧兼容样式；主应用使用共享 atlas 布局。",
    "apps/web/src/themes/galaxy": "知识星空配置与配色。",
    "apps/web/src/themes/cosmos": "成员粒子星系渲染、配色及游戏外壳适配；保留来源和降级。",
    "apps/web/src/themes/lumen": "光迹知识剧场：共享atlas外壳、知识光场与主题专属视觉；不分叉业务。",
    "apps/web/src/themes/lumen/assets": "光迹主题自托管字体、来源哈希和许可证；禁止来源不明素材。",
    "apps/web/src/themes/shared": "统一 atlas 外壳几何、跨主题表面、工作台页面、主题锁定过渡与 Agent 分屏样式。",
    "apps/web/src/themes/templates": "不参与运行时注册的主题生成模板。",
    "apps/web/scripts": "工程内主题生成等开发工具。",
    "apps/web/tests": "前端单元和组件测试；跨应用端到端测试放根 tests/e2e。",
    "apps/api": "业务后端工程。负责账号、持久化、授权、业务流程与算法集成。",
    "apps/api/src": "后端源码根目录。",
    "apps/api/src/skillsmap": "候选 Python 包名 skillsmap；框架尚未确定。",
    "apps/api/src/skillsmap/api": "HTTP 路由、请求校验和响应适配，不在路由内训练算法。",
    "apps/api/src/skillsmap/services": "目标、树、状态、资源、自查、对话及变更的业务编排。",
    "apps/api/src/skillsmap/models": "业务实体与持久化模型；外部协议以 packages/contracts 为准。",
    "apps/api/src/skillsmap/repositories": "数据读写接口与实现，避免算法直接操作生产数据库。",
    "apps/api/src/skillsmap/integrations": "算法适配、模型 API、搜索与资源提供方；内部资料库只预留边界。",
    "apps/api/src/skillsmap/core": "配置、身份授权、错误处理、日志等后端基础能力。",
    "apps/api/migrations": "数据库迁移，必须版本化，禁止只靠手改数据库结构。",
    "apps/api/tests": "后端业务、授权与持久化测试。",
    "algorithms": "算法团队工作区。方法说明放 docs/算法设计，实现在此；不与业务后端混放。",
    "algorithms/src": "可被业务适配层调用的算法源代码。",
    "algorithms/src/skillsmap_algorithms": "算法 Python 包，暴露稳定输入输出，避免绑定 Web 框架。",
    "algorithms/src/skillsmap_algorithms/experimental": "无需训练的受控算法实验；结果为提案，训练型模型按用户要求暂缓。",
    "algorithms/src/skillsmap_algorithms/goal_understanding": "目标、学习边界及已有基础理解。",
    "algorithms/src/skillsmap_algorithms/wiki_compilation": "来源整理、Wiki 编译、互链与增量知识维护。",
    "algorithms/src/skillsmap_algorithms/graph_generation": "三类关系的图生成、结构和语义校验。",
    "algorithms/src/skillsmap_algorithms/learner_modeling": "共享能力状态、误区与证据建模。",
    "algorithms/src/skillsmap_algorithms/assessment": "检查题生成、选择、答案评价及诊断。",
    "algorithms/src/skillsmap_algorithms/planning": "从当前能力到目标的路线与实践目标规划。",
    "algorithms/src/skillsmap_algorithms/resource_ranking": "资源类型、质量、难度判断与适配排序。",
    "algorithms/src/skillsmap_algorithms/graph_evolution": "按需扩展、节点对齐、合并拆分与增量修订。",
    "algorithms/baselines": "有来源说明的基线和适配，不能冒充原论文完整复现。",
    "algorithms/experiments": "可复现实验入口及实验编排，不保存大体积结果。",
    "algorithms/configs": "模型与实验配置，不含凭据；文件记录 seed 和版本等条件。",
    "algorithms/evaluation": "指标、评估协议与评分脚本。",
    "algorithms/notebooks": "探索分析 notebook；关键生产逻辑迁入 src，避免只存在 notebook 中。",
    "algorithms/tests": "算法接口、机制及实现测试。",
    "packages": "跨应用共享包与规范。",
    "packages/contracts": "前后端与算法接口的唯一共享契约位置；正式字段经团队约定后在此定义。",
    "packages/contracts/schemas": "图、节点、关系、目标、资源、状态、检查、变更等 JSON Schema。",
    "packages/contracts/api": "HTTP API 定义与算法调用协议。",
    "packages/contracts/events": "学习事件、生成状态与图变更事件协议。",
    "packages/contracts/examples": "可校验的协议示例，与具体用户数据隔离。",
    "content": "可提交、合法复用的内容模板与来源目录；用户运行时资料不放这里。",
    "content/sources": "来源元数据目录与采集规范，不批量提交版权不明的课程、视频或论文全文。",
    "content/wiki": "Wiki 的约定、模板与去个人化示例，不充当固定领域课程树。",
    "content/wiki/templates": "节点词条、来源、误区、学习总结等 Wiki 模板。",
    "content/wiki/examples": "去个人化且标明来源的 Wiki 示例。",
    "content/prompts": "版本化提示词及其用途说明，不在文档中复制另一份生产提示词。",
    "data": "数据输入和中间结果区域。真实用户数据、未授权内容和大型数据不提交 Git。",
    "data/fixtures": "小型可提交的测试与演示输入，模拟记录明确标注。",
    "data/raw": "原始研究数据；只读处理，实际文件默认 Git 忽略。",
    "data/processed": "清洗、标注、划分后的研究数据；实际文件默认 Git 忽略。",
    "artifacts": "程序与实验产物，和源代码、正式报告分离，默认不提交实际生成物。",
    "artifacts/models": "模型权重、检查点和校准文件。",
    "artifacts/reports": "自动生成的实验表、原始指标、测试报告。经整理的结论放 docs。",
    "artifacts/figures": "自动生成的图表。正式文档使用的精简图片复制到 docs/assets。",
    "artifacts/exports": "代码、地图、报告等导出产物和打包候选。",
    "runtime": "仅本地运行的数据库、用户 Wiki、会话和缓存，不提交实际内容。",
    "runtime/storage": "开发环境持久化数据库、用户上传及私有 Wiki；生产路径由配置指定。",
    "runtime/logs": "运行日志，避免记录密钥与不必要个人内容。",
    "runtime/cache": "搜索、模型和资源元数据缓存，可再生成。",
    "tests": "跨包和跨应用验收测试，模块内部测试放各工程内。",
    "tests/contracts": "共享 schema、示例与 API 的兼容性测试。",
    "tests/integration": "账号、业务后端、算法和持久化的联调测试。",
    "tests/e2e": "浏览器端到端核心流程与撤回测试。",
    "tests/performance": "大图缩放展开、渲染和生成延迟验证。",
    "scripts": "可复用开发、数据与发布脚本，不存临时实验结果。",
    "scripts/dev": "初始化、检查和本地开发辅助脚本。",
    "scripts/data": "合法数据导入、去标识化、预处理脚本。",
    "scripts/release": "版本打包与发布辅助脚本。",
    "deploy": "Cloudflare Pages 前端、Railway 后端与持久 SQLite 的部署配置及本地启动。",
    "deploy/local": "本地服务启动和环境模板。",
    "deploy/containers": "后端白名单镜像、单实例云启动与备份恢复；原 PostgreSQL 编排保留。",
    "deploy/environments": "开发、测试、生产的非敏感配置模板，实际凭据放环境变量或部署平台。",
    "docs": "项目文档总入口。正式需求、设计、验证与参赛材料按类别存放。",
    "docs/选题阶段": "已有历史选题与资料，保持原文件名；冲突时以当前需求基线为准。",
    "docs/设计阶段": "当前需求基线和讨论记录；SkillsMap产品设计理念.md 是唯一需求正文。",
    "docs/架构设计": "系统边界、数据模型、接口说明和架构决策；机器契约放 packages/contracts。",
    "docs/架构设计/decisions": "编号 ADR：0001-topic-name.md。",
    "docs/前端设计": "页面信息结构、地图交互、设计变量、动效与原型说明。",
    "docs/前端设计/参考资料": "前端图组件仓库、官方交互示例、游戏技能树视觉参考与原型制作路线；保存链接及适用说明。",
    "docs/算法设计": "算法团队的方法、来源、原创机制、接口、实验与局限。",
    "docs/测试验收": "验收清单、协议、正式测试结论与失败案例。",
    "docs/开发协作": "目录规则、命名规范、协作流程、分工和变更规范。",
    "docs/部署运维": "环境、启动、发布、备份恢复与运维说明。",
    "docs/资源资料": "论文、竞品和资源调研的新资料；已有选题资料不移动。",
    "docs/assets": "正式文档使用的小型图片、图表和图稿，按文档主题设子目录。",
    "docs/比赛材料": "比赛材料总入口。复用统一项目基线，每个赛事单独存规则与提交稿。",
    "docs/AIC": "本届AIC视频、答辩与技术报告制作入口；正式提交件另做匿名核验。",
    "docs/AIC/video": "视频分镜、旁白、录制账号操作和真实素材索引，不存账号凭据。",
    "docs/AIC/ppt": "答辩逐页内容、讲稿和问答；正式提交导出PDF。",
    "docs/AIC/report": "当前就绪审查、技术方案正文和可举证的算法功能主张。",
    "docs/AIC/data": "可公开的无身份合成演示数据、参考结果和独立核对脚本。",
    "docs/AIC/data/screenshots": "本机真实界面素材的索引和构图说明；图片及原始过程不提交仓库。",
    "docs/比赛材料/templates": "申报、说明书、算法报告、演示脚本等通用模板。",
    "docs/比赛材料/2026": "2026 年赛事材料；后续按年份建立对应目录。",
    "docs/比赛材料/2026/aic": "AIC 规则快照、要求映射、申报稿与提交清单；不预设官方截止日期。",
    "docs/比赛材料/2026/software-innovation": "软创相关材料；待正式赛事名称明确后在 README 记录，目录别名保持稳定。",
}


def main() -> None:
    created = 0
    for relative, purpose in DIRECTORIES.items():
        folder = ROOT / relative
        folder.mkdir(parents=True, exist_ok=True)
        readme = folder / "README.md"
        if not readme.exists():
            readme.write_text(
                f"# {relative}\n\n{purpose}\n\n"
                "目录与命名规则以 [项目结构与命名规范]("
                + Path(os.path.relpath(
                    ROOT / "docs/开发协作/项目结构与命名规范.md", folder
                )).as_posix()
                + ") 为准。当前目录为结构骨架，README 不代表对应功能已实现。\n",
                encoding="utf-8",
            )
            created += 1
    guide = ROOT / "docs/开发协作/目录职责清单.md"
    rows = ["# 目录职责清单", "", "由 scripts/dev/bootstrap_structure.py 的目录清单生成。",
            "每一项均已实际创建，README 用于保留空目录并说明用途。", "",
            "| 目录 | 必须放置的内容 |", "|---|---|"]
    rows.extend(f"| `{path}/` | {purpose} |" for path, purpose in DIRECTORIES.items())
    guide.write_text("\n".join(rows) + "\n", encoding="utf-8")
    tree_path = ROOT / "docs/开发协作/完整项目树.txt"
    tree_path.touch(exist_ok=True)
    lines = ["skillsmap/"]
    public_paths = set()
    for item in subprocess.check_output(['git','ls-files','--cached','-z'],cwd=ROOT).decode('utf-8').split('\0'):
        if item:
            path = Path(item)
            public_paths.add(path.as_posix())
            public_paths.update(parent.as_posix() for parent in path.parents)

    def walk(folder: Path, prefix: str = "") -> None:
        entries = sorted(
            (entry for entry in folder.iterdir()
             if entry.relative_to(ROOT).as_posix() in public_paths and not entry.name.startswith(".") and entry.name not in {"node_modules", "__pycache__", "dist", "build", "coverage"}),
            key=lambda entry: (not entry.is_dir(), entry.name.casefold()),
        )
        for index, entry in enumerate(entries):
            last = index == len(entries) - 1
            lines.append(prefix + ("└── " if last else "├── ")
                         + entry.name + ("/" if entry.is_dir() else ""))
            if entry.is_dir():
                walk(entry, prefix + ("    " if last else "│   "))

    walk(ROOT)
    tree_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Verified {len(DIRECTORIES)} directories; created {created} README files; refreshed tree.")


if __name__ == "__main__":
    main()
