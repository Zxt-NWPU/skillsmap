# tests/contracts

共享 schema、示例与 API 的兼容性测试。

目录与命名规则以 [项目结构与命名规范](../../docs/开发协作/项目结构与命名规范.md) 为准。当前有评审定义或验证实现，运行服务与算法仍未接入。

# 验证命令

```sh
python -m pip install -r tests/contracts/requirements.txt
python -m unittest discover -s tests/contracts -v
python scripts/dev/generate_contract_types.py --check
```

contract_validation.py 只验证字段/格式、ID、来源引用和无条件必要先修/组成环，不是算法语义校验或数据库事务测试。test_contracts.py 检查正常/非法样例、伪造评分/用户字段、作业结果、类型生成与OpenAPI引用/幂等声明。没有声称完成完整OpenAPI元规范验证或真实API集成。

前端运行 npm run smoke 后会将真实合成导出的 contract_preview 写入 artifacts/reports/web-prototype/contract-export.json，可按GoalSpec/SkillGraph/ViewState验证；全部为模拟上下文，无真实账号数据。
