# algorithms

算法团队工作区。方法说明放 docs/算法设计，实现在此；不与业务后端混放。

2026-10-12新增[无需训练的实验算法](src/skillsmap_algorithms/experimental/README.md)：概率主动诊断、两步规则MPC、多尺度展开和Wiki规则策略比较。用户已要求暂不实现需要数据训练的算法，Mamba混合能力模型、扩散候选和数据拟合模型均后置。当前原型不影响既有基础入口。

目录与命名规则以 [项目结构与命名规范](../docs/开发协作/项目结构与命名规范.md) 为准。成员 B 已提供目标澄清、资料候选图、增量修订、固定题评分、范围证据账本、单步规划、资源匹配和 Wiki 提案的透明基线。算法只返回结果与提案，不直接写业务数据库。

从仓库根目录运行基本模块流程：

```powershell
python -m pip install -r tests/contracts/requirements.txt
python algorithms/evaluation/run_basic_smoke.py
python -m unittest discover -s algorithms/tests -t algorithms
python algorithms/evaluation/run_core_benchmark.py
```

基本流程的 14 项检查使用手写任务、模拟业务审核及模拟作答观测，覆盖正常与降级路径；不是网页验收、真实模型生成或用户学习效果证明。具体交付范围与未完成项见 [成员 B 基本功能验收](../docs/算法设计/成员B基本功能验收.md)。
