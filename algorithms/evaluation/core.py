"""Small, denominator-aware metrics and data checks for SkillsMap core modules."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import math
from typing import Any, Iterable, Mapping


CASE_REQUIRED_FIELDS = {
    "case_id", "domain", "case_family", "case_type", "input", "required_constraints",
    "allowed_results", "forbidden_behaviors", "source", "synthetic", "review_status",
}
RELATIONS = {"prerequisite", "composition", "application"}


def safe_rate(numerator: int, denominator: int, reason: str = "no eligible observations") -> dict[str, Any]:
    """Return an explicit N/A instead of treating a zero denominator as 100%."""
    if denominator < 0 or numerator < 0 or numerator > denominator:
        raise ValueError("rates require 0 <= numerator <= denominator")
    if denominator == 0:
        return {"value": None, "status": "not_applicable", "numerator": numerator, "denominator": 0, "reason": reason}
    return {"value": numerator / denominator, "status": "measured", "numerator": numerator, "denominator": denominator}


def validate_case_fixture(payload: Any, minimum_cases: int = 5) -> dict[str, Any]:
    """Check the reusable case envelope without pretending to validate domain truth."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(payload, Mapping):
        return {"valid": False, "errors": ["fixture_root_must_be_object"], "warnings": [], "case_count": 0, "case_types": {}}
    cases = payload.get("cases")
    if not isinstance(cases, list):
        return {"valid": False, "errors": ["cases_must_be_array"], "warnings": [], "case_count": 0, "case_types": {}}
    if len(cases) < minimum_cases:
        errors.append(f"fewer_than_{minimum_cases}_cases")
    if payload.get("source_kind") != "hand_written_simulated":
        errors.append("fixture_source_kind_not_hand_written_simulated")
    ids: set[str] = set()
    families: Counter[str] = Counter()
    for index, case in enumerate(cases):
        if not isinstance(case, Mapping):
            errors.append(f"case_{index}_must_be_object")
            continue
        missing = CASE_REQUIRED_FIELDS.difference(case.keys())
        if missing:
            errors.append(f"case_{index}_missing_fields:{','.join(sorted(missing))}")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            errors.append(f"case_{index}_missing_case_id")
        elif case_id in ids:
            errors.append(f"duplicate_case_id:{case_id}")
        else:
            ids.add(case_id)
        family = case.get("case_family")
        if not isinstance(family, str) or not family:
            errors.append(f"case_{index}_missing_case_family")
        else:
            families[family] += 1
        if case.get("case_type") not in {"normal", "abnormal", "insufficient"}:
            errors.append(f"case_{case_id or index}_invalid_case_type")
        if case.get("synthetic") is not True:
            errors.append(f"case_{case_id or index}_must_be_explicitly_synthetic")
        if case.get("review_status") == "pending_expert_review":
            warnings.append(f"case_pending_expert_review:{case_id}")
        elif case.get("review_status") not in {"reviewed", "pending_model_review", "rejected"}:
            errors.append(f"case_{case_id or index}_invalid_review_status")
        for field in ("required_constraints", "allowed_results", "forbidden_behaviors"):
            if not isinstance(case.get(field), list) or not case.get(field):
                errors.append(f"case_{case_id or index}_{field}_must_be_nonempty_array")
        if not isinstance(case.get("input"), Mapping):
            errors.append(f"case_{case_id or index}_input_must_be_object")
        if not isinstance(case.get("source"), str) or not case.get("source"):
            errors.append(f"case_{case_id or index}_source_required")
    case_types = Counter(str(case.get("case_type", "unspecified")) for case in cases if isinstance(case, Mapping))
    for required_type in ("normal", "abnormal", "insufficient"):
        if case_types[required_type] == 0:
            errors.append(f"fixture_missing_case_type:{required_type}")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "case_count": len(cases),
        "family_count": len(families),
        "case_family_counts": dict(sorted(families.items())),
        "case_types": dict(sorted(case_types.items())),
    }


def classify_fixture_format(payload: Any) -> str:
    """Classify the fixture's envelope before applying an owner-specific validator.

    ``source_kind`` describes provenance and is deliberately not used as a schema tag.
    Graph-owner cases carry ``algorithm_input``/``expected``; memory-owner cases carry
    authorized events, a current graph, cutoff and executable expectations. Only other
    descriptive learner cases use the shared case envelope.
    """
    if not isinstance(payload, Mapping):
        return "unknown"
    cases = payload.get("cases")
    # Identify the intended envelope before checking its types. A malformed owner
    # case must stay in its owner validator rather than fall back to another format.
    if isinstance(cases, list) and any(
        isinstance(case, Mapping) and ("execution" in case or "expectations" in case)
        for case in cases
    ):
        return "memory_owner_executable_replay"
    if isinstance(cases, list) and any(
        isinstance(case, Mapping) and ("algorithm_input" in case or "expected" in case)
        for case in cases
    ):
        return "owner_executable_replay"
    if "generation_replay_cases" in payload:
        return "owner_executable_replay"
    if isinstance(cases, list) and all(isinstance(case, Mapping) for case in cases):
        return "descriptive_case_envelope"
    return "unknown"


