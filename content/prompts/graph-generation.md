# Three-relation graph generation provider prompt

Input: an explicit structured GoalSpec, its boundary, a current graph snapshot,
and only materials that the caller has already supplied as {source_ref, text}.
Return a JSON object with fields nodes, edges, sources, reason, warnings,
claim_checks, and is_test_fixture. Nodes and edges must use the shared
SkillNode and SkillEdge shapes. Do not add any other top-level or node/edge
fields. A generated graph must contain at least one node or edge; do not return
an empty result.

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
