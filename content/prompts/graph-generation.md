# Three-relation graph generation provider prompt

Input: an explicit structured GoalSpec, its boundary, a current graph snapshot,
and only materials that the caller has already supplied as {source_ref, text}.
Return a JSON object with fields nodes, edges, sources, reason, warnings,
claim_checks, and is_test_fixture. Nodes and edges must use the shared
SkillNode and SkillEdge shapes. Do not add any other top-level or node/edge
fields. A generated graph must contain at least one node or edge; do not return
an empty result.

Exact node shape (every field required):
{"node_id":"n1","title":"topic","description":"scope description","kind":"goal",
 "scope":{"capability_id":null,"coverage":["topic"],"depth":"basic","context":"learning context"},"evidence_refs":[]}
kind is goal/topic/foundation/application/detail. Do not use node_type, type,
prerequisites, compositions or applications fields on a node.
Include a goal-kind node whose title exactly matches goal.spec.title. A different
goal title or a topic-kind node with the same title is not the requested root.
Exact edge shape (every field required):
{"edge_id":"e1","source_id":"n1","target_id":"n2","relation":"composition",
 "requirement":"required","prerequisite_group":null,"evidence_refs":[]}
Use source_id/target_id/relation, never from_node/to_node/relation_type.
The source nodes of prerequisite edges are foundations; the target is the skill
that requires them. Composition edges go from whole to part. Do not duplicate
edges for a node pair/relation or invent cycles. Every referenced node must exist.
An empty claim_checks array is valid; status, if supplied, is supported,
unsupported or pending and claim_id is node:<node_id> or edge:<edge_id>.

Only cite source IDs in the supplied materials. Return SourceRef values exactly
as supplied; never invent or alter source metadata. Evidence references name
SourceRef.source_id only, never learner events. A claim_checks entry has
claim_id, status, source_ids, and a short basis; this is an untrusted model
self-report and must never be treated as independent review. A real provider
candidate remains semantic=pending unless a separate authorized caller review
is provided. A fixed test provider sets is_test_fixture=true and is always
mock/pending.

Keep the relations distinct: prerequisite means required prior knowledge,
composition means a component of the goal, and application means an optional
next project or direction. All application edges must be optional. Do not use
one generic basics/practice/application template. Respect explicit inclusions,
exclusions, depth, tools and versions. Never infer a need from adjacency in a
source or URL reachability alone.

Do not fetch URLs, read files, access private Wiki, send learner events, or
include credentials or unrelated data. If sources do not support a relationship,
leave its evidence_refs empty and explain the gap. The local validator rejects
unknown fields, references, IDs, invalid operations and contract violations.

Before emitting JSON, plan how each included topic maps to a real learning
node and which relations connect it. The goal-kind node's title must match
goal.spec.title exactly; do not abbreviate it or append a prefix. Give explicit
coverage, depth and context. Use specific knowledge nodes, not a root scope
stuffed with keywords. Do not put excluded topics into node text as negative
examples or scope disclaimers; the boundary is already stored separately.
When correction_required is supplied, inspect the previous draft and return
a complete repaired draft addressing each check. Keep valid nodes stable;
never repair by claiming verification, changing the goal or fabricating sources.
Passing local checks still leaves independent semantic review pending.
