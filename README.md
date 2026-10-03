# SkillsMap

SkillsMap 是根据个人目标、当前能力和学习边界动态生成、持续扩展的技能地图 Web 项目。

当前已有可运行的 React/TypeScript 前端原型，运行方式见 [前端说明](apps/web/README.md)。生成、讲解与自查目前均为模拟，进度仅保存在浏览器；业务后端和真实算法尚未接入。算法方案由算法团队编写，不将研究候选视为已实现。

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
- [C8 完整选题与算法设计](docs/算法设计/C8_SkillMap完整选题设计.md)
- [C8 论文与公开代码资料集合](docs/选题阶段/C8相关论文与开源资料集合.md)
- [三篇本地论文与来源说明](docs/资源资料/README.md)
- [两人任务分工](docs/开发协作/两人任务分工.md)

前端放 `apps/web/`，业务后端放 `apps/api/`，算法实现和实验放 `algorithms/`，共享契约放 `packages/contracts/`。所有团队成员遵守 [AGENTS.md](AGENTS.md)。

恢复缺失目录可运行 `python scripts/dev/bootstrap_structure.py`；脚本不覆盖现有 README，不安装依赖。
