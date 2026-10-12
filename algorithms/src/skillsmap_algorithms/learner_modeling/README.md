# learner_modeling

Scope-aware evidence ledger and local learner-state suggestions for REQ-008,
REQ-010, REQ-011, REQ-012 and REQ-018.

## Entry point

```python
from skillsmap_algorithms.learner_modeling import build_learner_state_from_business

suggestion = build_learner_state_from_business(
    authorized_learner_events,
    current_skill_graph,
    history_cutoff,
    server_trusted_event_ids=trusted_ids,
    server_trusted_event_order=trusted_order,
    server_scope_map=controlled_scope_mapping,
)
```

The business adapter accepts already-authorized, formal `LearnerEvent` values,
a formal current graph, an explicit history cutoff, and server-only trust/order
sidecars. It strips non-contract fields from event bodies and never derives
trust from browser data. `build_learner_state(context)` remains available for
internal callers. Both return a JSON-serializable suggestion and never write a
database. The output is an internal format, not the public `LearnerStatePatch`
contract. The pure `build_personalization_state(...)` helper accepts the ledger,
current graph, goal ID and optional history cursor. It binds
`current_graph_targets` to the current goal, graph version, node identity and
exact scope before turning evidence labels into node-local decision hints. It
includes source event IDs for explanation only; it does not authenticate or
promote a record.

Only stable capability IDs, exact controlled coverage tokens and server supplied
containment mappings establish scope reuse. Titles and natural-language
similarity are ignored. The event ledger preserves corrections, mock results
and unresolved mappings. An internal caller may attach a source graph version;
the current formal `LearnerEvent` has no such field, so the business adapter
does not pass one through. See
[`能力记忆与检查算法交接.md`](../../../../docs/算法设计/能力记忆与检查算法交接.md).

Raw events from another goal cannot match a target by title or node ID alone.
Cross-goal reuse requires a different source/target node identity plus the same
stable capability identity and matching scope, or a server-controlled
capability alias; the `project_events` adapter may instead provide a canonical
`projection-...` event ID. That ID shape is only a structural marker.
Independent assessments still require the server-provided trusted event IDs.
If an explicit mapping is withdrawn, the caller must rebuild the current
ledger without that mapping/projection; the removed result then no longer
supports a planning decision.

Personalization hints keep evidence types separate: a self-report suggests a
check/review; an independent failure suggests targeted review; assisted results
remain unverified; ordinary feedback and learning activity remain distinct from
assessments. Corrections are replayed before planning, so superseded event IDs
remain in history but no longer drive current actions. Missing, stale, unmapped
or scope-mismatched rows stay unknown.

Assessment evidence is limited to the intersection of the authorized event's
declared `scope.coverage` and the actual `assessment.coverage`. This applies
to passed, failed, assisted, mock and inconclusive outcomes in both entry
points. `event_ledger[].scope`, capability grouping, graph-target matching and
optional BKT all use this effective scope. The original `raw_event`, its
declared scope and the original outcome remain unchanged for audit and replay.
Historical ledger replay recomputes the effective scope from those originals.

`assessment_scope_limited_to_checked_coverage:<event_id>` identifies a narrowed
scope; `assessment_coverage_outside_declared_scope:<event_id>` identifies
outcome tokens outside the authorized boundary. Missing, empty or malformed
coverage cannot be inferred from the event scope. The business adapter rejects
malformed formal inputs; internal replay retains them for audit with
`assessment_coverage_unavailable`, empty effective coverage and explicit
warnings. Such entries never supply capability or graph-target evidence.
The formal outcome carries no depth or capability identity, so those remain
server-authorized event metadata: basic evidence cannot cover deep targets,
and neither titles nor an outcome token establish a different capability.

## Optional baseline

`soft_bkt.py` provides an opt-in BKT probability alongside the evidence labels.
It is disabled unless `context["soft_bkt"]["enabled"]` is true. The checked-in
parameters are illustrative and uncalibrated. Self-reports, tutorial/resource
views, mock checks and checks with unknown independence do not update it.

There is no model training, storage, database or network dependency.

`personalization.py` 可读取服务器授权的 `practice_feedback` 作为建议线索，按节点、版本、完整情境及实际题目覆盖绑定。反馈编号独立返回，不进入正式事件账本；可信检查优先，不被普通练习替代。
