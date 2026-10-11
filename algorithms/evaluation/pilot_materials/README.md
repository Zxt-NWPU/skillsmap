# SkillsMap 透明路线排序可行性试点材料

版本：`learning-pilot-python-transfer-v1.0.0`。这是待执行研究材料，不包含参与者、观察结果或已完成的审核。

本包用于准备一个窄范围、随机分组、等时长的可行性试点：比较 SkillsMap 当前透明路线建议与固定相关度贪心路线，在同一目标、图、能力状态、候选资源和预算下是否更有助于学习者完成新的 Python 列表／字典迁移题。它不检验开放领域总体效果，也不是已获伦理审批或已招募参与者的证明。

开始招募前，研究负责人须补齐同意书中的机构、联系人、数据保管人和必要审批信息，并确认目标版本和材料版本已冻结。若无法提供独立盲评者，暂停效果分析，只记录软件可用性与操作日志。

材料清单：

- `protocol.md`：随机分组、时间预算、等价条件、停止和缺失处理。
- `operator-script.md`：研究人员逐步执行说明和分组操作。
- `participant-information-and-consent.md`：参与者说明与书面同意表。
- `assessment-forms.md`：可打印的前测／后测平行任务。
- `blind-scoring-rubric.md`：独立评分维度、评分锚点和分歧处理。
- `observation-schema-v2.json`：匿名观察记录 JSON Schema。
- `materials-manifest.json`：冻结版本及本包文件 SHA-256；运行分析器时另写入报告。

采集原始答卷与身份联系表只放本机受限的 `data/private/`，不可放进 fixture、报告或 Git。分析器只输出聚合结果，不复制逐人观察行。
