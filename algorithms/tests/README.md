# algorithms/tests

算法接口、机制及实现测试。测试框架使用 Python 标准库 `unittest`；图与共同契约校验依赖 `jsonschema`，可运行 `python -m pip install -r tests/contracts/requirements.txt` 安装已有契约测试依赖。

无需训练的实验算法检查见test_experimental_policies.py，覆盖观测后验、零信息、两步预算/all/any/风险限制、图版本和Wiki验证集边界。按用户最新要求，训练模型代码和神经测试暂不保留；这些模拟测试不代表真实能力预测或学习收益。

运行：`python -m unittest discover -s algorithms/tests -t algorithms -v`（从仓库根目录，测试包会添加本地 source-layout 路径）。实际算法基线比较和消融另运行 `python algorithms/evaluation/run_core_benchmark.py`；只做协议审计仍可运行 `python algorithms/evaluation/audit_fixtures.py`。

基本模块串联与降级流程：`python algorithms/evaluation/run_basic_smoke.py`。回归检查覆盖 CSS token 边界、不可信评分不能形成验证能力、子实验异常传播、图修订预期失败退出码及完整结构化目标的确认。

`test_active_diagnosis.py`：信息增益/负担/排重、概率矩阵合法性、结构范围及保护不变量。
