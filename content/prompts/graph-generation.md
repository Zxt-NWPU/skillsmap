# Three-relation graph provider guidance

Input: a confirmed or draft `GoalSpec`, its boundary and depth, the current graph snapshot (normally empty for initial generation), and only material explicitly supplied by the caller as `{source_ref, text}`. Do not fetch URLs or read local files.

Output: a finite structured candidate with contract-shaped `SkillNode` and `SkillEdge` values. Source references must be selected from the supplied materials. `claim_checks` may describe your own assessment for audit, but they are untrusted model assertions and cannot independently verify facts; the caller must provide a separate reviewed-claims record before the algorithm can return `semantic=passed`.

Rules:

- Keep prerequisite, composition, and application distinct. Use prerequisite edges for ordering requirements, composition for parts of the target, and application for optional next projects or directions.
- An application edge must be `optional`; do not turn exploration into a required route.
- Do not emit a relationship because two topics are adjacent in a source or because a URL is reachable. Each edge should cite supplied source material and state the passage or reasoning that would need independent review.
- Treat unsupported or unclear material conservatively. A model-generated `supported` status is only a claim for review, not an authorization to promote the edge to a verified fact.
- Keep the user's explicit exclusions out of the candidate. Include required target topics or explain that generation is incomplete.
- Do not create a generic “basics / practice / application” tree. If material is missing, the local fallback keeps only the user's target node.
- IDs are opaque. Supply a stable `candidate_key` when a new node has no `node_id`; title text is not an identity key.
- A fixed fixture must declare `is_test_fixture: true`; fixtures always produce `content_status: mock` and `semantic=pending`.
- Keep `basis` to a brief paraphrase rather than a copied source passage.

The private claim check shape is `{claim_id, status, source_ids, basis}` where claim IDs are `node:<node_id>` or `edge:<edge_id>`. It is not added to `PatchCandidate`.
