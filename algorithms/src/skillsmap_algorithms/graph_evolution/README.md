# graph_evolution

Public entry points:

- api.propose_revision(context, *, provider=None)
- api.propose_revision_with_report(context, *, provider=None)
- api.validate_revision(base_graph, candidate, goal)
- api.analyze_revision(base_graph, candidate, goal)
- api.classify_identity(old_node, new_node)
- api.review_candidate(candidate, *, goal, base_graph, materials, reviewer,
  trusted_reviewer, generation_identity=None, attestation_key=None)
- api.generate_and_review_candidate(candidate_factory, *, goal, base_graph,
  materials, reviewer, trusted_reviewer, generation_identity=None,
  attestation_key=None)
- api.validate_review_binding(review_result, candidate, *, goal, base_graph,
  materials, trusted_reviewer, generation_identity=None, attestation_key)

A model provider implements propose(context). The internal context may contain
goal, graph, kind, focus_node_id/node_id, instruction, base_graph_version,
source_versions and materials. Legacy separately supplied reviewed_claims are
not trusted for semantic approval. The model
receives only the goal, boundary, current graph, request, source-version
snapshot and caller-provided materials. It never receives learner_events or
review decisions. Private-marked materials are rejected.

Operations must use the shared variants. A proposal is non-empty and is
validated against schema, source/graph references, version, identity, required
prerequisite and composition rules, target boundaries and mapping policy.
Application edges remain optional. Candidate scoring occurs only after hard
checks; it is a local proxy, not a learning-gain estimate.

Provider self-reported claim_checks and non-empty ``reviewed_by`` strings do
not constitute independent review. A's current ``review_resolver(snapshot)``
runs before generation; records it returns cannot be bound to the candidate
that does not exist yet, so both generation and revision keep those legacy
inputs pending.

For post-generation review, A calls ``generate_and_review_candidate`` with a
factory that performs exactly one generation/revision call. Alternatively, A
may generate once itself and pass that exact object to ``review_candidate``.
Inputs include the goal, base graph, and the exact readable materials already
provided to generation. B hashes the full PatchCandidate, goal/base versions,
base graph contents, SourceRef metadata and material-body contents. The result
is a separate internal report, not a PatchCandidate field. B signs the report
with the server-injected ``attestation_key``; A must keep that key out of
browser requests and verify the report with ``validate_review_binding`` before
using it. A still owns reviewer authorization, record persistence, transaction
and publish policy.

```python
from skillsmap_algorithms.graph_generation.api import generate_candidate
from skillsmap_algorithms.graph_evolution.api import generate_and_review_candidate

result = generate_and_review_candidate(
    lambda: generate_candidate(request, provider=generation_provider, materials=materials),
    goal=goal_snapshot,
    base_graph=graph_snapshot,
    materials=materials,
    reviewer=server_authorized_reviewer,
    trusted_reviewer=server_resolved_identity,
    generation_identity={"provider_id": "generator-service", "model": "model-a"},
    attestation_key=server_only_review_hmac_key,
)
# Keep result["candidate"] and result["review"] together; never regenerate here.
```

The reviewer is injected as ``review(request)`` or a callable. Its strict
output is a JSON object:

```json
{"decisions":[{"claim_id":"...","decision":"supported","reason":"...","citations":[{"source_id":"...","start":12,"end":35}]}]}
```

Decision values are ``supported``, ``contradicted`` or ``insufficient``.
Source citations in the signed report use 0-based Python character offsets into
the exact supplied body. A server-side model reviewer may return a unique exact
quote locator ``{"source_id":"...","quote":"..."}``; B resolves it to those
canonical offsets and rejects missing/repeated quote strings. Trusted internal
callers may supply offsets directly as
``{"source_id":"...","start":12,"end":35}``. Goal and base graph
citations use ``{"kind":"goal_input","path":"spec.boundary.target_depth"}``
or ``{"kind":"base_graph","path":"nodes[node-id]"}``. Title/URL-only
citations are rejected. Node title and node scope/depth are separate claims;
the same title-only locator cannot pass the broader scope claim. Each changed
edge includes relation, required/optional and prerequisite-group fields; an
all/any group is also checked as a group.

The trusted identity is a separate server argument, never copied from reviewer
output, ``reviewed_by`` or the browser. Independent-model reviews require
server-provided generation and reviewer provider/model identities; both
identities are included in the signed binding, and matching provider/model
pairs are rejected even if prompts differ. Simulated and rule
reviewers remain pending. Missing/unreadable/summary-only material, conflicts,
timeouts and invalid reviewer JSON preserve the candidate and remain pending.
Any content, version, base-graph or source-body change invalidates the old
report binding. This module contains no live model/search client; no real
reviewer or publication flow is claimed by offline tests.
The short ``glm`` provider alias and ``*.bigmodel.cn`` model-runtime hosts are
canonicalized before the independence comparison.

Every changed node/edge also adds a
``candidate_relation_completeness`` claim over its affected relation
neighborhood and the included/excluded/depth boundary. This is the explicit
check for missing necessary prerequisites, over-prerequisites, all/any or
optional mistakes, wrong relation direction/type, and excluded content that
re-enters the graph. It still requires actual body citations; silence in a
source cannot establish that a prerequisite graph is complete.

NodeMapping always uses no_automatic_transfer. Rollback affects the graph
candidate only; history remains outside this module. A stale base version,
invalid model output or transport failure raises CandidateUnavailable, leaving
the caller's base graph untouched.

The HTTP provider and opt-in environment configuration are documented in
skillsmap_algorithms.graph_generation.README.

For A's existing offline rollback call, one narrow compatibility path accepts
the non-empty source_versions carried by an explicit rollback proposal when
context has no source_versions key. It requires exactly one same-goal history
entry with strict positive integer versions, an older graph_version, and a
goal_version no newer than the current goal. Explicit context values, even an
empty list, take precedence and must be repeated exactly by the proposal.
Provider output and candidate envelopes cannot invoke the compatibility path;
history metadata never changes semantic review status.

## Human review handoff

`api.export_review_package(candidate, goal=..., base_graph=..., materials=..., attestation_key=...)` exports the existing per-claim worklist and exact readable bodies. A missing key, invalid graph, or unavailable evidence blocks submission. The server retains the original candidate and resolves material ownership; this package is not a publishing permission.

`api.submit_review_decisions(package, {"decisions": [...]}, candidate=..., goal=..., base_graph=..., materials=..., server_trusted_reviewer=..., attestation_key=...)` validates the signed package against the current server snapshots, then returns the unchanged candidate paired with its report. Identity and key must never come from browser fields. Source offsets are Unicode code points; URL/title/access metadata do not substitute for body evidence. Omitted decisions remain pending, contradictory decisions fail, and rule/simulated reviewers cannot authorize publication. Malformed signatures are rejected without leaking exception details.

A must persist the pair and revalidate it inside an authorized publication transaction. Do not modify the candidate's validation/warnings before checking an existing signature. A fresh binding alone does not mean the review passed.

2026-10-11编译兼容：完整图保留显式映射与源版本。内部different和未经范围支持的related/no_automatic_transfer意图，只有在服务器独立判为不同身份、旧节点删除且新节点新增时才编译为无链接；不发明等价或细分，旧事件继续留在原历史。source_ids和旧sources纯ID列表只精确选择服务器来源目录，冲突/未知/重复拒绝。公开NodeMapping关系仍为equivalent/refines/related。
