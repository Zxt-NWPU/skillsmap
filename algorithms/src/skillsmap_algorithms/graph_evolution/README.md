# graph_evolution

Public entry points:

- api.propose_revision(context, *, provider=None)
- api.propose_revision_with_report(context, *, provider=None)
- api.validate_revision(base_graph, candidate, goal)
- api.analyze_revision(base_graph, candidate, goal)
- api.classify_identity(old_node, new_node)

A model provider implements propose(context). The internal context may contain
goal, graph, kind, focus_node_id/node_id, instruction, base_graph_version,
source_versions, materials and separately supplied reviewed_claims. The model
receives only the goal, boundary, current graph, request, source-version
snapshot and caller-provided materials. It never receives learner_events or
review decisions. Private-marked materials are rejected.

Operations must use the shared variants. A proposal is non-empty and is
validated against schema, source/graph references, version, identity, required
prerequisite and composition rules, target boundaries and mapping policy.
Application edges remain optional. Candidate scoring occurs only after hard
checks; it is a local proxy, not a learning-gain estimate.

Provider self-reported claim_checks remain untrusted. Separate authorized
review records may be passed in context; records marked review_kind=simulated
cannot promote content. Without review, sourced claims remain pending.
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