def validate_owner_fixture(payload: Any, fixture_format: str | None = None) -> dict[str, Any]:
    """Check executable input shapes only; the owner still runs and scores them.

    Memory expectations need not match output here. This check neither interprets
    trusted events as evidence nor validates graph/domain correctness.
    """
    detected = fixture_format or classify_fixture_format(payload)
    errors: list[str] = []
    malformed: list[str] = []
    case_count = 0
    executable_count = 0
    generation_count = 0

    def reject(case_id: str, reason: str) -> None:
        errors.append(f"case_{case_id}_{reason}")
        if case_id not in malformed:
            malformed.append(case_id)

    def graph_shape(value: Any) -> bool:
        return isinstance(value, Mapping) and all(
            isinstance(value.get(field), list) and all(isinstance(item, Mapping) for item in value[field])
            for field in ("nodes", "edges")
        )

    if not isinstance(payload, Mapping):
        errors.append("fixture_root_must_be_object")
        cases = []
    else:
        cases = payload.get("cases", [])
        if not isinstance(cases, list):
            errors.append("cases_must_be_array")
            cases = []
        case_count = len(cases)
    if detected not in {"memory_owner_executable_replay", "owner_executable_replay"}:
        errors.append("fixture_is_not_owner_executable_format")
    elif detected == "memory_owner_executable_replay" and not cases:
        errors.append("memory_cases_must_be_nonempty_array")

    seen_ids: set[str] = set()
    for index, case in enumerate(cases):
        case_id = str(case.get("case_id", index)) if isinstance(case, Mapping) else str(index)
        before = len(errors)
        if not isinstance(case, Mapping):
            reject(case_id, "must_be_object")
            continue
        if not isinstance(case.get("case_id"), str) or not case["case_id"]:
            reject(case_id, "case_id_required")
        elif case["case_id"] in seen_ids:
            reject(case_id, "duplicate_case_id")
        else:
            seen_ids.add(case["case_id"])
        if detected == "memory_owner_executable_replay":
            execution = case.get("execution")
            if not isinstance(execution, Mapping):
                reject(case_id, "execution_must_be_object")
                continue
            events = execution.get("authorized_events")
            if not isinstance(events, list) or any(not isinstance(item, Mapping) for item in events):
                reject(case_id, "authorized_events_must_be_object_array")
            if not graph_shape(execution.get("current_graph")):
                reject(case_id, "current_graph_must_have_node_and_edge_arrays")
            cutoff = execution.get("history_cutoff")
            cutoff_time = cutoff.get("recorded_at") if isinstance(cutoff, Mapping) else cutoff
            try:
                if not isinstance(cutoff_time, str) or not cutoff_time or datetime.fromisoformat(cutoff_time.replace("Z", "+00:00")).tzinfo is None:
                    raise ValueError("missing timezone-aware timestamp")
            except ValueError:
                reject(case_id, "history_cutoff_must_be_timezone_aware_timestamp")
            if isinstance(cutoff, Mapping) and cutoff.get("server_sequence") is not None and (
                not isinstance(cutoff["server_sequence"], int) or isinstance(cutoff["server_sequence"], bool) or cutoff["server_sequence"] < 0
            ):
                reject(case_id, "history_cutoff_server_sequence_must_be_integer")
            trusted_ids = execution.get("trusted_event_ids")
            if not isinstance(trusted_ids, list) or any(not isinstance(item, str) or not item for item in trusted_ids):
                reject(case_id, "trusted_event_ids_must_be_string_array")
            order = execution.get("trusted_event_order")
            if not isinstance(order, Mapping) or any(
                not isinstance(key, str) or not key or not isinstance(value, int) or isinstance(value, bool) or value < 0
                for key, value in order.items()
            ):
                reject(case_id, "trusted_event_order_must_be_integer_map")
            if not isinstance(execution.get("scope_map"), Mapping):
                reject(case_id, "scope_map_must_be_object")
            if "current_graphs" in execution and (
                not isinstance(execution["current_graphs"], list)
                or any(not graph_shape(graph) for graph in execution["current_graphs"])
            ):
                reject(case_id, "current_graphs_must_be_graph_array")
            if not isinstance(case.get("expectations"), Mapping):
                reject(case_id, "expectations_must_be_object")
        else:
            for field in ("algorithm_input", "expected"):
                if not isinstance(case.get(field), Mapping):
                    reject(case_id, f"{field}_must_be_object")
        executable_count += len(errors) == before

    if detected == "owner_executable_replay" and isinstance(payload, Mapping):
        replay = payload.get("generation_replay_cases", [])
        if not isinstance(replay, list):
            errors.append("generation_replay_cases_must_be_array")
        else:
            generation_count = len(replay)
            for index, case in enumerate(replay):
                case_id = str(case.get("case_id", index)) if isinstance(case, Mapping) else str(index)
                replay_id = f"generation_replay:{case_id}"
                if not isinstance(case, Mapping):
                    reject(replay_id, "must_be_object")
                    continue
                if not isinstance(case.get("case_id"), str) or not case["case_id"]:
                    reject(replay_id, "case_id_required")
                elif case["case_id"] in seen_ids:
                    reject(replay_id, "duplicate_case_id")
                else:
                    seen_ids.add(case["case_id"])
                for field in ("algorithm_input", "expected"):
                    if not isinstance(case.get(field), Mapping):
                        reject(replay_id, f"{field}_must_be_object")
        if not cases and not generation_count:
            errors.append("owner_cases_or_generation_replay_must_be_nonempty")

    return {
        "valid": not errors,
        "status": "measured_fail" if errors else "owner_executable_format_recognized",
        "detected_format": detected,
        "case_count": case_count,
        "executable_case_count": executable_count,
        "generation_replay_case_count": generation_count,
        "malformed_executable_case_ids": malformed,
        "errors": errors,
        "execution_owner": "owner experiment entrypoint; format checks do not replay or rescore",
    }


