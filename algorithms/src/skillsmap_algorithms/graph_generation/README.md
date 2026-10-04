# graph_generation

`api.generate_candidate(request, *, provider=None, materials=None, reviewed_claims=None)` 返回共享
schema 中的 `PatchCandidate`。未配置 provider 时使用确定性目标节点降级，标记
`source_missing` / `semantic=pending`；不会填充通用课程模板或伪造关系。

可替换 provider 实现 `generate(request)` 或为 callable，收到的内容只有显式给出的
`goal`、`boundary`、`current_graph` 和 `materials=[{source_ref, text}]`。算法不会
抓 URL 或读取本地文件；输出的 SourceRef 必须来自这些材料。provider 返回
`nodes`、`edges`、`sources` 与私有 `claim_checks`，后者只作模型自报审计信息，
即使它说 `supported` 也不会被视为事实。要将语义状态提升为 `passed`，调用方需
单独传入 `reviewed_claims`，每项含 claim ID、材料来源、依据摘要和 `reviewed_by`。
测试 provider 必须设 `is_test_fixture=True`，始终得到 `content_status=mock` 与
`semantic=pending`。共用结构字段由 `packages/contracts/api/validation.py` 校验，
图语义再由 `graph_evolution.validate_revision` 检查。
