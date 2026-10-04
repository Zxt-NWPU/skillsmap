# learner_modeling

Scope-aware evidence ledger and local learner-state suggestions for REQ-008,
REQ-010, REQ-011, REQ-012 and REQ-018.

## Entry point

```python
from skillsmap_algorithms.learner_modeling import build_learner_state

suggestion = build_learner_state(context)
```

The function accepts server-authorized raw events, a current graph snapshot,
explicit capability/scope mappings and a history cutoff. It returns a JSON
serializable suggestion and never writes a database. Its output is an internal
format, not the public `LearnerStatePatch` contract.

Only stable capability IDs, exact controlled coverage tokens and caller-supplied
containment mappings establish scope reuse. Titles and natural-language
similarity are ignored. The event ledger preserves corrections, graph versions,
mock results and unresolved mappings. See
[`能力记忆与检查算法交接.md`](../../../../docs/算法设计/能力记忆与检查算法交接.md).

## Optional baseline

`soft_bkt.py` provides an opt-in BKT probability alongside the evidence labels.
It is disabled unless `context["soft_bkt"]["enabled"]` is true. The checked-in
parameters are illustrative and uncalibrated. Self-reports, tutorial/resource
views, mock checks and checks with unknown independence do not update it.

There is no model training, storage, database or network dependency.
