# data/fixtures

小型可提交的测试与演示输入，模拟记录明确标注。成员 B 描述型案例按 `case_family` 分组；可运行的规划/Wiki 对照快照位于 `member-b-core-benchmark-v1.json`。所有手写相关性与预期均待领域专家复核，不能用作学习收益或领域正确率证据。非标准 owner replay 输入由其所属实验入口验证，不由公共 envelope validator 伪标通过。

现有 `skillsmap-demo.json` 仍是前端交互 demo，不能混为研究数据。B 案例及来源分类、冻结划分协议见 `docs/算法设计/数据与评测协议.md`。一条命令运行基线比较：`python algorithms/evaluation/run_core_benchmark.py`。
# Member B graph cases

member-b-graph-cases.json contains synthetic executable replay inputs,
contract-shaped candidates and expected outcomes for graph identity,
prerequisite groups, target boundaries, source gaps and local-edit ranking.
Each revision case declares the same candidate pool used by all benchmark
methods and a per-case candidate budget. The positive local-expansion case
contains both an unrelated first proposal and a review-pending local refinement
as a positive preview control.

The fixtures are not external domain evidence or expert-reviewed ground
truth. Their mock outputs must remain semantic=pending. Open-domain examples
include a sports-training-data target as well as the original data and web
cases.
