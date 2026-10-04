# goal_understanding

`api.clarify_goal(request)` 是不依赖模型的目标澄清基线。它按共享
`Clarification` / `GoalInput` schema 检查用途、领域、范围、深度、已有基础、
排除项和验收条件缺口，最多提出三个优先问题。未提供完整结构化 GoalInput
时不从自由文本编造 GoalInput。

验收条件目前只能临时记入 `boundary.notes`；正式字段建议见算法交接文档。
目录和命名规则以[项目结构与命名规范](../../../../docs/开发协作/项目结构与命名规范.md)为准。