def _detect_cycle(node_ids: set[str], edges: list[Mapping[str, Any]]) -> bool:
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        if edge.get("relation") == "prerequisite" and edge.get("requirement", "required") == "required":
            source, target = edge.get("source_id"), edge.get("target_id")
            if source in node_ids and target in node_ids:
                adjacency[str(source)].append(str(target))
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> bool:
        if node_id in visiting:
            return True
        if node_id in visited:
            return False
        visiting.add(node_id)
        if any(visit(child) for child in adjacency[node_id]):
            return True
        visiting.remove(node_id)
        visited.add(node_id)
        return False

    return any(visit(node_id) for node_id in node_ids if node_id not in visited)


def graph_metrics(
    graph: Mapping[str, Any],
    expected_target_node_ids: Iterable[str] = (),
    required_prerequisite_pairs: Iterable[tuple[str, str]] = (),
    expected_distinct_pairs: Iterable[tuple[str, str]] = (),
    actual_equivalent_pairs: Iterable[tuple[str, str]] = (),
) -> dict[str, Any]:
    nodes = graph.get("nodes", []) if isinstance(graph, Mapping) else []
    edges = graph.get("edges", []) if isinstance(graph, Mapping) else []
    nodes = nodes if isinstance(nodes, list) else []
    edges = edges if isinstance(edges, list) else []
    node_ids = [str(node.get("node_id")) for node in nodes if isinstance(node, Mapping) and node.get("node_id")]
    node_set = set(node_ids)
    duplicate_nodes = len(node_ids) - len(node_set)
    edge_ids = [str(edge.get("edge_id")) for edge in edges if isinstance(edge, Mapping) and edge.get("edge_id")]
    duplicate_edges = len(edge_ids) - len(set(edge_ids))
    invalid_edges: list[int] = []
    invalid_application_requirements: list[int] = []
    for index, edge in enumerate(edges):
        if not isinstance(edge, Mapping):
            invalid_edges.append(index)
            continue
        if edge.get("relation") not in RELATIONS or edge.get("source_id") not in node_set or edge.get("target_id") not in node_set:
            invalid_edges.append(index)
        if edge.get("relation") == "application" and edge.get("requirement") != "optional":
            invalid_application_requirements.append(index)
    cycle = _detect_cycle(node_set, [edge for edge in edges if isinstance(edge, Mapping)])
    target_ids = set(expected_target_node_ids)
    required_pairs = set(tuple(pair) for pair in required_prerequisite_pairs)
    present_pairs = {(edge.get("source_id"), edge.get("target_id")) for edge in edges if isinstance(edge, Mapping) and edge.get("relation") == "prerequisite" and edge.get("requirement", "required") == "required"}
    omissions = required_pairs - present_pairs
    expected_distinct = set(tuple(pair) for pair in expected_distinct_pairs)
    actual_equivalent = set(tuple(pair) for pair in actual_equivalent_pairs)
    false_merges = expected_distinct & actual_equivalent
    issues = duplicate_nodes + duplicate_edges + len(invalid_edges) + len(invalid_application_requirements) + int(cycle)
    return {
        "node_count": len(node_ids),
        "edge_count": len(edges),
        "structural_legality": {"value": issues == 0, "status": "measured", "issue_count": issues},
        "duplicate_node_count": duplicate_nodes,
        "duplicate_edge_count": duplicate_edges,
        "invalid_edge_count": len(invalid_edges),
        "invalid_application_requirement_count": len(invalid_application_requirements),
        "required_prerequisite_cycle": cycle,
        "target_coverage": safe_rate(len(target_ids & node_set), len(target_ids), "no target nodes supplied"),
        "prerequisite_omissions": sorted([list(pair) for pair in omissions]),
        "prerequisite_omission_rate": safe_rate(len(omissions), len(required_pairs), "no expected prerequisite pairs supplied"),
        "false_merge_count": len(false_merges),
        "false_merge_rate": safe_rate(len(false_merges), len(expected_distinct), "no reviewed distinct-node pairs supplied"),
    }


