# algorithms/configs

模型与实验配置，不含凭据；文件记录数据划分、预算假设、seed 和版本等条件。

配置声明哪些方法待比较，不表示已运行。无实测成本不填入估算值。

`assessment-objective.json` 保存四道已编写客观题及服务端私有评分规则；与 `assessment-frontend.json` 的十二道受限代码题共同用于本地练习。公开 Check 不包含私有答案或 criteria。

`active-diagnosis-benchmark.json`：8个手工冻结诊断决策场景，仅供计算和排重验算，不含真实学习数据。
