# 无需训练的实验算法

2026-10-12。对应REQ-005、008、011、012、015、018。按用户最新要求，当前仅实现无需数据训练的方法：Mamba混合能力模型、扩散候选及数据拟合的动作效果/耗时/校准模型暂缓。本轮新增的神经模型、训练脚本和合成训练夹具已撤下，不改变旧有软证据BKT基线。

后续已完成[公开数据与路线来源核查](../../../../docs/算法设计/公开学习数据与技能路线来源核查.md)。发现候选数据不等于原始文件、条款和标签已满足；当前仍未恢复训练型代码。

所有入口使用内部研究协议，只产生实验提案，不写数据库、调用云模型或修改学习证据。生产模块、共享契约及现有前端保持原入口；这些原型尚未接入产品。

## 实际实现

| 模块 | 实现的计算 | 验证边界 |
|---|---|---|
| diagnosis.py | 显式二元观测模型下的后验、期望熵下降、路线决定变化和时间排序 | 精确于声明的概率模型；参数由调用者指定、未校准；零信息不主动推荐。观测更新与反馈后的学习转移分开 |
| rollout.py | 有界两步结果分支推演、all/any先修、时间/调用/节点预算、风险代理硬限制、只执行第一步 | 规则转移由调用者明确提供；假设状态不进入能力账本。提供同池同条件同转移模型的单步比较器，无全局最优或真实收益保证 |
| expansion.py | 现有完整图补丁硬校验后，按目标/证据缺口/可检查性/成本排序 | 从共享补丁实际计算新增节点；版本和硬关系失败不得放行；语义pending继续pending |
| wiki_policy.py | 对人工/规则给定候选，在冻结validation案例比较，保存指纹及回退依据 | 不从经验训练策略、不读取test标签选择策略；机械预期不是独立领域审核。A负责当前Wiki引用、授权、版本事务和采用 |

这不是相关论文的完整复现或已经验证的新研究结论。大语言模型继续使用既有WorkBuddy路径，本包不新增模型或搜索依赖。

## 最小内部输入

从仓库根目录设置`PYTHONPATH=algorithms/src;algorithms;algorithms/tests;apps/api/src;apps/api/tests;.`。输入格式是内部实验协议，不能直接作为公共API或浏览器可信载荷。

`rank_diagnostic_checks`需要priors、target_capability_ids、minutes_remaining及checks；每题需capability_id、guess、slip、minutes。reliability是声明的观测噪声假设，不是模型自报置信度。返回的信息增益不证明真实诊断收益。

`plan_two_steps`需要capability_ids、target_ids、supported_ids、budgets及actions。每动作明确给出requires_all、requires_any分组、成本及总概率为1的outcomes；每结果的adds仅表示推演假设。risk_limit约束的是声明的风险代理，不是统计置信上界。`plan_one_step`共享相同候选与硬条件，是实验比较器，不冒充既有生产规划器。收到实际结果后，宿主重新构造快照，执行权限独立核验。

`rank_expansions`直接接goal、graph和共享PatchCandidate；候选另附内部排序信号和估计时间。版本、结构及关系硬失败不能用高分放行，选中的提案仍需原授权/审核/事务链。

`compare_wiki_policies`接当前策略、caller授权的Wiki条目ID、人工/规则候选和validation_cases。每个策略由issue到action/引用/耗时的显式数据表构成，不执行代码。无逐例退步且效果代理改善或同通过数降低负担时，才输出待审提案；失败保留旧策略。当前引用状态、账号、签名、同意与并发版本由A重新核验。原始学习事件不能直接作为公共策略输入。

## 软件验证

```powershell
$env:PYTHONPATH='algorithms/src;algorithms;algorithms/tests;apps/api/src;apps/api/tests;.'
python -m unittest tests.test_experimental_policies -v
python -m unittest discover -s algorithms/tests -t algorithms
```

测试使用明确合成的参数、图、检查和策略案例，验证公式、不变量及失败边界，不计算真人学习收益。两步对照包含单步偏好直接尝试、两步选择先修再进阶的反例，并覆盖预算不足和不可满足条件。

概率参数暂不做数据拟合，不输出已校准成功率。后续训练启用条件仍见[帮助感知能力模型研究条件](../../../../docs/算法设计/帮助感知能力模型研究条件.md)。Wiki完整业务接入及可信跨目标证明仍按[当前交接](../../../../docs/算法设计/B本轮修改与A接入交接.md)由A接续。
