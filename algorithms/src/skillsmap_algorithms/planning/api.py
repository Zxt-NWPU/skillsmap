"""Constraint-first, explainable one-step planning baseline.

This module proposes actions only. It does not update a graph, learner state, or database.
Scores are ranking proxies, not information gain or learning-effect estimates.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from typing import Any, Iterable, Mapping


METHOD_VERSION = "planning-transparent-one-step-0.1.0"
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
    targets: list[str], graph: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]], verified: set[str]
) -> tuple[set[str], list[dict[str, Any]], list[str]]:
    """Return unmet prerequisites and target advancement blocks, respecting all/any groups."""
    incoming: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    warnings: list[str] = []
    for edge in _as_list(graph.get("edges")):
        if not isinstance(edge, Mapping) or edge.get("relation") != "prerequisite":
            continue
        if edge.get("requirement", "required") == "optional":
            continue
        incoming[_text(edge.get("target_id"))].append(edge)

    missing: set[str] = set()
    blocked: list[dict[str, Any]] = []
    for target_id in targets:
        target_missing: list[dict[str, Any]] = []
        grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        ungrouped: list[Mapping[str, Any]] = []
        invalid_group = False
        for edge in incoming.get(target_id, []):
            source_id = _text(edge.get("source_id"))
            group = edge.get("prerequisite_group")
            if isinstance(group, Mapping) and _text(group.get("group_id")):
                grouped[str(group["group_id"])].append(edge)
            else:
                ungrouped.append(edge)
            if source_id not in nodes:
                warnings.append(f"prerequisite_source_missing:{source_id or 'unknown'}")
                invalid_group = True

        for edge in ungrouped:
            source_id = _text(edge.get("source_id"))
            if source_id and source_id not in verified:
                missing.add(source_id)
                target_missing.append({"node_id": source_id, "group_rule": "all", "group_id": None})

        for group_id, edges in grouped.items():
            rules = {edge.get("prerequisite_group", {}).get("rule") for edge in edges if isinstance(edge.get("prerequisite_group"), Mapping)}
            if len(rules) != 1 or not rules.issubset({"all", "any"}):
                warnings.append(f"invalid_prerequisite_group:{group_id}")
                invalid_group = True
                continue
            rule = next(iter(rules))
            source_ids = list(dict.fromkeys(_text(edge.get("source_id")) for edge in edges if _text(edge.get("source_id"))))
            if rule == "all":
                for source_id in source_ids:
                    if source_id not in verified:
                        missing.add(source_id)
                        target_missing.append({"node_id": source_id, "group_rule": "all", "group_id": group_id})
            elif not any(source_id in verified for source_id in source_ids):
                for source_id in source_ids:
                    missing.add(source_id)
                    target_missing.append({"node_id": source_id, "group_rule": "any", "group_id": group_id})

        if target_missing or invalid_group:
            blocked.append({
                "target_node_id": target_id,
                "reason_codes": ["unsatisfied_prerequisite"] if target_missing else ["invalid_prerequisite_graph"],
                "missing_prerequisites": target_missing,
            })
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
    features = {
        "goal_relevance": relevance,
        "evidence_gap": gap,
        "checkability": checkability,
        "preference_fit": preference_fit,
        "normalized_cost_penalty": cost,
        "scope_overshoot_penalty": overshoot,
    }
    score = (
        _number(weights.get("goal_relevance"), DEFAULT_WEIGHTS["goal_relevance"]) * relevance
        + _number(weights.get("evidence_gap"), DEFAULT_WEIGHTS["evidence_gap"]) * gap
        + _number(weights.get("checkability"), DEFAULT_WEIGHTS["checkability"]) * checkability
        + _number(weights.get("preference_fit"), DEFAULT_WEIGHTS["preference_fit"]) * preference_fit
        - _number(weights.get("normalized_cost_penalty"), DEFAULT_WEIGHTS["normalized_cost_penalty"]) * cost
        - _number(weights.get("scope_overshoot_penalty"), DEFAULT_WEIGHTS["scope_overshoot_penalty"]) * overshoot
    )
    result = dict(action)
    result["proxy_score"] = round(score, 6)
    result["proxy_components"] = features
    return result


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
    verified = _verified_node_ids(context.get("capability_state"))
    node_states: dict[str, Any] = {}
    capability_state = context.get("capability_state")
    if isinstance(capability_state, Mapping):
        states = capability_state.get("states", capability_state.get("by_node", {}))
        if isinstance(states, Mapping):
            node_states = {str(k): (v.get("status") if isinstance(v, Mapping) else None) for k, v in states.items()}
        elif isinstance(states, list):
            node_states = {_text(item.get("node_id")): item.get("status") for item in states if isinstance(item, Mapping) and _text(item.get("node_id"))}
    for node_id in verified:
        node_states[node_id] = "verified"

    warnings = list(graph_issues)
    unmet, blocked, prereq_warnings = _prerequisite_gaps(targets, graph, nodes, verified)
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
    catalog = context.get("action_catalog") if isinstance(context.get("action_catalog"), Mapping) else {}
    catalog = dict(catalog)
    for study in _as_list(context.get("study_actions")):
        if isinstance(study, Mapping):
            study_node_id = _text(study.get("node_id", study.get("target_node_id")))
            if study_node_id and study_node_id not in catalog:
                catalog[study_node_id] = study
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
        action = {
            "action_id": f"learn:{node_id}",
            "kind": "learn",
            "target_node_id": node_id,
            "title": _text(node.get("title")) or node_id,
            "reason_codes": ["required_prerequisite_evidence_missing"],
            "reason": "Build the required prerequisite or ask for a short check before advancing.",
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
        if node_id not in unmet and node_id not in targets:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "diagnostic_not_actionable_for_current_state", "node_id": node_id})
            continue
        excluded_term = _is_excluded(nodes[node_id], excluded)
        if excluded_term:
            diagnostic_rejections.append({"action_id": f"check:{candidate_id}", "candidate_id": candidate_id, "reason_code": "goal_boundary_conflict", "node_id": node_id, "excluded_topic": excluded_term})
            continue
        burden = candidate.get("expected_burden") if isinstance(candidate.get("expected_burden"), Mapping) else {}
        action = {
            "action_id": f"check:{candidate_id}",
            "kind": "check",
            "target_node_id": node_id,
            "title": _text(candidate.get("title")) or f"Check {nodes[node_id].get('title', node_id)}",
            "reason_codes": ["diagnostic_candidate_from_assessment"],
            "reason": "Use the supplied diagnostic candidate to verify a prerequisite that can change the next step.",
            "candidate_ref": deepcopy(candidate),
            "estimated_minutes": candidate.get("estimated_minutes", burden.get("minutes")),
            "system_calls": candidate.get("system_calls", 0),
            "estimated_new_nodes": candidate.get("estimated_new_nodes", 0),
            "goal_relevance": candidate.get("goal_relevance", 1.0),
            "checkability": candidate.get("checkability", 1.0),
            "required_for_target": True,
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
                    "reason_codes": ["target_prerequisites_satisfied"],
                    "reason": _text(item.get("reason")) or "Practice the confirmed goal scope.",
                    "estimated_minutes": item.get("estimated_minutes"),
                    "resource_ids": _as_list(item.get("resource_ids")) or _resource_ids_for_node(context, target_id),
                    "risk_level": risk_level,
                    "required_for_target": True,
                })
            if not options and not high_risk_seen:
                raw_actions.append({
                    "action_id": f"practice:{target_id}",
                    "kind": "practice",
                    "target_node_id": target_id,
                    "title": f"Practice {node.get('title', target_id)}",
                    "reason_codes": ["target_prerequisites_satisfied"],
                    "reason": "Required prerequisites have verified evidence; apply the goal scope next.",
                    "estimated_minutes": None,
                    "required_for_target": True,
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
            rejected.append({"action_id": action.get("action_id"), "reason_code": fit_reason, "estimated_minutes": minutes})
            continue
        scored = _score_action(action, budgets, preferences, weights, node_states)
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
    blocked.extend({"target_node_id": target_id, "reason_codes": ["target_node_missing"], "missing_prerequisites": []} for target_id in targets if target_id not in nodes)

    if not eligible:
        clarification = [item for item in raw_actions if item.get("kind") == "clarify"]
        if clarification:
            for action in clarification:
                fits, fit_reason, minutes = _budget_fit(action, budgets, preferences)
                if fits:
                    eligible.append(_score_action(action, budgets, preferences, weights, node_states) | {"budget_fit": fit_reason})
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
