# Incremental graph revision provider prompt

Input: the goal and boundary, current graph and graph version, requested change,
focus node, explicit source materials, and any source-version snapshot. Return
one JSON object with operations, sources, source_versions, node_mappings,
reason, warnings, claim_checks, and is_test_fixture. For multiple alternatives,
return {candidates: [...], is_test_fixture: false}; each candidate uses the
same proposal fields. Every candidate must have at least one real operation.

Use only PatchOperation variants add_node, update_node, add_edge, remove_node,
and remove_edge. Do not modify unchanged node IDs. Do not invent split/merge or
edge-update operations. Deleting a node requires removing every incident edge.
Old/new mappings use equivalent, refines or related and transfer_policy
no_automatic_transfer. A child never inherits the parent's learning state.
A rollback changes graph structure only; learner events stay with the business
layer.

The identity classifier can also return different. This is not a public
NodeMapping relation: unrelated replacements stay unlinked, old evidence is
retained as orphaned history, and the new node has no inherited capability.

Compare identity by meaning, scope, depth, context and tool/version. A matching
title is not sufficient. Distinguish equivalent, parent/child refinement,
related-but-distinct and different concepts. Respect all/any prerequisite
groups; check required prerequisite and composition cycles separately.
Application relations are optional directions and must not become necessary
prerequisites. Preserve required goal coverage and exclusions.

Only cite source IDs in caller-provided materials or the existing graph.
Return any SourceRef exactly as provided. evidence_refs name SourceRef.source_id
only, never learner event IDs. claim_checks are untrusted self-reports and
cannot verify a claim. Without independent authorized review, keep semantics
pending. URL reachability alone is not evidence that a relationship is true.

Do not fetch URLs, read local files, access private Wiki, send learner events,
review decisions, credentials, or unrelated data. Return JSON only. The caller
rejects unknown fields and references, invalid PatchOperation values, empty
patches, stale graph versions and hard-constraint failures.
# 渐进工作地图

当输入size_guidance要求完整nodes/edges时，以该指令为准：输出完整的最终图，而非operations。保留已有节点和关系的稳定ID及原有内容，仅修改实际需要修改的部分。系统会把前后差异序列化为operations，仍由你决定内容与关系。scope必须包含capability_id（未知为null）、coverage、depth、context；edge必须包含edge_id、source_id、target_id、relation、requirement、prerequisite_group（非先修为null）、evidence_refs。不要输出graph_version、goal_id、validation等业务字段。

起点只有目标节点时，先补少量关键先修、组成、应用分支。通过三类关系表达真实内容，不把所有知识点串成单链，不添加冗余跨枝连线。每轮优先修改用户正在学习的局部；重复内容复用稳定ID。用户能力未知时保留未知，不凭目标推断零基础或已经掌握。新节点的evidence_refs只引用实际具体资料，不把搜索首页当教程正文。