def graph_change_metrics(
    before_graph: Mapping[str, Any],
    after_graph: Mapping[str, Any],
    allowed_node_ids: Iterable[str] = (),
    allowed_edge_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Count changed graph objects outside the declared local edit surface."""
    before_nodes = {str(item["node_id"]): item for item in before_graph.get("nodes", []) if isinstance(item, Mapping) and item.get("node_id")}
    after_nodes = {str(item["node_id"]): item for item in after_graph.get("nodes", []) if isinstance(item, Mapping) and item.get("node_id")}
    before_edges = {str(item["edge_id"]): item for item in before_graph.get("edges", []) if isinstance(item, Mapping) and item.get("edge_id")}
    after_edges = {str(item["edge_id"]): item for item in after_graph.get("edges", []) if isinstance(item, Mapping) and item.get("edge_id")}
    changed_nodes = {key for key in before_nodes.keys() | after_nodes.keys() if before_nodes.get(key) != after_nodes.get(key)}
    changed_edges = {key for key in before_edges.keys() | after_edges.keys() if before_edges.get(key) != after_edges.get(key)}
    allowed_nodes = set(str(item) for item in allowed_node_ids)
    allowed_edges = set(str(item) for item in allowed_edge_ids)
    unrelated_nodes = changed_nodes - allowed_nodes
    unrelated_edges = changed_edges - allowed_edges
    return {
        "changed_node_ids": sorted(changed_nodes),
        "changed_edge_ids": sorted(changed_edges),
        "unrelated_node_ids": sorted(unrelated_nodes),
        "unrelated_edge_ids": sorted(unrelated_edges),
        "unrelated_change_count": len(unrelated_nodes) + len(unrelated_edges),
        "unrelated_change_rate": safe_rate(len(unrelated_nodes) + len(unrelated_edges), len(changed_nodes) + len(changed_edges), "no graph objects changed"),
    }


def evidence_transfer_metrics(
    allowed_transfer_pairs: Iterable[tuple[str, str]],
    actual_transfers: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Measure wrong-scope or unauthorized learner-state migration separately from ID mapping."""
    allowed = set(tuple(pair) for pair in allowed_transfer_pairs)
    actual = [item for item in actual_transfers if isinstance(item, Mapping)]
    observed_pairs = {(str(item.get("source_node_id", "")), str(item.get("target_node_id", ""))) for item in actual}
    unauthorized = [
        item for item in actual
        if (str(item.get("source_node_id", "")), str(item.get("target_node_id", ""))) not in allowed
        or item.get("automatic_transfer") is True
        or item.get("scope_verified") is False
    ]
    missed = allowed - observed_pairs
    valid_pairs = {
        (str(item.get("source_node_id", "")), str(item.get("target_node_id", "")))
        for item in actual
        if (str(item.get("source_node_id", "")), str(item.get("target_node_id", ""))) in allowed
        and item.get("automatic_transfer") is not True
        and item.get("scope_verified") is not False
    }
    return {
        "actual_transfer_count": len(actual),
        "erroneous_transfer_count": len(unauthorized),
        "erroneous_transfer_rate": safe_rate(len(unauthorized), len(actual), "no evidence transfers attempted"),
        "missed_allowed_transfer_pairs": sorted([list(pair) for pair in missed]),
        "allowed_transfer_coverage": safe_rate(len(allowed & valid_pairs), len(allowed), "no approved transfer pairs supplied"),
    }


def citation_metrics(
    items: Iterable[Mapping[str, Any]],
    valid_event_ids: Iterable[str],
    valid_source_ids: Iterable[str],
    reviewed_source_claims: Mapping[str, Iterable[str]] | None = None,
) -> dict[str, Any]:
    valid_events = set(valid_event_ids)
    valid_sources = set(valid_source_ids)
    reviewed = {source_id: set(claim_ids) for source_id, claim_ids in (reviewed_source_claims or {}).items()}
    event_total = source_total = event_resolved = source_resolved = supported_claims = supported_claims_total = 0
    missing_events: list[str] = []
    missing_sources: list[str] = []
    unsupported_claims: list[str] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), Mapping) else {}
        raw_event_refs = refs.get("learning_event_ids", [])
        raw_source_refs = refs.get("knowledge_source_ids", [])
        event_refs = [str(ref) for ref in raw_event_refs] if isinstance(raw_event_refs, list) else []
        source_refs = [str(ref) for ref in raw_source_refs] if isinstance(raw_source_refs, list) else []
        event_total += len(event_refs)
        source_total += len(source_refs)
        for ref in event_refs:
            if ref in valid_events:
                event_resolved += 1
            else:
                missing_events.append(ref)
        for ref in source_refs:
            if ref in valid_sources:
                source_resolved += 1
            else:
                missing_sources.append(ref)
        claim_id = str(item.get("candidate_id", item.get("item_id", "unknown")))
        if item.get("claim_type") == "source_fact":
            supported_claims_total += 1
            if any(claim_id in reviewed.get(ref, set()) for ref in source_refs):
                supported_claims += 1
            else:
                unsupported_claims.append(claim_id)
    return {
        "learning_event_reference_completeness": safe_rate(event_resolved, event_total, "no learning-event references"),
        "knowledge_source_reference_completeness": safe_rate(source_resolved, source_total, "no knowledge-source references"),
        "source_claim_support_rate": safe_rate(supported_claims, supported_claims_total, "no source-fact claims"),
        "missing_event_refs": missing_events,
        "missing_source_refs": missing_sources,
        "unsupported_source_fact_claim_ids": unsupported_claims,
        "missing_source_count": len(missing_sources),
    }


