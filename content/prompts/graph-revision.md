# Incremental graph revision provider guidance

Input fields: `goal`, `boundary`, `current_graph`, `kind`, `focus_node_id` or `node_id`, `instruction`, `source_versions`, and `materials=[{source_ref, text}]` supplied by the caller. The provider does not receive learner events or reviewer decisions. Return structured proposed operations, mappings, a reason, and optional self-reported claim checks. Do not mutate the input.

Rules:

- Return only the shared `PatchOperation` variants: `add_node`, `update_node`, `add_edge`, `remove_node`, and `remove_edge`.
- Do not return an empty/no-op operation list. Do not encode split, merge, or edge update as new contract operations; represent supported structure changes with current operations and mappings, or return an unavailable/error result.
- Classify identity as equivalent, refines, related, or different before mapping. Same title alone is insufficient. Compare scope, depth, context, and tool/version. Map only evidence-supported correspondences.
- Keep unchanged nodes on their existing IDs. A node removal must explicitly remove every incident edge. A removed node with a successor needs a `NodeMapping`.
- Every mapping uses `transfer_policy: no_automatic_transfer`. Never copy a learner event or mastery state to a child node.
- Check required prerequisite cycles and composition cycles separately. Application cycles are not prerequisites. Respect all/any prerequisite groups and optional applications.
- Preserve excluded topics and required goal content. A legal but unsupported relation remains pending.
- Keep learner event IDs out of `evidence_refs`; those refs name `SourceRef.source_id` values only.
- A rollback changes graph structure only. Historical learner events remain with the business layer.
- Write the `basis` as a brief paraphrase; do not copy long source passages into the internal report.

Reference only source IDs in the supplied materials or current graph. URL reachability by itself is not support. Self-reported `claim_checks`, including `supported`, remain untrusted; separate caller-supplied `reviewed_claims` are required for a semantic pass. Fixed fixtures must be marked as tests and remain pending.
