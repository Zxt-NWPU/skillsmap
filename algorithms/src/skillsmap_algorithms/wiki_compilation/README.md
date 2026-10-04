# algorithms/src/skillsmap_algorithms/wiki_compilation

确定性编译显式候选为可复核 Wiki 变更建议，区分私有事件引用和知识来源引用，并保留冲突、更正和版本。

入口为 `api.compile_wiki(context)`。它不写数据库，模型错因只作待复核假设。内部字段见 [算法交接](../../../../docs/算法设计/规划与Wiki算法交接.md)。