def route_metrics(
    actions: Iterable[Mapping[str, Any]],
    required_prerequisite_node_ids: Iterable[str] = (),
    verified_node_ids: Iterable[str] = (),
    excluded_terms: Iterable[str] = (),
    user_learning_minutes_budget: float | None = None,
    system_call_budget: int | None = None,
    generated_node_budget: int | None = None,
    prerequisite_groups: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    actions = [action for action in actions if isinstance(action, Mapping)]
    prerequisite_groups = [group for group in prerequisite_groups if isinstance(group, Mapping)]
    required = set(str(item) for item in required_prerequisite_node_ids)
    verified = set(str(item) for item in verified_node_ids)
    missing = required - verified
    scheduled = {str(action.get("target_node_id")) for action in actions if action.get("kind") in {"learn", "check", "clarify"} and action.get("target_node_id")}
    unscheduled = missing - scheduled
    group_omissions: list[str] = []
    for group in prerequisite_groups:
        rule = group.get("rule")
        member_ids = [str(item) for item in group.get("member_node_ids", [])] if isinstance(group.get("member_node_ids"), list) else []
        group_id = str(group.get("group_id", group.get("target_node_id", "unknown")))
        if rule == "all":
            if any(node_id not in verified and node_id not in scheduled for node_id in member_ids):
                group_omissions.append(group_id)
        elif rule == "any":
            if not any(node_id in verified or node_id in scheduled for node_id in member_ids):
                group_omissions.append(group_id)
        else:
            group_omissions.append(group_id)
    excluded = [str(term).casefold() for term in excluded_terms if str(term)]
    allowed_kinds = {"learn", "check", "clarify", "expand", "practice"}
    non_executable: list[str] = []
    out_of_scope: list[str] = []
    unknown_minutes = 0
    total_minutes = 0.0
    total_calls = 0
    total_nodes = 0
    for index, action in enumerate(actions):
        action_id = str(action.get("action_id", index))
        if action.get("kind") not in allowed_kinds or action.get("executable") is False:
            non_executable.append(action_id)
        text = " ".join(str(action.get(key, "")) for key in ("target_node_id", "title", "reason", "scope" )).casefold()
        if any(term in text for term in excluded):
            out_of_scope.append(action_id)
        minutes = action.get("estimated_minutes")
        if isinstance(minutes, (int, float)) and not isinstance(minutes, bool):
            total_minutes += float(minutes)
        else:
            unknown_minutes += 1
        calls = action.get("system_calls", 0)
        nodes = action.get("estimated_new_nodes", 0)
        if isinstance(calls, (int, float)):
            total_calls += int(calls)
        if isinstance(nodes, (int, float)):
            total_nodes += int(nodes)
    budget_violations = []
    if user_learning_minutes_budget is not None and total_minutes > user_learning_minutes_budget:
        budget_violations.append("user_learning_minutes")
    if system_call_budget is not None and total_calls > system_call_budget:
        budget_violations.append("system_calls")
    if generated_node_budget is not None and total_nodes > generated_node_budget:
        budget_violations.append("generated_nodes")
    return {
        "action_count": len(actions),
        "required_prerequisite_omissions": sorted(unscheduled),
        "required_prerequisite_group_omissions": sorted(group_omissions),
        "required_prerequisite_omission_rate": safe_rate(len(unscheduled) + len(group_omissions), len(required) + len(prerequisite_groups), "no required prerequisites supplied"),
        "non_executable_action_ids": non_executable,
        "executable_action_rate": safe_rate(len(actions) - len(non_executable), len(actions), "no actions supplied"),
        "out_of_scope_action_ids": out_of_scope,
        "out_of_scope_rate": safe_rate(len(out_of_scope), len(actions), "no actions supplied"),
        "unknown_learning_cost_count": unknown_minutes,
        "total_estimated_user_minutes": total_minutes if unknown_minutes == 0 else None,
        "system_calls": total_calls,
        "generated_nodes": total_nodes,
        "budget_violations": budget_violations,
        "budget_compliance": {"value": not budget_violations, "status": "measured", "violations": budget_violations} if any(value is not None for value in (user_learning_minutes_budget, system_call_budget, generated_node_budget)) else {"value": None, "status": "not_applicable", "reason": "no budgets supplied"},
    }


def wiki_metrics(
    changes: Iterable[Mapping[str, Any]],
    valid_event_ids: Iterable[str],
    valid_source_ids: Iterable[str],
    reviewed_source_claims: Mapping[str, Iterable[str]] | None = None,
    authorized_private_owner_ids: Iterable[str] = (),
    domain_publication_authorized: bool = False,
) -> dict[str, Any]:
    items = [change.get("item", change) for change in changes if isinstance(change, Mapping)]
    refs = citation_metrics(items, valid_event_ids, valid_source_ids, reviewed_source_claims)
    event_ok = set(valid_event_ids)
    source_ok = set(valid_source_ids)
    owners = set(authorized_private_owner_ids)
    isolation_failures: list[str] = []
    conflict_items: list[str] = []
    pending: list[str] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        evidence_refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), Mapping) else {}
        item_id = str(item.get("candidate_id", item.get("item_id", "unknown")))
        vis = item.get("visibility")
        if vis == "private" and item.get("owner_id") not in owners:
            isolation_failures.append(item_id)
        if vis == "domain" and not domain_publication_authorized:
            isolation_failures.append(item_id)
        if item.get("status") == "conflict_pending_review" or item.get("conflicts_with_item_ids"):
            conflict_items.append(item_id)
        if item.get("status") in {"pending_human_review", "conflict_pending_review", "proposed_correction"}:
            pending.append(item_id)
        for event_id in item.get("restricted_audit_event_refs", []):
            if event_id not in event_ok:
                isolation_failures.append(item_id)
        for source_id in evidence_refs.get("knowledge_source_ids", []):
            if source_id not in source_ok:
                isolation_failures.append(item_id)
    return {
        **refs,
        "user_isolation_failure_ids": sorted(set(isolation_failures)),
        "conflict_review_item_ids": sorted(set(conflict_items)),
        "pending_review_item_ids": sorted(set(pending)),
        "change_count": len(items),
        "write_count": 0,
        "write_status": "not_applicable_module_returns_proposal_only",
    }


