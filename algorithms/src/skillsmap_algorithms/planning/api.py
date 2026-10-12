"""Constraint-first, explainable one-step planning baseline.

This module proposes actions only. It does not update a graph, learner state, or database.
Scores are ranking proxies, not information gain or learning-effect estimates.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from math import isfinite
from typing import Any, Iterable, Mapping

from skillsmap_algorithms.learner_modeling.personalization import build_personalization_state


METHOD_VERSION = "planning-transparent-one-step-0.3.1"
DEFAULT_WEIGHTS = {
    "goal_relevance": 0.30,
    "evidence_gap": 0.25,
    "checkability": 0.15,
    "preference_fit": 0.10,
    "normalized_cost_penalty": 0.10,
    "scope_overshoot_penalty": 0.10,
}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value: Any, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def _bounded(value: Any, default: float = 0.0) -> float:
    return max(0.0, min(1.0, _number(value, default)))


def _goal_spec(context: Mapping[str, Any]) -> Mapping[str, Any]:
    goal = context.get("goal")
    if not isinstance(goal, Mapping):
        return {}
    spec = goal.get("spec")
    return spec if isinstance(spec, Mapping) else goal


def _excluded_terms(context: Mapping[str, Any]) -> list[str]:
    spec = _goal_spec(context)
    boundary = spec.get("boundary")
    if not isinstance(boundary, Mapping):
        boundary = context.get("goal_boundary", {})
    if not isinstance(boundary, Mapping):
        return []
    return [s.casefold() for s in _as_list(boundary.get("excluded_topics")) if _text(s)]


def _node_text(node: Mapping[str, Any]) -> str:
    scope = node.get("scope") if isinstance(node.get("scope"), Mapping) else {}
    parts = [node.get("node_id"), node.get("title"), node.get("description"), scope.get("context")]
    parts.extend(_as_list(scope.get("coverage")))
    return " ".join(_text(part) for part in parts if _text(part)).casefold()


def _is_excluded(node: Mapping[str, Any], excluded: Iterable[str]) -> str | None:
    haystack = _node_text(node)
    for term in excluded:
        if term in haystack:
            return term
    return None


def _node_index(graph: Mapping[str, Any]) -> tuple[dict[str, Mapping[str, Any]], list[str]]:
    index: dict[str, Mapping[str, Any]] = {}
    issues: list[str] = []
    for node in _as_list(graph.get("nodes")):
        if not isinstance(node, Mapping):
            issues.append("graph_contains_non_object_node")
            continue
        node_id = _text(node.get("node_id"))
        if not node_id:
            issues.append("graph_node_missing_node_id")
        elif node_id in index:
            issues.append(f"duplicate_node_id:{node_id}")
        else:
            index[node_id] = node
    return index, issues


def _target_ids(context: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    explicit = [str(node_id) for node_id in _as_list(context.get("target_node_ids")) if _text(node_id)]
    if explicit:
        return list(dict.fromkeys(explicit))
    goal = context.get("goal")
    if isinstance(goal, Mapping):
        explicit = [str(node_id) for node_id in _as_list(goal.get("target_node_ids")) if _text(node_id)]
        if explicit:
            return list(dict.fromkeys(explicit))
    return [node_id for node_id, node in nodes.items() if node.get("kind") == "goal"]


def _verified_node_ids(capability_state: Any) -> set[str]:
    """Consume the other module's verified state; never infer mastery from events here."""
    if not isinstance(capability_state, Mapping):
        return set()
    result = {str(item) for item in _as_list(capability_state.get("verified_node_ids")) if _text(item)}
    states = capability_state.get("states", capability_state.get("by_node", {}))

    def is_verified(state: Any) -> bool:
        return isinstance(state, Mapping) and (
            state.get("status") == "verified" or state.get("evidence_status") == "verified_independent"
        )

    if isinstance(states, Mapping):
        for node_id, state in states.items():
            if is_verified(state):
                result.add(str(node_id))
    elif isinstance(states, list):
        for state in states:
            if is_verified(state) and _text(state.get("node_id")):
                result.add(str(state["node_id"]))
    # Adapter for learner_modeling.build_learner_state's node-scoped response.
    current_targets = capability_state.get("current_graph_targets")
    if isinstance(current_targets, list):
        for state in current_targets:
            if isinstance(state, Mapping) and state.get("evidence_status") == "verified_independent" and _text(state.get("node_id")):
                result.add(str(state["node_id"]))
    return result


def _ledger_graph_version_matches(capability_state: Any, graph: Mapping[str, Any]) -> bool:
    """Fail closed when a versioned learner ledger is paired with another graph.

    Legacy caller-provided state without an explicit graph version remains
    supported. The evidence-ledger output always carries ``graph_version``;
    its node IDs alone are not enough to transfer verification to changed
    scope content.
    """
    if not isinstance(capability_state, Mapping):
        return True
    ledger_version = capability_state.get("graph_version")
    graph_version = graph.get("graph_version", graph.get("version"))
    is_ledger = capability_state.get("state_version") == "evidence-ledger-rules-v1"
    if not is_ledger or ledger_version is None or graph_version is None:
        return True
    return ledger_version == graph_version


def _diagnostic_node_id(candidate: Mapping[str, Any], context: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]]) -> tuple[str | None, bool]:
    direct = _text(candidate.get("node_id"))
    if direct:
        return direct, False
    explicit_map = context.get("diagnostic_node_mapping")
    if isinstance(explicit_map, Mapping):
        mapped = _text(explicit_map.get(_text(candidate.get("candidate_id"))))
        if mapped:
            return mapped, False
    coverage = {str(item).casefold() for item in _as_list(candidate.get("coverage")) if _text(item)}
    if not coverage:
        return None, True
    matches = []
    for node_id, node in nodes.items():
        scope = node.get("scope") if isinstance(node.get("scope"), Mapping) else {}
        node_coverage = {str(item).casefold() for item in _as_list(scope.get("coverage")) if _text(item)}
        if coverage == node_coverage:
            matches.append(node_id)
    return (matches[0], False) if len(matches) == 1 else (None, True)


def _resource_ids_for_node(context: Mapping[str, Any], node_id: str) -> list[str]:
    resources = _as_list(context.get("available_resources", context.get("resource_candidates")))
    found: list[str] = []
    top_target = _text(context.get("resource_rank_target_node_id"))
    for item in resources:
        if not isinstance(item, Mapping):
            continue
        resource = item.get("resource") if isinstance(item.get("resource"), Mapping) else item
        resource_id = _text(resource.get("resource_id"))
        match_context = item.get("match_context") if isinstance(item.get("match_context"), Mapping) else {}
        ranking = item.get("ranking") if isinstance(item.get("ranking"), Mapping) else {}
        signals = ranking.get("signals") if isinstance(ranking.get("signals"), Mapping) else {}
        matched = node_id in {str(value) for value in _as_list(match_context.get("node_ids"))}
        matched = matched or (top_target == node_id and signals.get("explicit_node_match") is True)
        if resource_id and matched:
            found.append(resource_id)
    return list(dict.fromkeys(found))


