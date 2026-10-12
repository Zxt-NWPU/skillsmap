"""Conservative, explicit evidence projections; never modify source history."""
from copy import deepcopy
import hashlib


def same_scope(left, right, *, identity=True):
    return (bool(left.get("coverage")) and set(left["coverage"]) == set(right.get("coverage", []))
        and left.get("depth") == right.get("depth") and left.get("context") == right.get("context")
        and (not identity or left.get("capability_id") == right.get("capability_id")))


def projected_event_id(transfer_id, event_id):
    """Return the stable event identity used by :func:`project_events`.

    Keeping this derivation in one place lets server-built evidence sidecars
    prove the source/projection link without treating an arbitrary
    ``source_event_id`` field as evidence that an observation happened.
    """
    if not isinstance(transfer_id, str) or not transfer_id.strip():
        raise ValueError("transfer_id must be a non-empty string")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("event_id must be a non-empty string")
    return "projection-" + hashlib.sha256((transfer_id + "\0" + event_id).encode()).hexdigest()[:32]


def is_projected_event_id(event_id):
    """Recognize only the canonical ID shape emitted by ``project_events``.

    This is a format check, not proof that a transfer was reviewed. The caller
    still supplies only server-authorized events and trusted-ID sidecars.
    """
    if not isinstance(event_id, str) or len(event_id) != len("projection-") + 32:
        return False
    suffix = event_id[len("projection-"):]
    return event_id.startswith("projection-") and all(char in "0123456789abcdef" for char in suffix)


def project_events(events, *, transfer_id, source_node_id, source_scope, target_node_id, target_scope,
                   target_identity, reviewed=False, trusted_event_ids=(), history_cutoff=None):
    """A user link reuses exact self-reports; reviewed links may reuse checks.

    `reviewed` and trusted IDs are server sidecars, never browser assertions.
    Synthetic IDs avoid conflating two projections of one event. The caller
    maps returned references back to original IDs for public display.
    """
    if not same_scope(source_scope, target_scope, identity=False):
        raise ValueError("Different coverage, depth or context cannot be equated")
    if history_cutoff:
        from .api import _parse_time
        cutoff=_parse_time(history_cutoff,"history_cutoff")
        events=[e for e in events if _parse_time(e['recorded_at'],'recorded_at')<=cutoff and _parse_time(e['occurred_at'],'occurred_at')<=cutoff]
    eligible = [e for e in events if e.get("node_id") == source_node_id and same_scope(e["scope"], source_scope)]
    # An event corrected to a different scope must still retire its old scope.
    superseded = {e.get("supersedes_event_id") for e in events}
    eligible = [e for e in eligible if e["event_id"] not in superseded]
    values, trusted, origins = [], [], {}
    for raw in eligible:
        if raw["kind"] == "assessment" and not reviewed:
            continue
        event = deepcopy(raw)
        event["event_id"] = projected_event_id(transfer_id, raw["event_id"])
        event["node_id"] = target_node_id
        event["scope"] = {**deepcopy(target_scope), "capability_id": target_identity}
        event["supersedes_event_id"] = None
        origins[event["event_id"]] = raw["event_id"]
        if reviewed and raw["event_id"] in trusted_event_ids:
            trusted.append(event["event_id"])
        values.append(event)
    return values, trusted, origins