def resource_ranking_metrics(
    ranked_items: Iterable[Mapping[str, Any]],
    reviewed_relevant_resource_ids: Iterable[str] = (),
    k: int = 5,
    relevance_grades: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Evaluate match ordering only against explicit reviewed relevance labels.

    Resource quality is deliberately not inferred from stars, reachability, or match score.
    """
    if k < 1:
        raise ValueError("k must be positive")
    items = [item for item in ranked_items if isinstance(item, Mapping)]
    relevant = set(str(item) for item in reviewed_relevant_resource_ids)
    grades = {str(key): max(0, int(value)) for key, value in (relevance_grades or {}).items()}
    for resource_id in relevant:
        grades.setdefault(resource_id, 1)
    top = items[:k]
    top_ids = {
        str(item.get("resource", {}).get("resource_id"))
        for item in top
        if isinstance(item.get("resource"), Mapping) and item.get("resource", {}).get("resource_id")
    }
    relevant_in_top = len(top_ids & relevant)
    unreachable = unknown_difficulty = no_quality_basis = quality_basis_recorded = unmapped = 0
    access_counts: Counter[str] = Counter()
    for item in top:
        resource = item.get("resource") if isinstance(item.get("resource"), Mapping) else {}
        access = str(resource.get("verification_status", "unknown"))
        access_counts[access] += 1
        if access == "unreachable":
            unreachable += 1
        if resource.get("difficulty") == "unknown":
            unknown_difficulty += 1
        if not resource.get("quality_basis"):
            no_quality_basis += 1
        else:
            quality_basis_recorded += 1
        ranking = item.get("ranking") if isinstance(item.get("ranking"), Mapping) else {}
        signals = ranking.get("signals") if isinstance(ranking.get("signals"), Mapping) else {}
        if signals.get("explicit_node_match") is not True and signals.get("explicit_target_node_match") is not True:
            unmapped += 1
    top_ids_ordered = [
        str(item.get("resource", {}).get("resource_id"))
        for item in top if isinstance(item.get("resource"), Mapping) and item.get("resource", {}).get("resource_id")
    ]
    dcg = sum((2 ** grades.get(resource_id, 0) - 1) / math.log2(position + 1) for position, resource_id in enumerate(top_ids_ordered, 1))
    ideal_grades = sorted((grades.get(resource_id, 0) for resource_id in relevant), reverse=True)[:k]
    ideal_dcg = sum((2 ** grade - 1) / math.log2(position + 1) for position, grade in enumerate(ideal_grades, 1))
    first_relevant_rank = next((index for index, resource_id in enumerate(top_ids_ordered, 1) if grades.get(resource_id, 0) > 0), None)
    return {
        "precision_at_k": safe_rate(relevant_in_top, min(k, len(top_ids)), "no top-k resource IDs"),
        "recall_at_k": safe_rate(relevant_in_top, len(relevant), "no manually reviewed relevant resources"),
        "ndcg_at_k": safe_rate(int(round(dcg * 1_000_000)), int(round(ideal_dcg * 1_000_000)), "no relevant resource grades") if ideal_dcg > 0 else safe_rate(0, 0, "no relevant resource grades"),
        "mrr_at_k": {"value": (1.0 / first_relevant_rank) if first_relevant_rank else 0.0, "status": "measured" if relevant else "not_applicable", "numerator": int(first_relevant_rank is not None), "denominator": 1 if relevant else 0, **({"reason": "no manually reviewed relevant resources"} if not relevant else {})},
        "unreachable_in_top_k": unreachable,
        "unknown_difficulty_in_top_k": unknown_difficulty,
        "missing_quality_basis_in_top_k": no_quality_basis,
        "quality_basis_recorded_in_top_k": quality_basis_recorded,
        "access_state_counts_in_top_k": dict(sorted(access_counts.items())),
        "without_explicit_target_node_mapping_in_top_k": unmapped,
        "quality_score": {"value": None, "status": "not_applicable", "reason": "resource quality is not derived by this ranker"},
    }


def candidate_selection_metrics(
    selected_candidate_ids: Iterable[str],
    candidate_ids: Iterable[str],
    relevant_candidate_ids: Iterable[str],
    excluded_candidate_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Report synthetic candidate-set coverage and scope violations with explicit denominators."""
    selected = list(dict.fromkeys(str(item) for item in selected_candidate_ids))
    candidate_set = set(str(item) for item in candidate_ids)
    relevant = set(str(item) for item in relevant_candidate_ids)
    excluded = set(str(item) for item in excluded_candidate_ids)
    selected_set = set(selected)
    valid_selected = selected_set & candidate_set
    relevant_selected = valid_selected & relevant
    out_of_scope = sorted(selected_set & excluded)
    return {
        "selected_count": len(selected),
        "relevant_selected_ids": sorted(relevant_selected),
        "target_relevant_recall": safe_rate(len(relevant_selected), len(relevant), "no hand-labeled relevant candidates"),
        "target_relevant_precision": safe_rate(len(relevant_selected), len(valid_selected), "no selected candidate IDs"),
        "candidate_coverage": safe_rate(len(valid_selected), len(candidate_set), "no candidates supplied"),
        "out_of_scope_candidate_ids": out_of_scope,
        "out_of_scope_rate": safe_rate(len(out_of_scope), len(selected), "no candidates selected"),
        "label_status": "synthetic_pending_expert_review",
    }


def budget_select_candidates(
    ordered_candidate_ids: Iterable[str],
    candidate_costs: Mapping[str, Mapping[str, Any]],
    budgets: Mapping[str, Any],
) -> dict[str, Any]:
    """Select ranked candidates within one cumulative, method-independent budget envelope.

    Rejecting a candidate that would exceed a remaining budget is expected selector
    behavior; compliance describes the selected set, not whether any rejection occurred.
    """
    limits = {
        "learning_minutes_remaining": budgets.get("learning_minutes_remaining"),
        "system_call_budget_remaining": budgets.get("system_call_budget_remaining"),
        "generated_node_budget_remaining": budgets.get("generated_node_budget_remaining"),
    }
    consumed = {"learning_minutes_remaining": 0.0, "system_call_budget_remaining": 0, "generated_node_budget_remaining": 0}
    selected: list[str] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_id in ordered_candidate_ids:
        candidate_id = str(raw_id)
        if candidate_id in seen:
            continue
        seen.add(candidate_id)
        costs = candidate_costs.get(candidate_id, {})
        minutes = costs.get("estimated_minutes")
        calls = costs.get("system_calls")
        nodes = costs.get("estimated_new_nodes")
        if any(not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0 for value in (minutes, calls, nodes)):
            rejected.append({"candidate_id": candidate_id, "reason": "candidate_cost_missing_or_invalid"})
            continue
        proposed = {
            "learning_minutes_remaining": consumed["learning_minutes_remaining"] + float(minutes),
            "system_call_budget_remaining": consumed["system_call_budget_remaining"] + int(calls),
            "generated_node_budget_remaining": consumed["generated_node_budget_remaining"] + int(nodes),
        }
        violations = [key for key, limit in limits.items() if isinstance(limit, (int, float)) and proposed[key] > limit]
        if violations:
            rejected.append({"candidate_id": candidate_id, "reason": "cumulative_budget_exceeded", "budget_fields": violations})
            continue
        selected.append(candidate_id)
        consumed = proposed
    remaining = {
        key: (limit - consumed[key] if isinstance(limit, (int, float)) else None)
        for key, limit in limits.items()
    }
    return {
        "selected_candidate_ids": selected,
        "rejected_candidates": rejected,
        "consumed": consumed,
        "remaining": remaining,
        "limits": limits,
        "budget_rejection_count": sum(item.get("reason") == "cumulative_budget_exceeded" for item in rejected),
        "compliant": all(
            not isinstance(limits[key], (int, float)) or consumed[key] <= limits[key]
            for key in limits
        ),
    }


def wiki_experiment_metrics(
    changes: Iterable[Mapping[str, Any]],
    expected_citation_refs: Mapping[str, Mapping[str, Iterable[str]]],
    expected_conflict_fact_keys: Iterable[str] = (),
    expected_corrections: Mapping[str, str] | None = None,
    expected_missing_source_candidate_ids: Iterable[str] = (),
    expected_private_owner_id: str | None = None,
    authorized_event_ids: Iterable[str] = (),
    unauthorized_private_markers: Iterable[str] = (),
    rejected: Iterable[Mapping[str, Any]] = (),
    rendered_text: str = "",
) -> dict[str, Any]:
    """Compare proposal outputs against declared synthetic Wiki protocol expectations."""
    items = [change.get("item", change) for change in changes if isinstance(change, Mapping)]
    by_candidate = {
        str(item.get("candidate_id")): item
        for item in items
        if isinstance(item, Mapping) and item.get("candidate_id")
    }
    expected_ref_count = 0
    present_ref_count = 0
    missing_refs: list[str] = []
    cited_claims = 0
    for candidate_id, namespaces in expected_citation_refs.items():
        claim_complete = True
        item = by_candidate.get(str(candidate_id))
        refs = item.get("evidence_refs") if isinstance(item, Mapping) and isinstance(item.get("evidence_refs"), Mapping) else {}
        for namespace in ("learning_event_ids", "knowledge_source_ids"):
            expected = [str(value) for value in namespaces.get(namespace, ())]
            actual = {str(value) for value in refs.get(namespace, [])} if isinstance(refs.get(namespace), list) else set()
            expected_ref_count += len(expected)
            for ref in expected:
                if ref in actual:
                    present_ref_count += 1
                else:
                    missing_refs.append(f"{candidate_id}:{namespace}:{ref}")
                    claim_complete = False
        if claim_complete and item is not None:
            cited_claims += 1

    conflict_keys = {str(value) for value in expected_conflict_fact_keys}
    conflict_items = {
        str(item.get("fact_key"))
        for item in items
        if isinstance(item, Mapping) and item.get("status") == "conflict_pending_review" and item.get("fact_key")
    }
    correction_targets = {str(key): str(value) for key, value in (expected_corrections or {}).items()}
    retained_corrections = [
        candidate_id
        for candidate_id, old_item_id in correction_targets.items()
        if isinstance(by_candidate.get(candidate_id), Mapping)
        and by_candidate[candidate_id].get("claim_type") == "correction"
        and by_candidate[candidate_id].get("status") == "proposed_correction"
        and str(by_candidate[candidate_id].get("supersedes_item_id")) == old_item_id
    ]
    rejected_items = [item for item in rejected if isinstance(item, Mapping)]
    rejected_by_id = {str(item.get("candidate_id")): item for item in rejected_items if item.get("candidate_id")}
    expected_missing_ids = [str(value) for value in expected_missing_source_candidate_ids]
    missing_source_rejections = [
        candidate_id
        for candidate_id in expected_missing_ids
        if "missing_or_conflicted_knowledge_source_reference" in rejected_by_id.get(candidate_id, {}).get("reason_codes", [])
    ]
    owner_failures: list[str] = []
    authorized_events = {str(value) for value in authorized_event_ids}
    for item in items:
        if not isinstance(item, Mapping):
            continue
        candidate_id = str(item.get("candidate_id", "unknown"))
        visibility = item.get("visibility")
        if visibility == "private":
            if expected_private_owner_id is not None and item.get("owner_id") != expected_private_owner_id:
                owner_failures.append(candidate_id)
            refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), Mapping) else {}
            event_refs = refs.get("learning_event_ids", [])
            if isinstance(event_refs, list) and any(str(ref) not in authorized_events for ref in event_refs):
                owner_failures.append(candidate_id)
        elif visibility == "domain":
            refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), Mapping) else {}
            event_refs = refs.get("learning_event_ids", [])
            if isinstance(event_refs, list) and event_refs:
                owner_failures.append(candidate_id)
    leaked_markers = [marker for marker in unauthorized_private_markers if marker and marker in rendered_text]
    return {
        "expected_claim_citation_completeness": safe_rate(present_ref_count, expected_ref_count, "no expected claim-level citations"),
        "fully_cited_expected_claims": safe_rate(cited_claims, len(expected_citation_refs), "no expected citation-bearing claims"),
        "missing_expected_citation_refs": missing_refs,
        "expected_conflict_review_coverage": safe_rate(len(conflict_keys & conflict_items), len(conflict_keys), "no expected conflicting fact keys"),
        "missing_conflict_fact_keys": sorted(conflict_keys - conflict_items),
        "expected_correction_retention": safe_rate(len(retained_corrections), len(correction_targets), "no expected corrections"),
        "missing_or_invalid_source_rejection_rate": safe_rate(len(missing_source_rejections), len(expected_missing_ids), "no deliberately missing-source candidates"),
        "missing_source_candidate_ids_not_rejected": sorted(set(expected_missing_ids) - set(missing_source_rejections)),
        "private_owner_or_event_isolation_failure_ids": sorted(set(owner_failures)),
        "unauthorized_private_marker_leaks": leaked_markers,
        "write_count": 0,
    }
