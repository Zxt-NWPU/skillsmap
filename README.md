# SkillsMap

SkillsMap 是根据个人目标、当前能力和学习边界动态生成、持续扩展的技能地图 Web 项目。

当前已有 React/TypeScript 前端和 FastAPI/PostgreSQL 业务后端，运行方式见 [本地全栈运行](docs/部署运维/本地全栈运行.md)。v0.10 的四主题主工作台直接使用账号地图、记录和视图，提供候选审阅与回退；免登录演示保留独立浏览器存储。v0.10.1 生成可选 mock、B 离线适配或显式开发模型；本机 Gemma 已通过一次合成链路。本地新增固定 GLM 图文答疑与 Tavily 基础搜索接入（[说明](docs/部署运维/免费多模态AI与基础搜索接入.md)）；来源独立复核、正式测评仍未接入，不将研究候选视为已验证成果。

v0.11新增 [目标澄清与确认](docs/前端设计/目标澄清与确认流程.md)：账号交流草稿可保存与恢复，用户确认后再创建目标并生成候选。后台需迁移至0003；规则澄清和显式模型入口分别标记，本轮真实HTTP验收使用独立SQLite临时库，PostgreSQL及真实目标模型仍待联调。

- [共享接口契约评审稿](packages/contracts/README.md)
- [业务后端实施方案](docs/架构设计/业务后端实施方案.md)
- [需求与设计基线](docs/设计阶段/SkillsMap产品设计理念.md)
- [目录与命名规范](docs/开发协作/项目结构与命名规范.md)
- [Git 协作规范](docs/开发协作/Git协作规范.md)
- [团队同步检查记录](docs/开发协作/团队同步检查记录.md)
- [全部目录职责](docs/开发协作/目录职责清单.md)
- [完整项目树](docs/开发协作/完整项目树.txt)
- [讨论记录](docs/设计阶段/SkillsMap设计理念讨论稿.md)
- [算法设计交接模板](docs/算法设计/算法设计交接模板.md)
- [前端组件与原型参考](docs/前端设计/参考资料/README.md)
- [主题接入规范](docs/前端设计/主题开发与接入规范.md)
- [成员星系主题与 AI 分屏](docs/前端设计/主题融合与Agent分屏.md)
- [账号主工作台接入](docs/前端设计/账号主工作台接入.md)
- [C8 完整选题与算法设计](docs/算法设计/C8_SkillMap完整选题设计.md)
- [C8 论文与公开代码资料集合](docs/选题阶段/C8相关论文与开源资料集合.md)
- [三篇本地论文与来源说明](docs/资源资料/README.md)
- [两人任务分工](docs/开发协作/两人任务分工.md)

前端放 `apps/web/`，业务后端放 `apps/api/`，算法实现和实验放 `algorithms/`，共享契约放 `packages/contracts/`。所有团队成员遵守 [AGENTS.md](AGENTS.md)。

恢复缺失目录可运行 `python scripts/dev/bootstrap_structure.py`；脚本不覆盖现有 README，不安装依赖。
