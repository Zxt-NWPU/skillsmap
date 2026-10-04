"""Build an auditable, local learner-state suggestion from authorized events.

This module intentionally does not persist data and does not claim that natural-
language coverage strings are comparable. Equivalence and containment are used
only when the caller supplies explicit controlled mappings.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
from typing import Any, Mapping


_DEPTH_RANK = {"basic": 0, "application": 1, "deep": 2}
_ASSESSMENT_RESULTS = {"passed", "failed", "inconclusive"}


def _parse_time(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _iso(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return _parse_time(value, "timestamp").isoformat().replace("+00:00", "Z")
    except ValueError:
        return None


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _resolve_alias(value: str | None, aliases: Mapping[str, Any]) -> str | None:
    if value is None:
        return None
    seen: set[str] = set()
    current = value
    while current in aliases and isinstance(aliases[current], str):
        if current in seen:
            return None
        seen.add(current)
        current = aliases[current]
    return current


def _coverage_closure(tokens: list[str], aliases: Mapping[str, Any], contains: Mapping[str, Any]) -> set[str]:
    result: set[str] = set()
    stack = [_resolve_alias(token, aliases) for token in tokens if isinstance(token, str)]
    while stack:
        token = stack.pop()
        if token is None or token in result:
            continue
        result.add(token)
        children = contains.get(token, [])
        if isinstance(children, list):
            stack.extend(_resolve_alias(child, aliases) for child in children if isinstance(child, str))
    return result


def _scope_identity(scope: Mapping[str, Any], node_id: Any, scope_map: Mapping[str, Any]) -> str | None:
    capability = scope.get("capability_id")
    if isinstance(capability, str) and capability:
        aliases = _as_mapping(scope_map.get("capability_aliases"))
        return _resolve_alias(capability, aliases)
    if isinstance(node_id, str):
        node_map = _as_mapping(scope_map.get("node_to_capability"))
        mapped = node_map.get(node_id)
        if isinstance(mapped, str):
            return _resolve_alias(mapped, _as_mapping(scope_map.get("capability_aliases")))
    return None


def _scope_signature(scope: Mapping[str, Any], capability_id: str | None, scope_map: Mapping[str, Any]) -> tuple[str, tuple[str, ...], str]:
    coverage_aliases = _as_mapping(scope_map.get("coverage_aliases"))
    raw_coverage = scope.get("coverage", [])
    if not isinstance(raw_coverage, list):
        raw_coverage = []
    coverage = [
        _resolve_alias(item, coverage_aliases)
        for item in raw_coverage
        if isinstance(item, str)
    ]
    depth = scope.get("depth") if isinstance(scope.get("depth"), str) else "unspecified"
    return (capability_id or "", tuple(sorted(set(item for item in coverage if item is not None))), depth)


def _scope_covers(evidence_scope: Mapping[str, Any], target_scope: Mapping[str, Any], scope_map: Mapping[str, Any], evidence_node_id: Any = None, target_node_id: Any = None) -> bool:
    aliases = _as_mapping(scope_map.get("capability_aliases"))
    evidence_identity = _scope_identity(evidence_scope, evidence_node_id, scope_map)
    target_identity = _scope_identity(target_scope, target_node_id, scope_map)
    if evidence_identity is None or target_identity is None or evidence_identity != target_identity:
        return False

    depth_from = evidence_scope.get("depth", "unspecified")
    depth_to = target_scope.get("depth", "unspecified")
    if depth_from == "unspecified" or depth_to == "unspecified":
        if depth_from != depth_to:
            return False
    elif depth_from not in _DEPTH_RANK or depth_to not in _DEPTH_RANK or _DEPTH_RANK[depth_from] < _DEPTH_RANK[depth_to]:
        return False

    coverage_aliases = _as_mapping(scope_map.get("coverage_aliases"))
    contains = _as_mapping(scope_map.get("coverage_contains"))
    evidence_raw = evidence_scope.get("coverage", [])
    target_raw = target_scope.get("coverage", [])
    if not isinstance(evidence_raw, list) or not isinstance(target_raw, list):
        return False
    evidence_coverage = _coverage_closure(
        [item for item in evidence_raw if isinstance(item, str)], coverage_aliases, contains
    )
    target_coverage = _coverage_closure(
        [item for item in target_raw if isinstance(item, str)], coverage_aliases, contains
    )
    return bool(target_coverage) and target_coverage.issubset(evidence_coverage)


def _self_report_matches_exact_scope(evidence_scope: Mapping[str, Any], target_scope: Mapping[str, Any], scope_map: Mapping[str, Any], evidence_node_id: Any = None, target_node_id: Any = None) -> bool:
    """A broad self-report can match itself, never expand through parent links."""
    evidence_identity = _scope_identity(evidence_scope, evidence_node_id, scope_map)
    target_identity = _scope_identity(target_scope, target_node_id, scope_map)
    if evidence_identity is None or evidence_identity != target_identity:
        return False
    evidence = _scope_signature(evidence_scope, evidence_identity, scope_map)
    target = _scope_signature(target_scope, target_identity, scope_map)
    return evidence == target


def _event_kind(event: Mapping[str, Any]) -> str:
    kind = event.get("kind")
    if kind == "self_report":
        return "self_report"
    if kind in {"resource_view", "tutorial_view", "learning_activity"}:
        return "learning_activity"
    if kind in {"feedback", "feedback_shown"}:
        return "feedback"
    if kind != "assessment":
        return "unknown_event"

    assessment = _as_mapping(event.get("assessment"))
    result = assessment.get("result")
    grading_mode = assessment.get("grading_mode")
    independence = assessment.get("independence")
    if result not in _ASSESSMENT_RESULTS:
        return "invalid_assessment"
    if grading_mode == "mock":
        return "mock_assessment"
    if result == "inconclusive":
        return "inconclusive_assessment"
    if independence == "assisted":
        return "assisted_performance"
    if independence == "independent" and grading_mode in {"deterministic", "model_reviewed"}:
        return "independent_assessment"
    return "assessment_independence_unknown"


def _status_for_event(event: Mapping[str, Any], trusted_event_ids: set[str]) -> str:
    kind = _event_kind(event)
    assessment = _as_mapping(event.get("assessment"))
    if kind == "self_report":
        return "self_reported"
    if kind == "learning_activity":
        return "learning_activity_only"
    if kind == "feedback":
        return "feedback_not_assessment"
    if kind == "mock_assessment":
        return "mock_only"
    if kind == "inconclusive_assessment" or kind == "invalid_assessment":
        return "inconclusive"
    if kind == "assisted_performance":
        return "assisted_success" if assessment.get("result") == "passed" else "assisted_difficulty"
    if kind == "independent_assessment":
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or event_id not in trusted_event_ids:
            return "assessment_unverified"
        return "verified_independent" if assessment.get("result") == "passed" else "observed_difficulty"
    if kind == "assessment_independence_unknown":
        return "passed_independence_unknown" if assessment.get("result") == "passed" else "failed_independence_unknown"
    return "unclassified"


def _aggregate_status(statuses: list[str]) -> tuple[str, list[str]]:
    conflicts: list[str] = []
    positive = {"verified_independent", "self_reported", "assisted_success", "passed_independence_unknown"}
    negative = {"observed_difficulty", "assisted_difficulty", "failed_independence_unknown"}
    if any(item in positive for item in statuses) and any(item in negative for item in statuses):
        conflicts.append("positive_and_negative_evidence_in_same_scope")
        return "conflicted", conflicts
    if "verified_independent" in statuses:
        return "verified_independent", conflicts
    if "observed_difficulty" in statuses:
        return "observed_difficulty", conflicts
    if "assisted_success" in statuses:
        return "assisted_performance", conflicts
    if "assisted_difficulty" in statuses:
        return "assisted_performance_with_difficulty", conflicts
    if "passed_independence_unknown" in statuses:
        return "assessment_unknown_independence", conflicts
    if "failed_independence_unknown" in statuses:
        return "observed_failure_unknown_independence", conflicts
    if "self_reported" in statuses:
        return "self_reported", conflicts
    if "mock_only" in statuses:
        return "mock_only", conflicts
    if "learning_activity_only" in statuses:
        return "learning_activity_only", conflicts
    if "feedback_not_assessment" in statuses:
        return "feedback_only", conflicts
    if "inconclusive" in statuses:
        return "inconclusive", conflicts
    return "unknown", conflicts


def _eligible_events(events: list[Any], cutoff: datetime, cutoff_sequence: int | None, trusted_event_order: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    warnings: list[str] = []
    eligible: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for event in events:
        if not isinstance(event, Mapping):
            warnings.append("ignored_non_object_event")
            continue
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            warnings.append("ignored_event_without_event_id")
            continue
        try:
            recorded_at = _parse_time(event.get("recorded_at"), "recorded_at")
            occurred_at = _parse_time(event.get("occurred_at"), "occurred_at")
        except ValueError:
            warnings.append(f"ignored_event_with_invalid_time:{event_id}")
            continue
        if recorded_at > cutoff or occurred_at > cutoff:
            continue
        server_order = trusted_event_order.get(event_id)
        valid_server_order = isinstance(server_order, int) and not isinstance(server_order, bool) and server_order >= 0
        if cutoff_sequence is not None and not valid_server_order:
            warnings.append(f"ignored_event_without_trusted_server_sequence:{event_id}")
            continue
        if cutoff_sequence is not None and valid_server_order and server_order > cutoff_sequence:
            continue
        eligible.append(dict(event))

    by_id: dict[str, dict[str, Any]] = {}
    conflict_ids: set[str] = set()
    for event in eligible:
        event_id = event["event_id"]
        previous = by_id.get(event_id)
        if previous is None:
            by_id[event_id] = event
        elif _canonical_json(previous) != _canonical_json(event):
            conflict_ids.add(event_id)
    for event_id in sorted(conflict_ids):
        bodies = [event for event in eligible if event["event_id"] == event_id]
        conflicts.append({"event_id": event_id, "event_bodies": bodies})
        by_id.pop(event_id, None)
        warnings.append(f"event_id_conflict:{event_id}")

    def order_key(event: dict[str, Any]) -> tuple[datetime, int, str]:
        event_id = event["event_id"]
        raw_order = trusted_event_order.get(event_id)
        server_order = raw_order if isinstance(raw_order, int) and not isinstance(raw_order, bool) else 2**63 - 1
        return (_parse_time(event["recorded_at"], "recorded_at"), server_order, event_id)

    return sorted(by_id.values(), key=order_key), warnings, conflicts


def build_learner_state(context: Mapping[str, Any]) -> dict[str, Any]:
    """Return local evidence-ledger and state suggestions; never writes storage.

    Required context keys are ``authorized_events``, ``current_graph`` and
    ``history_cutoff``. ``scope_map`` and ``existing_state`` are optional.
    ``trusted_event_ids`` must come from the server-side assessment pipeline;
    a client-provided independence claim is not sufficient by itself.
    """
    if not isinstance(context, Mapping):
        raise ValueError("context must be a mapping")
    for required in ("authorized_events", "current_graph", "history_cutoff"):
        if required not in context:
            raise ValueError(f"context.{required} is required")

    cutoff_data = context["history_cutoff"]
    if isinstance(cutoff_data, Mapping):
        cutoff = _parse_time(cutoff_data.get("recorded_at"), "history_cutoff.recorded_at")
        cutoff_sequence = cutoff_data.get("server_sequence")
        if cutoff_sequence is not None and (
            not isinstance(cutoff_sequence, int) or isinstance(cutoff_sequence, bool) or cutoff_sequence < 0
        ):
            raise ValueError("history_cutoff.server_sequence must be an integer")
    else:
        cutoff = _parse_time(cutoff_data, "history_cutoff")
        cutoff_sequence = None

    if not isinstance(context["authorized_events"], list):
        raise ValueError("context.authorized_events must be a list")
    graph = _as_mapping(context["current_graph"])
    nodes = graph.get("nodes", [])
    if not isinstance(nodes, list):
        raise ValueError("context.current_graph.nodes must be a list")

    scope_map = _as_mapping(context.get("scope_map"))
    trusted_ids = {item for item in context.get("trusted_event_ids", []) if isinstance(item, str)}
    trusted_order = _as_mapping(context.get("trusted_event_order"))
    raw_events: list[Any] = []
    previous = _as_mapping(context.get("existing_state"))
    previous_events = previous.get("event_ledger", [])
    if isinstance(previous_events, list):
        for event in previous_events:
            if not isinstance(event, Mapping):
                continue
            raw_event = event.get("raw_event")
            if isinstance(raw_event, Mapping):
                raw_events.append(raw_event)
            else:
                raw_events.append(event)
    raw_events.extend(context["authorized_events"])

    events, warnings, event_id_conflicts = _eligible_events(raw_events, cutoff, cutoff_sequence, trusted_order)
    # Corrections remain in the ledger. Superseded events no longer influence
    # the current suggestion, while still being available for audit/replay.
    event_ids = {event["event_id"] for event in events}
    superseded_ids = {
        event.get("supersedes_event_id")
        for event in events
        if isinstance(event.get("supersedes_event_id"), str)
        and event.get("supersedes_event_id") in event_ids
    }
    for event in events:
        supersedes = event.get("supersedes_event_id")
        if isinstance(supersedes, str) and supersedes not in event_ids:
            warnings.append(f"supersedes_target_not_in_cutoff:{event['event_id']}:{supersedes}")
    effective_events = [event for event in events if event["event_id"] not in superseded_ids]

    event_records: list[dict[str, Any]] = []
    grouped: dict[tuple[str, tuple[str, ...], str], list[dict[str, Any]]] = defaultdict(list)
    unmapped: list[str] = []
    for event in events:
        scope = _as_mapping(event.get("scope"))
        capability_id = _scope_identity(scope, event.get("node_id"), scope_map)
        if capability_id is None:
            unmapped.append(event["event_id"])
        signature = _scope_signature(scope, capability_id, scope_map)
        if not signature[1]:
            warnings.append(f"event_without_mappable_coverage:{event['event_id']}")
        status = _status_for_event(event, trusted_ids)
        record = {
            "event_id": event["event_id"],
            "goal_id": event.get("goal_id"),
            "node_id": event.get("node_id"),
            "graph_version": event.get("graph_version"),
            "capability_id": capability_id,
            "scope": {
                "capability_id": capability_id,
                "coverage": list(signature[1]),
                "depth": signature[2],
                "context": scope.get("context") if isinstance(scope.get("context"), str) else "internal ledger replay",
            },
            "kind": event.get("kind"),
            "assessment": event.get("assessment"),
            "event_kind": _event_kind(event),
            "evidence_status": status,
            "supersedes_event_id": event.get("supersedes_event_id"),
            "recorded_at": _iso(event.get("recorded_at")),
            "occurred_at": _iso(event.get("occurred_at")),
            "effective": event["event_id"] not in superseded_ids,
            "raw_event": dict(event),
        }
        event_records.append(record)
        if record["effective"] and capability_id is not None and signature[1]:
            grouped[signature].append({"event": event, "record": record})

    for event_id in unmapped:
        warnings.append(f"unmapped_capability_identity:{event_id}")
    if previous and not previous_events:
        warnings.append("existing_state_summary_not_replayed_without_event_ledger")

    capabilities: list[dict[str, Any]] = []
    for signature, items in sorted(grouped.items(), key=lambda pair: pair[0]):
        capability_id, coverage, depth = signature
        active_records = [item["record"] for item in items]
        statuses = [record["evidence_status"] for record in active_records]
        state_status, conflicts = _aggregate_status(statuses)
        refs = [record["event_id"] for record in active_records]
        error_candidates: list[str] = []
        for item in items:
            candidates = item["event"].get("error_candidates", [])
            if isinstance(candidates, list):
                error_candidates.extend(candidate for candidate in candidates if isinstance(candidate, str))
        capabilities.append({
            "capability_id": capability_id,
            "scope": {"coverage": list(coverage), "depth": depth},
            "evidence_status": state_status,
            "event_refs": refs,
            "evidence_status_by_event": statuses,
            "error_candidates": sorted(set(error_candidates)),
            "conflicts": conflicts,
            "updated_at": max(record["recorded_at"] for record in active_records if record["recorded_at"]),
            "goal_ids": sorted({str(item["event"].get("goal_id")) for item in items if item["event"].get("goal_id") is not None}),
        })

    targets: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, Mapping):
            warnings.append("ignored_non_object_graph_node")
            continue
        node_id = node.get("node_id")
        target_scope = _as_mapping(node.get("scope"))
        matching: list[dict[str, Any]] = []
        for event in effective_events:
            evidence_scope = _as_mapping(event.get("scope"))
            if event.get("kind") == "self_report":
                scope_match = _self_report_matches_exact_scope(
                    evidence_scope, target_scope, scope_map, event.get("node_id"), node_id
                )
            else:
                scope_match = _scope_covers(evidence_scope, target_scope, scope_map, event.get("node_id"), node_id)
            if scope_match:
                matching.append(event)
        refs = [event["event_id"] for event in matching]
        matching_statuses = [_status_for_event(event, trusted_ids) for event in matching]
        target_status, target_conflicts = _aggregate_status(matching_statuses) if matching else ("unknown", [])
        targets.append({
            "goal_id": node.get("goal_id"),
            "node_id": node_id,
            "scope": dict(target_scope),
            "evidence_status": target_status,
            "event_refs": refs,
            "conflicts": target_conflicts,
            "coverage_status": "matched" if refs else "insufficient_or_unmapped",
        })

    result: dict[str, Any] = {
        "status": "ok" if events else "insufficient_evidence",
        "state_version": "evidence-ledger-rules-v1",
        "history_cutoff": cutoff.isoformat().replace("+00:00", "Z"),
        "graph_version": graph.get("version"),
        "event_ledger": event_records,
        "event_id_conflicts": event_id_conflicts,
        "capabilities": capabilities,
        "current_graph_targets": targets,
        "unmapped_event_refs": unmapped,
        "warnings": sorted(set(warnings)),
        "persistence": "suggestion_only",
    }

    bkt_request = _as_mapping(context.get("soft_bkt"))
    if bkt_request.get("enabled") is True:
        from skillsmap_algorithms.learner_modeling.soft_bkt import load_default_config, update_sequence

        config = load_default_config()
        supplied = bkt_request.get("config")
        if isinstance(supplied, Mapping):
            config = {**config, **dict(supplied)}
        for capability in capabilities:
            signature = (
                capability["capability_id"],
                tuple(capability["scope"]["coverage"]),
                capability["scope"]["depth"],
            )
            bkt_items = grouped.get(signature, [])
            observations = []
            for item in bkt_items:
                event = item["event"]
                status = item["record"]["evidence_status"]
                assessment = _as_mapping(event.get("assessment"))
                if status == "verified_independent":
                    observations.append({"correct": assessment.get("result") == "passed", "reliability": 1.0})
                elif status in {"assisted_success", "assisted_difficulty"}:
                    observations.append({"correct": assessment.get("result") == "passed", "reliability": config.get("assisted_weight", 0.2)})
            capability["soft_bkt"] = {
                "probability": update_sequence(observations, config),
                "config_version": config.get("version", "unversioned"),
                "calibration": "uncalibrated_configured_baseline",
            }
        result["soft_bkt"] = {"enabled": True, "config_version": config.get("version", "unversioned")}
    else:
        result["soft_bkt"] = {"enabled": False}
    return result
