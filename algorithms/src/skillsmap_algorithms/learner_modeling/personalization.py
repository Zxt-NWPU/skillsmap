"""Pure, scope-bound decision hints derived from the current evidence ledger.

This module does not authenticate ledger inputs or infer mastery. The caller
must supply the current server-authorized ledger snapshot. It only translates
that snapshot into explainable, node-local planning hints.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping


METHOD_VERSION = "ledger-personalization-rules-v1.1.0"
LEDGER_VERSION = "evidence-ledger-rules-v1"
_DEPTHS = {"basic", "application", "deep", "unspecified"}
_EVIDENCE_STATUSES = {
    "verified_independent",
    "observed_difficulty",
    "assisted_performance",
    "assisted_performance_with_difficulty",
    "assessment_unknown_independence",
    "observed_failure_unknown_independence",
    "self_reported",
    "mock_only",
    "learning_activity_only",
    "feedback_only",
    "inconclusive",
    "conflicted",
    "unknown",
}


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _scope_signature(scope: Any) -> tuple[Any, ...] | None:
    if not isinstance(scope, Mapping):
        return None
    capability_id = scope.get("capability_id")
    coverage = scope.get("coverage")
    depth = scope.get("depth")
    context = scope.get("context")
    if (
        capability_id is not None and (not isinstance(capability_id, str) or not capability_id.strip())
        or not isinstance(coverage, list)
        or not coverage
        or any(not isinstance(item, str) or not item.strip() for item in coverage)
        or depth not in _DEPTHS
        or not isinstance(context, str)
        or not context.strip()
    ):
        return None
    return capability_id, tuple(sorted(set(coverage))), depth, context


def _decision_hint(status: str) -> tuple[str, list[str]]:
    if status == "verified_independent":
        return "advance", ["current_independent_evidence_covers_scope"]
    if status == "observed_difficulty":
        return "targeted_review", ["independent_check_found_difficulty"]
    if status == "self_reported":
        return "check_or_review", ["self_report_is_not_verified_mastery"]
    if status in {"assisted_performance", "assisted_performance_with_difficulty"}:
        return "independent_check_or_review", ["assisted_result_is_not_independent_mastery"]
    if status in {"assessment_unknown_independence", "observed_failure_unknown_independence"}:
        return "check_or_review", ["assessment_independence_is_unknown"]
    if status == "feedback_only":
        return "review_feedback", ["practice_feedback_is_not_an_assessment"]
    if status == "learning_activity_only":
        return "review_activity_then_check", ["learning_activity_is_not_an_assessment"]
    if status == "mock_only":
        return "check_or_review", ["mock_result_is_not_verified"]
    if status == "inconclusive":
        return "check_or_review", ["assessment_was_inconclusive"]
    if status == "conflicted":
        return "review_evidence", ["evidence_conflict_requires_review"]
    return "unknown", ["no_current_mapped_evidence"]


def build_personalization_state(
    capability_state: Any,
    graph: Any,
    *,
    goal_id: str | None = None,
    history_cursor: Any = None,
    practice_feedback: Any = None,
) -> dict[str, Any]:
    """Bind current ledger target rows to this graph and summarize action hints.

    A ledger row is usable only when its graph version, target goal, node ID,
    and full scope match the current graph. Event IDs are copied for
    explanations only; they do not authenticate or promote the row.
    """
    warnings: list[str] = []
    if not isinstance(capability_state, Mapping) or not isinstance(graph, Mapping):
        return {
            "status": "needs_input", "by_node": {},
            "warnings": ["current_ledger_and_graph_required"],
            "method_version": METHOD_VERSION,
        }
    if capability_state.get("state_version") != LEDGER_VERSION:
        return {
            "status": "needs_input", "by_node": {},
            "warnings": ["versioned_evidence_ledger_required"],
            "method_version": METHOD_VERSION,
        }

    graph_version = graph.get("graph_version", graph.get("version"))
    if graph_version is None or capability_state.get("graph_version") != graph_version:
        return {
            "status": "needs_review", "by_node": {},
            "warnings": ["learner_state_graph_version_mismatch"],
            "method_version": METHOD_VERSION,
        }

    cutoff = _parse_time(capability_state.get("history_cutoff"))
    if cutoff is None:
        return {
            "status": "needs_review", "by_node": {},
            "warnings": ["learner_state_history_cutoff_invalid"],
            "method_version": METHOD_VERSION,
        }
    if history_cursor is not None:
        requested_cutoff = _parse_time(history_cursor)
        if requested_cutoff is None:
            # Some existing planner callers use an opaque cursor token rather
            # than a timestamp. The ledger's own validated cutoff remains the
            # source of truth; only a comparable timestamp can contradict it.
            warnings.append("planner_history_cursor_opaque_not_compared")
        elif requested_cutoff != cutoff:
            return {
                "status": "needs_review", "by_node": {},
                "warnings": ["learner_state_history_cutoff_mismatch"],
                "method_version": METHOD_VERSION,
            }

    expected_goal_id = goal_id or graph.get("goal_id")
    if not isinstance(expected_goal_id, str) or not expected_goal_id.strip():
        return {
            "status": "needs_review", "by_node": {},
            "warnings": ["current_graph_goal_identity_required"],
            "method_version": METHOD_VERSION,
        }

    raw_nodes = graph.get("nodes")
    if not isinstance(raw_nodes, list):
        return {
            "status": "needs_input", "by_node": {},
            "warnings": ["current_graph_nodes_required"],
            "method_version": METHOD_VERSION,
        }
    nodes: dict[str, Mapping[str, Any]] = {}
    duplicate_nodes: set[str] = set()
    for node in raw_nodes:
        if not isinstance(node, Mapping):
            continue
        node_id = node.get("node_id")
        if not isinstance(node_id, str) or not node_id.strip():
            continue
        if node_id in nodes:
            duplicate_nodes.add(node_id)
        else:
            nodes[node_id] = node

    by_node: dict[str, dict[str, Any]] = {}
    for node_id, node in nodes.items():
        signature = _scope_signature(node.get("scope"))
        by_node[node_id] = {
            "node_id": node_id,
            "evidence_status": "unknown",
            "decision_hint": "unknown",
            "event_refs": [],
            "reason_codes": ["duplicate_graph_node_identity" if node_id in duplicate_nodes else "no_current_mapped_evidence"],
            "scope": dict(node.get("scope")) if isinstance(node.get("scope"), Mapping) else None,
        }
        if signature is None:
            by_node[node_id]["reason_codes"] = ["current_graph_scope_invalid"]
        if node_id in duplicate_nodes:
            warnings.append(f"duplicate_graph_node_identity:{node_id}")

    rows = capability_state.get("current_graph_targets")
    if not isinstance(rows, list):
        return {
            "status": "needs_review", "by_node": by_node,
            "warnings": ["current_graph_target_rows_required"],
            "graph_version": graph_version,
            "history_cutoff": capability_state.get("history_cutoff"),
            "method_version": METHOD_VERSION,
        }

    row_counts: dict[str, int] = {}
    for row in rows:
        if isinstance(row, Mapping) and isinstance(row.get("node_id"), str):
            row_counts[row["node_id"]] = row_counts.get(row["node_id"], 0) + 1

    for row in rows:
        if not isinstance(row, Mapping):
            warnings.append("ignored_non_object_ledger_target")
            continue
        node_id = row.get("node_id")
        if not isinstance(node_id, str) or node_id not in by_node:
            warnings.append("ledger_target_node_not_in_current_graph")
            continue
        if node_id in duplicate_nodes or row_counts.get(node_id) != 1:
            by_node[node_id] = {
                **by_node[node_id],
                "reason_codes": ["ledger_target_identity_ambiguous"],
            }
            warnings.append(f"ledger_target_identity_ambiguous:{node_id}")
            continue
        if row.get("goal_id") != expected_goal_id:
            warnings.append(f"cross_goal_ledger_target_ignored:{node_id}")
            by_node[node_id]["reason_codes"] = ["ledger_target_goal_mismatch"]
            continue
        graph_scope = _scope_signature(nodes[node_id].get("scope"))
        ledger_scope = _scope_signature(row.get("scope"))
        if graph_scope is None or ledger_scope is None or graph_scope != ledger_scope:
            warnings.append(f"ledger_target_scope_mismatch:{node_id}")
            by_node[node_id]["reason_codes"] = ["ledger_target_scope_mismatch"]
            continue

        raw_refs = row.get("event_refs")
        event_refs = list(dict.fromkeys(
            value for value in raw_refs if isinstance(value, str) and value.strip()
        )) if isinstance(raw_refs, list) else []
        status = row.get("evidence_status")
        reasons: list[str] = []
        if row.get("coverage_status") != "matched":
            status = "unknown"
            reasons.append("ledger_coverage_not_matched")
        if row.get("conflicts"):
            status = "conflicted"
            reasons.append("evidence_conflict_requires_review")
        if status not in _EVIDENCE_STATUSES:
            status = "unknown"
            reasons.append("ledger_evidence_status_unknown")
        if status == "verified_independent" and not event_refs:
            status = "unknown"
            reasons.append("verified_ledger_row_missing_event_refs")
        hint, hint_reasons = _decision_hint(status)
        by_node[node_id] = {
            "node_id": node_id,
            "evidence_status": status,
            "decision_hint": hint,
            "event_refs": event_refs,
            "reason_codes": list(dict.fromkeys([*reasons, *hint_reasons])),
            "scope": dict(row["scope"]),
        }

    # Practice is an advice hint only. Its IDs never become formal event refs,
    # and it cannot replace independent evidence or satisfy a prerequisite.
    feedback_by_node: dict[str, list[dict[str, Any]]] = {}
    for item in practice_feedback if isinstance(practice_feedback, list) else []:
        if not isinstance(item, Mapping):
            continue
        node_id = item.get("node_id")
        node = nodes.get(node_id) if isinstance(node_id, str) else None
        created = _parse_time(item.get("updated_at"))
        supplied_scope = _scope_signature(item.get("scope"))
        target_scope = _scope_signature(node.get("scope")) if node else None
        if (not node or node_id in duplicate_nodes or item.get("goal_id") != expected_goal_id
            or item.get("graph_version") != graph_version
            or item.get("goal_version") != graph.get("goal_version")
            or not created or created > cutoff or not supplied_scope or not target_scope
            or supplied_scope[0] != target_scope[0] or supplied_scope[2:] != target_scope[2:]
            or not set(supplied_scope[1]).issubset(target_scope[1])
            or not isinstance(item.get("record_id"), str) or not item["record_id"]
            or item.get("basis") not in {"rule_practice", "ai_feedback"}):
            warnings.append("practice_feedback_not_bound_to_current_scope")
            continue
        feedback_by_node.setdefault(node_id, []).append(dict(item))
    for node_id, items in feedback_by_node.items():
        latest = max(items, key=lambda item: (_parse_time(item["updated_at"]), item["record_id"]))
        hint = by_node[node_id]
        hint["feedback_refs"] = [latest["record_id"]]
        hint["feedback_scope"] = dict(latest["scope"])
        hint["reason_codes"] = list(dict.fromkeys([*hint["reason_codes"], "practice_feedback_not_assessment"]))
        if hint["evidence_status"] == "unknown":
            hint.update(evidence_status="feedback_only", decision_hint="review_feedback")

    return {
        "status": "ok",
        "by_node": by_node,
        "warnings": sorted(set(warnings)),
        "goal_id": expected_goal_id,
        "graph_version": graph_version,
        "history_cutoff": capability_state.get("history_cutoff"),
        "method_version": METHOD_VERSION,
        "persistence": "suggestion_only",
    }
