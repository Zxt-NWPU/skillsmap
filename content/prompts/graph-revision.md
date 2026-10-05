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