def _prerequisite_gaps(
    targets: list[str],
    graph: Mapping[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    verified: set[str],
    excluded: Iterable[str] = (),
    action_catalog: Mapping[str, Any] | None = None,
    budgets: Mapping[str, Any] | None = None,
    preferences: Mapping[str, Any] | None = None,
) -> tuple[set[str], list[dict[str, Any]], list[str]]:
    """Resolve required prerequisite routes recursively to their executable frontier.

    ``all`` edges contribute every child; ``any`` groups select one feasible
    route; optional edges and non-prerequisite relations do not constrain a
    route. A frontier node is emitted only after its own required prerequisites
    are satisfied. Invalid paths fail closed with a reason on the blocked target.
    """
    incoming: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    warnings: list[str] = []
    for edge in _as_list(graph.get("edges")):
        if not isinstance(edge, Mapping):
            continue
        if edge.get("relation") != "prerequisite":
            continue
        target_id = _text(edge.get("target_id"))
        if not target_id:
            warnings.append("prerequisite_target_missing")
            continue
        incoming[target_id].append(edge)

    missing: set[str] = set()
    blocked: list[dict[str, Any]] = []
    action_catalog = action_catalog if isinstance(action_catalog, Mapping) else {}
    budgets = budgets if isinstance(budgets, Mapping) else {}
    preferences = preferences if isinstance(preferences, Mapping) else {}
    excluded_terms = tuple(excluded)
    group_rules: dict[str, str] = {}

    def combine(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
        frontier = {key: set(value) for key, value in left["frontier"].items()}
        for node_id, group_ids in right["frontier"].items():
            frontier.setdefault(node_id, set()).update(group_ids)
        return {"frontier": frontier, "failures": [*left["failures"], *right["failures"]]}

    def empty_result() -> dict[str, Any]:
        return {"frontier": {}, "failures": []}

    def failure(code: str, node_id: str | None = None, **details: Any) -> dict[str, Any]:
        item: dict[str, Any] = {"reason_code": code}
        if node_id:
            item["node_id"] = node_id
        item.update(details)
        return {"frontier": {}, "failures": [item]}

    def route_budget(frontier: Mapping[str, set[str]]) -> tuple[list[dict[str, Any]], float, dict[str, float | None]]:
        """Check a complete alternative route against cumulative budgets.

        Each frontier node can fit by itself while the combined route exceeds
        the remaining system-call or generated-node budget. Count shared
        frontier nodes once, then compare the aggregate route cost.
        """
        failures: list[dict[str, Any]] = []
        totals: dict[str, float | None] = {
            "learning_minutes_remaining": 0.0,
            "system_call_budget_remaining": 0.0,
            "generated_node_budget_remaining": 0.0,
        }
        finite_limits = {
            "learning_minutes_remaining": budgets.get("learning_minutes_remaining", preferences.get("max_minutes")),
            "system_call_budget_remaining": budgets.get("system_call_budget_remaining"),
            "generated_node_budget_remaining": budgets.get("generated_node_budget_remaining"),
        }
        contributing_nodes: dict[str, list[str]] = {key: [] for key in totals}
        for node_id in sorted(frontier):
            details = action_catalog.get(node_id, {})
            details = details if isinstance(details, Mapping) else {}
            values = {
                "learning_minutes_remaining": details.get("estimated_minutes"),
                "system_call_budget_remaining": details.get("system_calls", 0),
                "generated_node_budget_remaining": details.get("estimated_new_nodes", 0),
            }
            for budget_key, value in values.items():
                if (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not isfinite(float(value))
                    or value < 0
                ):
                    if isinstance(finite_limits[budget_key], (int, float)):
                        reason = "learning_cost_unknown_under_finite_budget" if budget_key == "learning_minutes_remaining" else "candidate_cost_missing_or_invalid"
                        failures.append({"reason_code": reason, "node_id": node_id, "budget_fields": [budget_key]})
                    if budget_key == "learning_minutes_remaining":
                        totals[budget_key] = None
                    continue
                if totals[budget_key] is not None:
                    totals[budget_key] = float(totals[budget_key]) + float(value)
                contributing_nodes[budget_key].append(node_id)

        reason_by_budget = {
            "learning_minutes_remaining": "exceeds_user_learning_budget",
            "system_call_budget_remaining": "exceeds_system_call_budget",
            "generated_node_budget_remaining": "exceeds_system_node_budget",
        }
        for budget_key, limit in finite_limits.items():
            total = totals[budget_key]
            if (
                isinstance(limit, (int, float))
                and not isinstance(limit, bool)
                and isfinite(float(limit))
                and total is not None
                and total > limit
            ):
                failures.append({
                    "reason_code": reason_by_budget[budget_key],
                    "budget_fields": [budget_key],
                    "required": total,
                    "available": float(limit),
                    "node_ids": contributing_nodes[budget_key],
                })
        minutes = totals["learning_minutes_remaining"]
        route_minutes = float(minutes) if minutes is not None else float("inf")
        return failures, route_minutes, totals

    def edge_clauses(node_id: str) -> tuple[list[Mapping[str, Any]], dict[str, tuple[str, list[Mapping[str, Any]]]], list[dict[str, Any]]]:
        ungrouped: list[Mapping[str, Any]] = []
        grouped: dict[str, tuple[str, list[Mapping[str, Any]]]] = {}
        errors: list[dict[str, Any]] = []
        for edge in incoming.get(node_id, []):
            requirement = edge.get("requirement", "required")
            if requirement == "optional":
                continue
            if requirement != "required":
                errors.append({"reason_code": "invalid_prerequisite_requirement", "node_id": node_id})
                continue
            group = edge.get("prerequisite_group")
            if group is None:
                ungrouped.append(edge)
                continue
            if not isinstance(group, Mapping) or not _text(group.get("group_id")) or group.get("rule") not in {"all", "any"}:
                errors.append({"reason_code": "invalid_prerequisite_group", "node_id": node_id})
                continue
            group_id = _text(group.get("group_id"))
            rule = str(group.get("rule"))
            group_rules[group_id] = rule
            previous = grouped.get(group_id)
            if previous is not None and previous[0] != rule:
                errors.append({"reason_code": "invalid_prerequisite_group", "node_id": node_id, "group_id": group_id})
                continue
            grouped.setdefault(group_id, (rule, []))[1].append(edge)
        return ungrouped, grouped, errors

    def resolve_need(node_id: str, stack: tuple[str, ...], group_id: str | None = None) -> dict[str, Any]:
        if node_id not in nodes:
            return failure("prerequisite_source_missing", node_id, group_id=group_id)
        if node_id in verified:
            return empty_result()
        if node_id in stack:
            return failure("prerequisite_cycle", node_id, cycle=list(stack) + [node_id])
        excluded_term = _is_excluded(nodes[node_id], excluded_terms)
        if excluded_term:
            return failure("goal_boundary_conflict", node_id, group_id=group_id, excluded_topic=excluded_term)

        result = resolve_requirements(node_id, (*stack, node_id))
        if result["failures"] or result["frontier"]:
            for group_ids in result["frontier"].values():
                if group_id:
                    group_ids.add(group_id)
            return result
        return {"frontier": {node_id: {group_id} if group_id else set()}, "failures": []}

    def resolve_requirements(node_id: str, stack: tuple[str, ...]) -> dict[str, Any]:
        ungrouped, grouped, errors = edge_clauses(node_id)
        result = {"frontier": {}, "failures": list(errors)}
        for edge in ungrouped:
            source_id = _text(edge.get("source_id"))
            if not source_id:
                result["failures"].append({"reason_code": "prerequisite_source_missing", "node_id": node_id})
                continue
            result = combine(result, resolve_need(source_id, stack))

        for group_id in sorted(grouped):
            rule, edges = grouped[group_id]
            source_ids = list(dict.fromkeys(_text(edge.get("source_id")) for edge in edges if _text(edge.get("source_id"))))
            empty_sources = [edge for edge in edges if not _text(edge.get("source_id"))]
            if empty_sources:
                result["failures"].append({"reason_code": "prerequisite_source_missing", "node_id": node_id, "group_id": group_id})
            if rule == "all":
                for source_id in source_ids:
                    result = combine(result, resolve_need(source_id, stack, group_id))
                continue

            # A required any-group is satisfied by one verified member or by
            # one recursively feasible alternative. Never turn all OR choices
            # into simultaneous required learning actions.
            if any(source_id in nodes and source_id in verified for source_id in source_ids):
                continue
            options = [(source_id, resolve_need(source_id, stack, group_id)) for source_id in source_ids]
            feasible: list[tuple[tuple[float, float, float, int, str], dict[str, Any]]] = []
            logical: list[tuple[tuple[int, int, float, str], dict[str, Any], list[dict[str, Any]]]] = []
            for source_id, option in options:
                budget_failures, route_minutes, route_costs = route_budget(option["frontier"])
                logical_key = (len(option["failures"]), len(budget_failures), route_minutes, source_id)
                logical.append((logical_key, option, budget_failures))
                if not option["failures"] and not budget_failures:
                    feasible.append(((
                        route_minutes,
                        float(route_costs["system_call_budget_remaining"] or 0.0),
                        float(route_costs["generated_node_budget_remaining"] or 0.0),
                        len(option["frontier"]),
                        source_id,
                    ), option))
            if feasible:
                feasible.sort(key=lambda item: item[0])
                result = combine(result, feasible[0][1])
            elif logical:
                logical.sort(key=lambda item: item[0])
                _, chosen, budget_failures = logical[0]
                if budget_failures and not chosen["failures"]:
                    # No complete alternative fits the current budget. Keep
                    # the route failure explicit and do not expose a partial
                    # OR branch as if it satisfied the prerequisite group.
                    chosen = {"frontier": {}, "failures": budget_failures}
                result = combine(result, chosen)
            else:
                result["failures"].append({"reason_code": "prerequisite_alternative_missing", "node_id": node_id, "group_id": group_id})
        return result

    for target_id in targets:
        if target_id in verified:
            continue
        if target_id not in nodes:
            blocked.append({"target_node_id": target_id, "reason_codes": ["target_node_missing"], "missing_prerequisites": []})
            continue
        excluded_term = _is_excluded(nodes[target_id], excluded_terms)
        if excluded_term:
            blocked.append({"target_node_id": target_id, "reason_codes": ["goal_boundary_conflict"], "missing_prerequisites": [], "excluded_topic": excluded_term})
            continue

        result = resolve_requirements(target_id, (target_id,))
        for node_id, group_ids in result["frontier"].items():
            missing.add(node_id)
        missing_details = [
            {"node_id": node_id, "group_rule": group_rules.get(group_id, "all"), "group_id": group_id}
            for node_id in sorted(result["frontier"])
            for group_id in (sorted(result["frontier"][node_id]) or [None])
        ]
        # Keep blocked required nodes visible as unsatisfied prerequisites,
        # while leaving them out of the executable frontier below.
        missing_details.extend(
            {
                "node_id": failure_item["node_id"],
                "group_rule": group_rules.get(failure_item.get("group_id"), "all"),
                "group_id": failure_item.get("group_id"),
            }
            for failure_item in result["failures"]
            if failure_item.get("reason_code") in {"goal_boundary_conflict", "prerequisite_source_missing"}
            and _text(failure_item.get("node_id"))
        )
        missing_details = list({(item["node_id"], item["group_id"]): item for item in missing_details}.values())
        missing_details.sort(key=lambda item: (item["node_id"], _text(item.get("group_id"))))
        if result["failures"] or missing_details:
            reasons = sorted({failure["reason_code"] for failure in result["failures"]})
            if missing_details:
                reasons.append("unsatisfied_prerequisite")
            if not reasons:
                reasons = ["unsatisfied_prerequisite"]
            blocked.append({
                "target_node_id": target_id,
                "reason_codes": list(dict.fromkeys(reasons)),
                "missing_prerequisites": missing_details,
                "prerequisite_failures": result["failures"],
            })
            warnings.extend(
                f"{item['reason_code']}:{item.get('node_id', target_id)}"
                for item in result["failures"]
            )
            warnings.extend(
                f"required_prerequisite_conflicts_with_excluded_scope:{item['node_id']}"
                for item in result["failures"]
                if item.get("reason_code") == "goal_boundary_conflict" and _text(item.get("node_id"))
            )
    return missing, blocked, warnings


def _candidate_id(action: Mapping[str, Any], fallback: str) -> str:
    return _text(action.get("action_id")) or _text(action.get("candidate_id")) or fallback


def _budget_fit(action: Mapping[str, Any], budgets: Mapping[str, Any], preferences: Mapping[str, Any]) -> tuple[bool, str, float | None]:
    minutes = action.get("estimated_minutes")
    cost_unknown = not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes < 0
    if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes < 0:
        limit = budgets.get("learning_minutes_remaining", preferences.get("max_minutes"))
        if isinstance(limit, (int, float)):
            return False, "learning_cost_unknown_under_finite_budget", None
    else:
        limit = budgets.get("learning_minutes_remaining", preferences.get("max_minutes"))
        if isinstance(limit, (int, float)) and minutes > limit:
            return False, "exceeds_user_learning_budget", float(minutes)
    system_calls = action.get("system_calls", 0)
    call_budget = budgets.get("system_call_budget_remaining")
    if isinstance(call_budget, (int, float)) and (not isinstance(system_calls, (int, float)) or system_calls > call_budget):
        return False, "exceeds_system_call_budget", float(minutes) if not cost_unknown else None
    generated_nodes = action.get("estimated_new_nodes", 0)
    node_budget = budgets.get("generated_node_budget_remaining")
    if isinstance(node_budget, (int, float)) and (not isinstance(generated_nodes, (int, float)) or generated_nodes > node_budget):
        return False, "exceeds_system_node_budget", float(minutes) if not cost_unknown else None
    if cost_unknown:
        return True, "learning_cost_unknown", None
    return True, "within_available_budgets", float(minutes)


def _score_action(
    action: Mapping[str, Any],
    budgets: Mapping[str, Any],
    preferences: Mapping[str, Any],
    weights: Mapping[str, Any],
    node_states: Mapping[str, Any],
    personalization_by_node: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    minutes = action.get("estimated_minutes")
    available_minutes = budgets.get("learning_minutes_remaining", preferences.get("max_minutes"))
    cost = 0.0
    if isinstance(minutes, (int, float)) and isinstance(available_minutes, (int, float)) and available_minutes > 0:
        cost = min(1.0, float(minutes) / float(available_minutes))
    elif isinstance(minutes, (int, float)):
        cost = min(1.0, float(minutes) / max(float(minutes), 120.0))

    node_id = _text(action.get("target_node_id"))
    status = node_states.get(node_id)
    gap = 0.0 if status == "verified" else _bounded(action.get("evidence_gap"), 1.0 if node_id else 0.0)
    kind = _text(action.get("kind"))
    preferred = set(str(item) for item in _as_list(preferences.get("preferred_action_kinds")))
    preference_fit = 1.0 if not preferred or kind in preferred else 0.0
    relevance = _bounded(action.get("goal_relevance"), 1.0 if action.get("required_for_target") else 0.5)
    checkability = _bounded(action.get("checkability"), 1.0 if kind == "check" else 0.0)
    overshoot = _bounded(action.get("scope_overshoot"), 0.0)
    evidence = personalization_by_node.get(node_id, {}) if isinstance(personalization_by_node, Mapping) else {}
    status = evidence.get("evidence_status") if isinstance(evidence, Mapping) else None
    personalization_adjustment = 0.0
    if status == "self_reported" and kind in {"check", "learn", "practice"}:
        personalization_adjustment = 0.12 if kind == "check" else 0.04
    elif status in {"assisted_performance", "assisted_performance_with_difficulty", "assessment_unknown_independence"} and kind in {"check", "learn", "practice"}:
        personalization_adjustment = 0.12 if kind == "check" else 0.03
    elif status == "observed_difficulty":
        personalization_adjustment = 0.16 if kind == "learn" else (-0.08 if kind == "practice" else 0.0)
    elif status in {"feedback_only", "learning_activity_only", "mock_only", "inconclusive"} and kind in {"check", "learn", "practice"}:
        personalization_adjustment = 0.08 if kind == "check" else 0.02
    features = {
        "goal_relevance": relevance,
        "evidence_gap": gap,
        "checkability": checkability,
        "preference_fit": preference_fit,
        "normalized_cost_penalty": cost,
        "scope_overshoot_penalty": overshoot,
        "personalization_adjustment": personalization_adjustment,
    }
    score = (
        _number(weights.get("goal_relevance"), DEFAULT_WEIGHTS["goal_relevance"]) * relevance
        + _number(weights.get("evidence_gap"), DEFAULT_WEIGHTS["evidence_gap"]) * gap
        + _number(weights.get("checkability"), DEFAULT_WEIGHTS["checkability"]) * checkability
        + _number(weights.get("preference_fit"), DEFAULT_WEIGHTS["preference_fit"]) * preference_fit
        - _number(weights.get("normalized_cost_penalty"), DEFAULT_WEIGHTS["normalized_cost_penalty"]) * cost
        - _number(weights.get("scope_overshoot_penalty"), DEFAULT_WEIGHTS["scope_overshoot_penalty"]) * overshoot
        + personalization_adjustment
    )
    result = dict(action)
    result["proxy_score"] = round(score, 6)
    result["proxy_components"] = features
    return result


def _evidence_metadata(personalization_by_node: Mapping[str, Any], node_id: str) -> dict[str, Any]:
    state = personalization_by_node.get(node_id)
    if not isinstance(state, Mapping):
        return {}
    status = state.get("evidence_status")
    reason_by_status = {
        "observed_difficulty": ("independent_check_found_difficulty", "review_this_scope_before_advancing"),
        "self_reported": ("self_report_not_verified", "follow_up_with_check_or_review"),
        "assisted_performance": ("assisted_result_not_independent", "follow_up_with_independent_check_or_review"),
        "assisted_performance_with_difficulty": ("assisted_result_not_independent", "review_reported_difficulty"),
        "assessment_unknown_independence": ("assessment_independence_unknown", "keep_scope_unverified"),
        "observed_failure_unknown_independence": ("assessment_independence_unknown", "review_before_retry"),
        "feedback_only": ("practice_feedback_not_assessment", "keep_scope_unverified"),
        "learning_activity_only": ("learning_activity_not_assessment", "keep_scope_unverified"),
        "mock_only": ("mock_result_not_verified", "keep_scope_unverified"),
        "inconclusive": ("assessment_inconclusive", "keep_scope_unverified"),
        "conflicted": ("evidence_conflicted", "review_conflicting_events"),
    }
    reasons = list(reason_by_status.get(status, ()))
    return {
        "evidence_status": status,
        "evidence_refs": list(state.get("event_refs", [])),
        "feedback_refs": list(state.get("feedback_refs", [])),
        "evidence_node_id": node_id,
        "personalization_reason_codes": reasons,
    }


def _verified_prerequisite_evidence(
    target_id: str,
    graph: Mapping[str, Any],
    verified: set[str],
    personalization_by_node: Mapping[str, Any],
) -> dict[str, list[str]]:
    """Return event IDs for verified prerequisite ancestors used by this target."""
    incoming: dict[str, list[str]] = defaultdict(list)
    for edge in _as_list(graph.get("edges")):
        if not isinstance(edge, Mapping) or edge.get("relation") != "prerequisite":
            continue
        if edge.get("requirement", "required") == "optional":
            continue
        source_id = _text(edge.get("source_id"))
        target_node_id = _text(edge.get("target_id"))
        if source_id and target_node_id:
            incoming[target_node_id].append(source_id)

    found: dict[str, list[str]] = {}
    visited: set[str] = set()

    def walk(node_id: str) -> None:
        if node_id in visited:
            return
        visited.add(node_id)
        for prerequisite_id in incoming.get(node_id, []):
            if prerequisite_id in verified:
                state = personalization_by_node.get(prerequisite_id, {})
                refs = state.get("event_refs", []) if isinstance(state, Mapping) else []
                found[prerequisite_id] = list(dict.fromkeys(
                    value for value in refs if isinstance(value, str) and value.strip()
                ))
            else:
                walk(prerequisite_id)

    walk(target_id)
    return {node_id: found[node_id] for node_id in sorted(found)}


def plan_next_actions(context: Mapping[str, Any]) -> dict[str, Any]:
    """Return ranked, one-step actions after hard constraints and budget checks.

    Internal context keys: ``goal`` (GoalSpec or compatible object), ``graph`` (SkillGraph),
    ``capability_state`` from the learner-model adapter, ``resource_candidates``,
    ``diagnostic_candidates`` from assessment, ``user_preferences``, ``history_cursor``,
    ``budgets``, ``target_node_ids`` and optional ``study_actions``/``practice_actions``.
    """
    if not isinstance(context, Mapping):
        return {"status": "needs_input", "actions": [], "selected_action": None, "warnings": ["context_must_be_object"], "method_version": METHOD_VERSION}

    graph = context.get("graph") if isinstance(context.get("graph"), Mapping) else {}
    nodes, graph_issues = _node_index(graph)
    targets = _target_ids(context, nodes)
    budgets = context.get("budgets") if isinstance(context.get("budgets"), Mapping) else {}
    preferences = context.get("user_preferences") if isinstance(context.get("user_preferences"), Mapping) else {}
    weights = context.get("ranking_config") if isinstance(context.get("ranking_config"), Mapping) else DEFAULT_WEIGHTS
    if isinstance(weights.get("proxy_weights"), Mapping):
        weights = weights["proxy_weights"]
    excluded = _excluded_terms(context)
    supplied_capability_state = context.get("capability_state")
    version_matches = _ledger_graph_version_matches(supplied_capability_state, graph)
    capability_state = supplied_capability_state if version_matches else {}
    node_states: dict[str, Any] = {}
    personalization_by_node: dict[str, Any] = {}
    is_evidence_ledger = isinstance(capability_state, Mapping) and capability_state.get("state_version") == "evidence-ledger-rules-v1"
    if is_evidence_ledger:
        current_goal = context.get("goal") if isinstance(context.get("goal"), Mapping) else {}
        personalized = build_personalization_state(
            capability_state,
            graph,
            goal_id=_text(current_goal.get("goal_id")) or None,
            history_cursor=context.get("history_cursor"),
            practice_feedback=context.get("practice_feedback"),
        )
        personalization_by_node = personalized.get("by_node", {}) if isinstance(personalized.get("by_node"), Mapping) else {}
        warnings = list(dict.fromkeys([*graph_issues, *personalized.get("warnings", [])]))
        if personalized.get("status") != "ok":
            capability_state = {}
            personalization_by_node = {}
            verified = set()
        else:
            verified = {
                node_id for node_id, row in personalization_by_node.items()
                if isinstance(row, Mapping) and row.get("evidence_status") == "verified_independent"
            }
            node_states = {
                node_id: row.get("evidence_status")
                for node_id, row in personalization_by_node.items()
                if isinstance(row, Mapping)
            }
    else:
        verified = _verified_node_ids(capability_state)
        if isinstance(capability_state, Mapping):
            states = capability_state.get("states", capability_state.get("by_node", {}))
            if isinstance(states, Mapping):
                node_states = {str(k): (v.get("status") if isinstance(v, Mapping) else None) for k, v in states.items()}
            elif isinstance(states, list):
                node_states = {_text(item.get("node_id")): item.get("status") for item in states if isinstance(item, Mapping) and _text(item.get("node_id"))}
        for node_id in verified:
            node_states[node_id] = "verified"

    if not is_evidence_ledger and isinstance(capability_state, Mapping):
        states = capability_state.get("states", capability_state.get("by_node", {}))
        if isinstance(states, Mapping):
            node_states = {str(k): (v.get("status") if isinstance(v, Mapping) else None) for k, v in states.items()}
        elif isinstance(states, list):
            node_states = {_text(item.get("node_id")): item.get("status") for item in states if isinstance(item, Mapping) and _text(item.get("node_id"))}
        for node_id in verified:
            node_states[node_id] = "verified"

    catalog = context.get("action_catalog") if isinstance(context.get("action_catalog"), Mapping) else {}
    catalog = dict(catalog)
    for study in _as_list(context.get("study_actions")):
        if isinstance(study, Mapping):
            study_node_id = _text(study.get("node_id", study.get("target_node_id")))
            if study_node_id and study_node_id not in catalog:
                catalog[study_node_id] = study

    if not is_evidence_ledger:
        warnings = list(graph_issues)
    if not version_matches:
        warnings.append("learner_state_graph_version_mismatch")
    unmet, blocked, prereq_warnings = _prerequisite_gaps(
        targets, graph, nodes, verified, excluded, catalog, budgets, preferences
    )
    warnings.extend(prereq_warnings)

    if not targets:
        warnings.append("goal_target_node_not_available")
        clarification = _as_list(context.get("clarification_candidates"))
        if clarification:
            item = deepcopy(clarification[0])
            actions = [{"action_id": _candidate_id(item, "clarify-goal"), "kind": "clarify", "target_node_id": None, "reason_codes": ["goal_target_missing"], "reason": "Clarify the target node or boundary before proposing a route.", "estimated_minutes": item.get("estimated_minutes"), "candidate_ref": item}]
            return {"status": "needs_input", "actions": actions, "selected_action": actions[0], "blocked_candidates": [], "expansion_suggestions": [], "warnings": warnings, "history_cursor": context.get("history_cursor"), "budget_status": dict(budgets), "method_version": METHOD_VERSION}
        return {"status": "needs_input", "actions": [], "selected_action": None, "blocked_candidates": [], "expansion_suggestions": [], "warnings": warnings, "history_cursor": context.get("history_cursor"), "budget_status": dict(budgets), "method_version": METHOD_VERSION}

    for target_id in targets:
        if target_id not in nodes:
            blocked.append({"target_node_id": target_id, "reason_codes": ["target_node_missing"], "missing_prerequisites": []})

    raw_actions: list[dict[str, Any]] = []
    diagnostic_rejections: list[dict[str, Any]] = []
    for node_id in sorted(unmet):
        node = nodes.get(node_id)
        if node is None:
            continue
        excluded_term = _is_excluded(node, excluded)
        if excluded_term:
            warnings.append(f"required_prerequisite_conflicts_with_excluded_scope:{node_id}:{excluded_term}")
            blocked.append({"target_node_id": node_id, "reason_codes": ["goal_boundary_conflict"], "missing_prerequisites": []})
            continue
        if node_id in verified:
            continue
        details = catalog.get(node_id, {}) if isinstance(catalog.get(node_id), Mapping) else {}
        group_ids = sorted({item["group_id"] for block in blocked for item in block.get("missing_prerequisites", []) if item.get("node_id") == node_id and item.get("group_id")})
        resource_ids = _as_list(details.get("resource_ids")) or _resource_ids_for_node(context, node_id)
        evidence = _evidence_metadata(personalization_by_node, node_id)
        evidence_status = evidence.get("evidence_status")
        reason_codes = ["required_prerequisite_evidence_missing", *evidence.get("personalization_reason_codes", [])]
        if evidence_status == "observed_difficulty":
            title = f"Review {_text(node.get('title')) or node_id}"
            reason = "A current independent check found difficulty in this scope; review it before advancing."
        elif evidence_status == "self_reported":
            title = f"Verify {_text(node.get('title')) or node_id}"
            reason = "A self-report is a cue for a check or review, not verified mastery of this prerequisite."
        elif evidence_status in {"assisted_performance", "assisted_performance_with_difficulty", "assessment_unknown_independence"}:
            title = f"Review {_text(node.get('title')) or node_id}"
            reason = "The latest result does not establish independent mastery; review or use an independent check."
        elif evidence_status == "feedback_only":
            title = f"Review {_text(node.get('title')) or node_id}"
            reason = "Practice feedback is retained for this scope but is not an assessment result."
        elif evidence_status == "learning_activity_only":
            title = f"Review {_text(node.get('title')) or node_id}"
            reason = "A learning activity is recorded for this scope but does not verify the prerequisite."
        else:
            title = _text(node.get("title")) or node_id
            reason = "Build the required prerequisite or ask for a short check before advancing."
        action = {
            "action_id": f"learn:{node_id}",
            "kind": "learn",
            "target_node_id": node_id,
            "title": title,
            "reason_codes": reason_codes,
            "reason": reason,
            "required_for_target": True,
            "alternative_group_ids": group_ids,
            "estimated_minutes": details.get("estimated_minutes"),
            "system_calls": details.get("system_calls", 0),
            "estimated_new_nodes": details.get("estimated_new_nodes", 0),
            "resource_ids": resource_ids,
            "goal_relevance": details.get("goal_relevance", 1.0),
            "evidence_gap": details.get("evidence_gap", 1.0),
            "scope_overshoot": details.get("scope_overshoot", 0.0),
            "checkability": details.get("checkability", 0.0),
            **evidence,
        }
        raw_actions.append(action)

    generated_action_ids = {action.get("action_id") for action in raw_actions}
    for study in _as_list(context.get("study_actions")):
        if not isinstance(study, Mapping):
            continue
        node_id = _text(study.get("node_id", study.get("target_node_id")))
        action_id = _candidate_id(study, f"learn:{node_id}")
        if not node_id or node_id not in nodes or node_id not in unmet or action_id in generated_action_ids:
            continue
        if _is_excluded(nodes[node_id], excluded):
            continue
        evidence = _evidence_metadata(personalization_by_node, node_id)
        raw_actions.append({
            "action_id": action_id,
            "kind": "learn",
            "target_node_id": node_id,
            "title": _text(study.get("title")) or f"Study {nodes[node_id].get('title', node_id)}",
            "reason_codes": ["supplied_study_action_for_required_gap"],
            "reason": _text(study.get("reason")) or "Use the supplied learning action for an unsatisfied prerequisite.",
            "candidate_ref": deepcopy(study),
            "estimated_minutes": study.get("estimated_minutes"),
            "system_calls": study.get("system_calls", 0),
            "estimated_new_nodes": study.get("estimated_new_nodes", 0),
            "resource_ids": _as_list(study.get("resource_ids")) or _resource_ids_for_node(context, node_id),
            "required_for_target": True,
            "goal_relevance": study.get("goal_relevance", 1.0),
            "evidence_gap": study.get("evidence_gap", 1.0),
            "scope_overshoot": study.get("scope_overshoot", 0.0),
            "checkability": study.get("checkability", 0.0),
            **evidence,
        })
        generated_action_ids.add(action_id)

    declined = {str(item) for item in _as_list(preferences.get("declined_candidate_ids"))}
    goal = context.get("goal") if isinstance(context.get("goal"), Mapping) else {}
    active_goal_id = _text(goal.get("goal_id"))
    for candidate in _as_list(context.get("diagnostic_candidates")):
        if not isinstance(candidate, Mapping):
            warnings.append("diagnostic_candidate_not_object")
            continue
        candidate_id = _text(candidate.get("candidate_id"))
        node_id, ambiguous_mapping = _diagnostic_node_id(candidate, context, nodes)
        if not candidate_id:
            diagnostic_rejections.append({"candidate_id": None, "reason_code": "diagnostic_candidate_id_missing"})
            continue
        if candidate_id in declined:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "user_declined_diagnostic"})
            continue
        related_goals = [str(value) for value in _as_list(candidate.get("related_goal_ids"))]
        if related_goals and active_goal_id and active_goal_id not in related_goals:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "diagnostic_goal_mismatch"})
            continue
        if ambiguous_mapping or node_id is None:
            warnings.append(f"diagnostic_candidate_scope_needs_mapping:{candidate_id}")
            burden = candidate.get("expected_burden") if isinstance(candidate.get("expected_burden"), Mapping) else {}
            raw_actions.append({
                "action_id": f"clarify:{candidate_id}",
                "kind": "clarify",
                "target_node_id": None,
                "title": "Clarify which skill this check covers",
                "reason_codes": ["diagnostic_scope_mapping_ambiguous"],
                "reason": "The supplied diagnostic candidate is preserved, but its coverage does not identify one graph node.",
                "candidate_ref": deepcopy(candidate),
                "estimated_minutes": candidate.get("estimated_minutes", burden.get("minutes")),
            })
            continue
        if node_id not in nodes:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "diagnostic_node_missing", "node_id": node_id})
            continue
        if node_id in verified:
            evidence = _evidence_metadata(personalization_by_node, node_id)
            diagnostic_rejections.append({
                "action_id": f"check:{candidate_id}",
                "candidate_id": candidate_id,
                "node_id": node_id,
                "reason_code": "diagnostic_already_supported_by_current_independent_evidence",
                "evidence_refs": evidence.get("evidence_refs", []),
            })
            continue
        excluded_term = _is_excluded(nodes[node_id], excluded)
        if excluded_term:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "goal_boundary_conflict", "node_id": node_id, "excluded_topic": excluded_term})
            continue
        if node_id not in unmet and node_id not in targets:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "diagnostic_not_actionable_for_current_state", "node_id": node_id})
            continue
        burden = candidate.get("expected_burden") if isinstance(candidate.get("expected_burden"), Mapping) else {}
        evidence = _evidence_metadata(personalization_by_node, node_id)
        status = evidence.get("evidence_status")
        if status == "self_reported":
            reason_codes = ["diagnostic_candidate_from_assessment", "self_report_followup_check", "self_report_not_verified"]
            reason = "The learner reported this scope; use the supplied check to verify it without treating the report as mastery."
        elif status in {"assisted_performance", "assisted_performance_with_difficulty"}:
            reason_codes = ["diagnostic_candidate_from_assessment", "assisted_result_followup_check", "assisted_not_independent"]
            reason = "The supplied check can verify this scope independently; the assisted result does not satisfy the prerequisite."
        elif status in {"assessment_unknown_independence", "observed_failure_unknown_independence"}:
            reason_codes = ["diagnostic_candidate_from_assessment", "assessment_independence_unknown"]
            reason = "Use the supplied check to resolve the current evidence uncertainty."
        elif status == "observed_difficulty":
            reason_codes = ["diagnostic_candidate_from_assessment", "prior_independent_difficulty_review_first"]
            reason = "The current ledger records difficulty in this scope; review before using a new check."
        elif status == "feedback_only":
            reason_codes = ["diagnostic_candidate_from_assessment", "practice_feedback_followup_check"]
            reason = "Practice feedback is not an assessment; the supplied check can verify this scope."
        elif status == "learning_activity_only":
            reason_codes = ["diagnostic_candidate_from_assessment", "learning_activity_followup_check"]
            reason = "Recorded study activity does not verify this scope; the supplied check can do so."
        else:
            reason_codes = ["diagnostic_candidate_from_assessment"]
            reason = "Use the supplied diagnostic candidate to verify a prerequisite that can change the next step."
        action = {
            "action_id": f"check:{candidate_id}",
            "kind": "check",
            "target_node_id": node_id,
            "title": _text(candidate.get("title")) or f"Check {nodes[node_id].get('title', node_id)}",
            "reason_codes": reason_codes,
            "reason": reason,
            "candidate_ref": deepcopy(candidate),
            "estimated_minutes": candidate.get("estimated_minutes", burden.get("minutes")),
            "system_calls": candidate.get("system_calls", 0),
            "estimated_new_nodes": candidate.get("estimated_new_nodes", 0),
            "goal_relevance": candidate.get("goal_relevance", 1.0),
            "checkability": candidate.get("checkability", 1.0),
            "required_for_target": True,
            **evidence,
        }
        raw_actions.append(action)

    if not blocked:
        for target_id in targets:
            node = nodes.get(target_id)
            if node is None:
                continue
            excluded_term = _is_excluded(node, excluded)
            if excluded_term:
                blocked.append({"target_node_id": target_id, "reason_codes": ["goal_boundary_conflict"], "missing_prerequisites": []})
                continue
            if target_id in verified:
                continue
            practice_options = [p for p in _as_list(context.get("practice_actions")) if isinstance(p, Mapping) and _text(p.get("node_id", p.get("target_node_id"))) == target_id]
            target_catalog = catalog.get(target_id, {}) if isinstance(catalog.get(target_id), Mapping) else {}
            evidence = _evidence_metadata(personalization_by_node, target_id)
            evidence_status = evidence.get("evidence_status")
            if evidence_status == "observed_difficulty":
                raw_actions.append({
                    "action_id": f"review:{target_id}",
                    "kind": "learn",
                    "target_node_id": target_id,
                    "title": f"Review {node.get('title', target_id)}",
                    "reason_codes": ["independent_check_found_difficulty", "targeted_review_before_retry", *evidence.get("personalization_reason_codes", [])],
                    "reason": "The current independent result found difficulty in this scope. Review it before another application attempt.",
                    "estimated_minutes": target_catalog.get("estimated_minutes"),
                    "system_calls": target_catalog.get("system_calls", 0),
                    "estimated_new_nodes": target_catalog.get("estimated_new_nodes", 0),
                    "resource_ids": _as_list(target_catalog.get("resource_ids")) or _resource_ids_for_node(context, target_id),
                    "required_for_target": True,
                    **evidence,
                })
                continue
            prerequisite_evidence = _verified_prerequisite_evidence(target_id, graph, verified, personalization_by_node)
            options = practice_options or ([target_catalog] if target_catalog.get("risk_level") else [])
            high_risk_seen = False
            eligible_practice_count = 0
            for item in options:
                risk_level = _text(item.get("risk_level", target_catalog.get("risk_level", "normal"))).casefold()
                if risk_level in {"high", "advanced"}:
                    high_risk_seen = True
                    required_evidence = [str(value) for value in _as_list(item.get("required_evidence_node_ids", target_catalog.get("required_evidence_node_ids", []))) if _text(value)]
                    missing_evidence = [value for value in required_evidence if value not in verified]
                    if not required_evidence or missing_evidence:
                        blocked.append({
                            "target_node_id": target_id,
                            "action_id": _candidate_id(item, f"practice:{target_id}"),
                            "reason_codes": ["insufficient_evidence_for_high_risk_action"],
                            "missing_prerequisites": [{"node_id": value, "group_rule": "all", "group_id": None} for value in missing_evidence],
                        })
                        for foundation_id in missing_evidence:
                            foundation = nodes.get(foundation_id)
                            if foundation is None or _is_excluded(foundation, excluded):
                                continue
                            details = catalog.get(foundation_id, {}) if isinstance(catalog.get(foundation_id), Mapping) else {}
                            if not any(action.get("target_node_id") == foundation_id and action.get("kind") == "learn" for action in raw_actions):
                                raw_actions.append({
                                    "action_id": f"learn:{foundation_id}",
                                    "kind": "learn",
                                    "target_node_id": foundation_id,
                                    "title": _text(foundation.get("title")) or foundation_id,
                                    "reason_codes": ["high_risk_action_evidence_required"],
                                    "reason": "Build explicitly required evidence before a high-risk action.",
                                    "estimated_minutes": details.get("estimated_minutes"),
                                    "resource_ids": _as_list(details.get("resource_ids")) or _resource_ids_for_node(context, foundation_id),
                                    "required_for_target": True,
                                })
                        if not missing_evidence:
                            raw_actions.append({
                                "action_id": f"clarify:risk-evidence:{target_id}",
                                "kind": "clarify",
                                "target_node_id": None,
                                "title": "Clarify required evidence for the advanced action",
                                "reason_codes": ["high_risk_evidence_requirements_missing"],
                                "reason": "The context marks this action high risk but does not specify required evidence nodes.",
                                "estimated_minutes": item.get("clarification_minutes"),
                            })
                        continue
                eligible_practice_count += 1
                raw_actions.append({
                    "action_id": _candidate_id(item, f"practice:{target_id}"),
                    "kind": "practice",
                    "target_node_id": target_id,
                    "title": _text(item.get("title")) or f"Apply {node.get('title', target_id)}",
                    "reason_codes": list(dict.fromkeys(["target_prerequisites_satisfied", *evidence.get("personalization_reason_codes", [])])),
                    "reason": _text(item.get("reason")) or "Practice the confirmed goal scope.",
                    "estimated_minutes": item.get("estimated_minutes"),
                    "resource_ids": _as_list(item.get("resource_ids")) or _resource_ids_for_node(context, target_id),
                    "risk_level": risk_level,
                    "required_for_target": True,
                    **evidence,
                    "prerequisite_evidence_refs": prerequisite_evidence,
                })
            if not options and not high_risk_seen:
                if evidence_status == "self_reported":
                    practice_title = f"Review {node.get('title', target_id)}"
                    practice_reason = "The self-report is a useful review cue, but it does not establish verified mastery."
                    practice_reasons = ["target_prerequisites_satisfied", "self_report_followup_review", "self_report_not_verified"]
                elif evidence_status in {"assisted_performance", "assisted_performance_with_difficulty", "assessment_unknown_independence"}:
                    practice_title = f"Review {node.get('title', target_id)}"
                    practice_reason = "The current result does not establish independent mastery; review or take an independent check."
                    practice_reasons = ["target_prerequisites_satisfied", "independent_followup_required", "evidence_not_verified"]
                elif evidence_status == "feedback_only":
                    practice_title = f"Review {node.get('title', target_id)}"
                    practice_reason = "Practice feedback is retained as feedback, not as an assessment of mastery."
                    practice_reasons = ["target_prerequisites_satisfied", "practice_feedback_not_assessment"]
                elif evidence_status == "learning_activity_only":
                    practice_title = f"Review {node.get('title', target_id)}"
                    practice_reason = "Recorded study activity does not establish mastery of this scope."
                    practice_reasons = ["target_prerequisites_satisfied", "learning_activity_not_assessment"]
                else:
                    practice_title = f"Practice {node.get('title', target_id)}"
                    practice_reason = "Required prerequisites have verified evidence; apply the goal scope next."
                    practice_reasons = ["target_prerequisites_satisfied"]
                raw_actions.append({
                    "action_id": f"practice:{target_id}",
                    "kind": "practice",
                    "target_node_id": target_id,
                    "title": practice_title,
                    "reason_codes": practice_reasons,
                    "reason": practice_reason,
                    "estimated_minutes": None,
                    "required_for_target": True,
                    **evidence,
                    "prerequisite_evidence_refs": prerequisite_evidence,
                })

    for candidate in _as_list(context.get("clarification_candidates")):
        if isinstance(candidate, Mapping):
            candidate_id = _text(candidate.get("candidate_id", candidate.get("question_id"))) or "clarify-scope"
            raw_actions.append({
                "action_id": f"clarify:{candidate_id}",
                "kind": "clarify",
                "target_node_id": None,
                "title": _text(candidate.get("question")) or "Clarify scope or evidence",
                "reason_codes": ["clarification_candidate"],
                "reason": "Resolve an ambiguity without treating it as a failure.",
                "candidate_ref": deepcopy(candidate),
                "estimated_minutes": candidate.get("estimated_minutes"),
                "goal_relevance": candidate.get("goal_relevance", 0.8),
            })

    # Expansion remains a proposal for graph_evolution to review; no node or state is changed here.
    expansion_suggestions: list[dict[str, Any]] = []
    expansion_rejections: list[dict[str, Any]] = []
    node_budget = budgets.get("generated_node_budget_remaining")
    for candidate in _as_list(context.get("expansion_candidates")):
        if not isinstance(candidate, Mapping):
            continue
        parent_id = _text(candidate.get("parent_node_id"))
        estimated_new_nodes = candidate.get("estimated_new_nodes", 1)
        if parent_id not in nodes:
            expansion_rejections.append({"action_id": _candidate_id(candidate, f"expand:{parent_id or 'unknown'}"), "reason_code": "expansion_parent_missing"})
            continue
        if isinstance(node_budget, (int, float)) and (not isinstance(estimated_new_nodes, (int, float)) or estimated_new_nodes > node_budget):
            expansion_rejections.append({"action_id": _candidate_id(candidate, f"expand:{parent_id}"), "reason_code": "exceeds_system_node_budget", "estimated_new_nodes": estimated_new_nodes})
            continue
        parent = nodes[parent_id]
        if _is_excluded(parent, excluded):
            expansion_rejections.append({"action_id": _candidate_id(candidate, f"expand:{parent_id}"), "reason_code": "goal_boundary_conflict"})
            continue
        suggestion = {
            "action_id": _candidate_id(candidate, f"expand:{parent_id}"),
            "kind": "expand",
            "parent_node_id": parent_id,
            "reason": _text(candidate.get("reason")) or "Propose a bounded local expansion for graph review.",
            "reason_codes": ["local_expansion_proposal"],
            "estimated_new_nodes": estimated_new_nodes,
            "system_calls": candidate.get("system_calls", 1),
            "proxy_score": round(_bounded(candidate.get("goal_relevance"), 0.5) + _bounded(candidate.get("evidence_gap"), 0.0) - _bounded(candidate.get("scope_overshoot"), 0.0), 6),
        }
        expansion_suggestions.append(suggestion)
        raw_actions.append({**suggestion, "target_node_id": parent_id, "goal_relevance": candidate.get("goal_relevance", 0.5), "evidence_gap": candidate.get("evidence_gap", 0.0), "scope_overshoot": candidate.get("scope_overshoot", 0.0), "estimated_minutes": candidate.get("estimated_minutes")})

    eligible: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = list(expansion_rejections) + diagnostic_rejections
    for action in raw_actions:
        if action.get("kind") != "expand" and action.get("target_node_id"):
            node = nodes.get(str(action["target_node_id"]))
            if node is not None:
                excluded_term = _is_excluded(node, excluded)
                if excluded_term:
                    rejected.append({"action_id": action.get("action_id"), "reason_code": "goal_boundary_conflict", "excluded_topic": excluded_term})
                    continue
        fits, fit_reason, minutes = _budget_fit(action, budgets, preferences)
        if not fits:
            rejected.append({
                "action_id": action.get("action_id"),
                "target_node_id": action.get("target_node_id"),
                "reason_code": fit_reason,
                "estimated_minutes": minutes,
            })
            continue
        scored = _score_action(action, budgets, preferences, weights, node_states, personalization_by_node)
        scored["budget_fit"] = fit_reason
        eligible.append(scored)

    # Stable tie-breaking keeps offline runs reproducible.
    eligible.sort(key=lambda item: (-_number(item.get("proxy_score")), _text(item.get("kind")), _text(item.get("target_node_id")), _text(item.get("action_id"))))
    expansion_suggestions = [
        {
            "action_id": item.get("action_id"),
            "parent_node_id": item.get("parent_node_id", item.get("target_node_id")),
            "reason": item.get("reason"),
            "reason_codes": item.get("reason_codes", []),
            "estimated_new_nodes": item.get("estimated_new_nodes"),
            "proxy_score": item.get("proxy_score"),
            "proxy_components": item.get("proxy_components"),
            "budget_fit": item.get("budget_fit"),
        }
        for item in eligible if item.get("kind") == "expand"
    ]
    if not eligible:
        clarification = [item for item in raw_actions if item.get("kind") == "clarify"]
        if clarification:
            for action in clarification:
                fits, fit_reason, minutes = _budget_fit(action, budgets, preferences)
                if fits:
                    eligible.append(_score_action(action, budgets, preferences, weights, node_states, personalization_by_node) | {"budget_fit": fit_reason})
            eligible.sort(key=lambda item: (-_number(item.get("proxy_score")), _text(item.get("action_id"))))

    return {
        "status": "ok" if eligible else "needs_input",
        "actions": eligible,
        "selected_action": eligible[0] if eligible else None,
        "blocked_candidates": blocked + rejected,
        "expansion_suggestions": expansion_suggestions,
        "warnings": warnings,
        "budgets": dict(budgets),
        "user_preferences": {"preferred_action_kinds": _as_list(preferences.get("preferred_action_kinds"))},
        "history_cursor": context.get("history_cursor"),
        "method_version": METHOD_VERSION,
        "score_interpretation": "heuristic ranking proxy; not information gain, expected learning gain, or a calibrated risk estimate",
    }
