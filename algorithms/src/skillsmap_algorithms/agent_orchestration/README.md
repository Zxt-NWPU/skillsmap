# Conversation supervisor

`decide_turn` consumes server-authorized snapshots and proposes at most one
allowlisted action per message. It never publishes graphs, writes learner
evidence, reads databases or searches. The host persists messages/actions and
requires an explicit user decision before queuing a mutation. An optional
intent provider can improve routing; rules remain a conservative fallback.

Each action binds conversation, message, target and goal/graph versions.
Pending jobs/proposals pause the workflow. Reusing an old action is rejected
by the business executor. Specialized generation, review and learner modules
keep their existing budgets and provenance rules.

## Formal evidence next-step proposal

`skillsmap_algorithms.agent_orchestration.evidence_tools.propose_evidence_next_step(context)` is a separate, offline proposal API. It is not an executor and does not change `decide_turn` or any A business route.

A must build a minimized, server-authorized context containing:

* `goal`: only `goal_id`, `goal_version`, and `status` (`confirmed` is required).
* `graph`: only `goal_id`, `goal_version`, `graph_version`, minimized `nodes` (`node_id` and current `scope`), and optional `working_patch_id`.
* `graph_release`: goal/version binding plus `release_status` and `review_status`. The algorithm requires `published` and `passed`; a nonzero graph version is not proof of review.
* `target_node_id` from the active user request.
* `capability_state`: a narrow projection with `state_version`, goal id/version, graph version, `history_cutoff`, and current target rows. Do not include the event ledger, raw events, or notes.
* `formal_checks`: minimized records with row/check versions, goal/node/version binding, public check fields, outcome, and event IDs. Do not include answers, reviewer identity, private rubric, or review materials.
* `pending_work`: only goal/node/version, kind, and status fields for checks, proposals, or jobs.
* `execution_conditions`: only the server-computed `can_start_formal_check` boolean. It is a condition, not an authorization token; A still checks the authenticated owner and all current records at execution.

Example invocation (abbreviated):

```python
from skillsmap_algorithms.agent_orchestration.evidence_tools import propose_evidence_next_step

proposal = propose_evidence_next_step({
    "goal": {"goal_id": "goal-1", "goal_version": 2, "status": "confirmed"},
    "graph": {
        "goal_id": "goal-1", "goal_version": 2, "graph_version": 3,
        "nodes": [{"node_id": "matrix-node", "scope": {
            "capability_id": "math-matrix-shape", "coverage": ["matrix-dimensions"],
            "depth": "basic", "context": "课堂练习",
        }}],
    },
    "graph_release": {
        "goal_id": "goal-1", "goal_version": 2, "graph_version": 3,
        "release_status": "published", "review_status": "passed",
    },
    "target_node_id": "matrix-node",
    "capability_state": {
        "state_version": "evidence-ledger-rules-v1", "goal_id": "goal-1",
        "goal_version": 2, "graph_version": 3, "history_cutoff": "2026-10-11T12:00:00Z",
        "current_graph_targets": [{"goal_id": "goal-1", "node_id": "matrix-node",
            "scope": {"capability_id": "math-matrix-shape", "coverage": ["matrix-dimensions"],
                "depth": "basic", "context": "课堂练习"},
            "evidence_status": "unknown", "event_refs": [],
            "coverage_status": "insufficient_or_unmapped"}],
    },
    "formal_checks": [], "pending_work": [],
    "execution_conditions": {"can_start_formal_check": True},
})
```

A successful result has `status='proposal_ready'`, `proposal_only=True`, and `executed=False`. Its `execution_params` has exactly `goal_id`, `node_id`, and the scope copied from the unique current graph node. Template ID, catalog fingerprint, and goal/graph versions live in internal `selection`/binding metadata; they are not valid `CheckRequest` fields. The selected template is the first public authored template in `get_practice_checks()` order that matches A's capability ID, coverage subset, depth limit, and exact context rule. Before execution A must rebuild the snapshot, rerun the proposal, verify its template fingerprint and versions still match, recheck permission/pending state, then call the existing formal-check operation with only `execution_params`.

`needs_review` covers unpublished/version-0 graphs, stale review/evidence bindings, evidence conflicts, and ledger/check disagreement. `waiting` covers matching pending checks or tasks. `unsupported` means no current public authored template matches; A may separately present its authorized human-authored custom-check flow. `already_supported` requires a current, full-scope, passed independent result tied to a current formal-check record and event reference. Partial, assisted, mock, self-reported, feedback-only, stale, or unbound results never produce this status. An answered first-match template is not suggested again; a declined first-match template waits for an explicit learner choice. Because CheckRequest has no template selector, A must resolve the answered record or provide a separately reviewed selection adapter before proposing another catalog item.

The algorithm cannot attest that snapshots came from the server. Browser-supplied values, `observer_username`, model claims, or copied booleans are not authorization. A owns authentication, snapshot construction, version checks, idempotency, transaction handling, check creation, retries/failure display, and all event writes. No part of this API creates a check or establishes mastery.

### Cross-goal verified evidence sidecar (internal v1)

The call remains compatible with the original one-argument form. A may pass a
separate keyword-only `server_transfer_proofs=[...]` argument after it has
authenticated the owner and revalidated transfer state. Do not put this value
inside `context`, `CheckRequest`, browser data, event bodies, or model output;
the normal context validator rejects extra trust fields.

The sidecar protocol is illustrated by
`data/fixtures/member-b-trusted-transfer-proof-v1.json`. It binds:

* one owner, one history cutoff, source and target goal/node IDs, scopes and
  goal/graph versions;
* one active `source_to_target` capability transfer with exact stored scopes;
* an equivalence-review result that the server verified through
  `capability_transfers.reviewed`, including reviewer and binding fingerprints;
* a source learner-state row marked `verified_independent` and fully matched,
  its current event IDs, trusted event IDs, minimized formal-check records and
  event metadata without learner notes;
* each source check event's deterministic `projected_event_id` and the origin
  pair returned by `project_events`.

B checks the complete shape, current target binding, scope equivalence,
versions, cutoff, full source-check coverage, passed independent outcome,
trusted event membership, correction/supersession state, and projection ID
derivation. A remains responsible for authenticating owner equality, loading
current source and target goals/graphs, checking `active_inputs`, verifying
the mapping signature via `reviewed(link, session, settings)`, and verifying
the source check's signed observer event via `formal_checks.trusted_ids`.
This is a structural contract over a server-only argument; B does not possess
the server key and does not verify signatures itself.
After the server has validated the stored signature, A can compute
`transfer_mapping_binding_fingerprint(mapping)` for the sidecar's anti-mixup
binding. That hash detects a proof assembled from mismatched mapping fields;
it is not a signature or substitute for `capability_transfers.reviewed`.

If the target ledger is `verified_independent`, a valid complete sidecar can
return `already_supported` without fabricating a target `FormalCheckRecord`.
The result states that support came from a reviewed source-goal mapping. A
missing, stale, revoked, cross-owner, incomplete, corrected, assisted, failed,
or scope-mismatched proof remains `needs_review`. Without a sidecar, the old
conservative behavior is unchanged. Self-report and assisted evidence cannot
be promoted by a transfer object. The projection ID helper is shared with
`learner_modeling.transfers.project_events` so its origin link is deterministic.

A still rechecks authorization and versions before any formal-check action;
`already_supported` only avoids proposing a duplicate check and never writes
records or certifies new evidence.
