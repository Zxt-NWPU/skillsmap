"""Run SkillsMap's deterministic core comparisons and collect peer experiment reports.

Usage from the repository root:
    python algorithms/evaluation/run_core_benchmark.py

This runner calls the owners' algorithm APIs. It contains experiment adapters and
metrics only; it does not reimplement the peer-owned graph or learner algorithms.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import inspect
import json
import locale
import os
import platform
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "algorithms"))
sys.path.insert(0, str(REPO_ROOT / "algorithms" / "src"))
sys.path.insert(0, str(REPO_ROOT / "algorithms" / "baselines"))

from evaluation.core import (  # noqa: E402
    budget_select_candidates,
    candidate_selection_metrics,
    classify_fixture_format,
    route_metrics,
    resource_ranking_metrics,
    safe_rate,
    validate_case_fixture,
    validate_owner_fixture,
    wiki_experiment_metrics,
    wiki_metrics,
)
from evaluation.fairness_audit import audit_extended_acceptance_report  # noqa: E402
from evaluation.reporting import (  # noqa: E402
    aggregate_peer_experiment_reports,
    git_snapshot,
    utc_now_iso,
    write_run_report,
)
from evaluation.splits import split_case_families  # noqa: E402
from planning_fixed_depth import METHOD_VERSION as FIXED_DEPTH_METHOD_VERSION  # noqa: E402
from planning_fixed_depth import fixed_depth_nodes  # noqa: E402
from planning_relevance_greedy import METHOD_VERSION as RELEVANCE_GREEDY_METHOD_VERSION  # noqa: E402
from planning_relevance_greedy import action_costs, goal_relevance_order  # noqa: E402
from resource_match import METHOD_VERSION as RESOURCE_MATCH_METHOD_VERSION  # noqa: E402
from resource_match import rank_resource_matches  # noqa: E402
from wiki_citation_only import METHOD_VERSION as CITATION_ONLY_WIKI_METHOD_VERSION  # noqa: E402
from wiki_citation_only import compile_cited_proposals  # noqa: E402
from skillsmap_algorithms.assessment.api import propose_checks  # noqa: E402
from skillsmap_algorithms.learner_modeling.api import build_learner_state  # noqa: E402
from skillsmap_algorithms.planning.api import DEFAULT_WEIGHTS, METHOD_VERSION as PLANNING_METHOD_VERSION  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import METHOD_VERSION as RESOURCE_RANKING_METHOD_VERSION  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402
from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402
from wiki_plain_summary import METHOD_VERSION as PLAIN_SUMMARY_METHOD_VERSION  # noqa: E402
from wiki_plain_summary import plain_summary  # noqa: E402


CONFIG_PATH = REPO_ROOT / "algorithms" / "configs" / "core-benchmark.json"
INPUT_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-core-benchmark-v1.json"
HISTORICAL_EXTENDED_REPORT_PATH = REPO_ROOT / "artifacts" / "reports" / "extended-acceptance-20261009T091201Z" / "report.json"
MEMORY_REPORT_VERSION = "member-b-memory-report-v2"
MEMORY_CURRENT_METHOD = "scope_evidence_ledger"


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical_digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _decode_process_output(value: bytes) -> str:
    encodings = ["utf-8", locale.getpreferredencoding(False)]
    if sys.platform == "win32":
        encodings.append("mbcs")
    for encoding in dict.fromkeys(encodings):
        try:
            return value.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return value.decode("utf-8", errors="replace")


def _timed(call: Callable[[], Any]) -> tuple[Any, float]:
    started = perf_counter()
    value = call()
    return value, round(perf_counter() - started, 8)


def _case_check(case_id: str, passed: bool, expected: Any, observed: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "status": "measured_pass" if passed else "measured_fail",
        "expected": expected,
        "observed": observed,
        "pass_rate": {"value": 1.0 if passed else 0.0, "status": "measured", "numerator": int(passed), "denominator": 1},
        "evidence_level": "synthetic_software_behavior_pending_expert_review",
    }


def _node_for_expansion(item: Mapping[str, Any]) -> dict[str, Any]:
    node_id = str(item["node_id"])
    return {
        "node_id": node_id,
        "title": str(item.get("title", node_id)),
        "description": str(item.get("title", node_id)),
        "kind": str(item.get("kind", "topic")),
        "scope": {"coverage": [node_id], "depth": "basic", "context": str(item.get("title", node_id))},
    }


def _run_expansion_comparison(scenario: Mapping[str, Any], configured_costs: Mapping[str, Any]) -> dict[str, Any]:
    target_id = str(scenario["goal_node_id"])
    item_by_id = {str(item["node_id"]): item for item in scenario["nodes"]}
    graph = {
        "graph_version": "synthetic-expansion-v1",
        "nodes": [_node_for_expansion(item) for item in scenario["nodes"]],
        "edges": [
            {"edge_id": f"composition-{index}", "source_id": pair[0], "target_id": pair[1], "relation": "composition", "requirement": "required"}
            for index, pair in enumerate(scenario["composition_edges"])
        ],
    }
    budgets = dict(scenario["budget"])
    candidate_ids = sorted(set(item_by_id) - {target_id})
    excluded_terms = [str(item).casefold() for item in scenario.get("excluded_topics", [])]
    excluded_ids = [
        node_id
        for node_id, item in item_by_id.items()
        if node_id != target_id and any(term in str(item.get("title", "")).casefold() for term in excluded_terms)
    ]
    relevant_ids = [node_id for node_id in candidate_ids if item_by_id[node_id].get("expected_relevant") is True]
    costs = {
        node_id: {
            "estimated_minutes": configured_costs.get("estimated_minutes"),
            "system_calls": configured_costs.get("system_calls"),
            "estimated_new_nodes": configured_costs.get("estimated_new_nodes"),
        }
        for node_id in candidate_ids
    }
    shared_input_digest = _canonical_digest({"graph": graph, "target_node_id": target_id, "candidate_costs": costs, "budgets": budgets})

    methods: dict[str, dict[str, Any]] = {}

    def record_method(method_id: str, make_order: Callable[[], tuple[list[str], dict[str, Any] | None]]) -> None:
        started = perf_counter()
        order, details = make_order()
        selection = budget_select_candidates(order, costs, budgets)
        metrics = candidate_selection_metrics(selection["selected_candidate_ids"], candidate_ids, relevant_ids, excluded_ids)
        methods[method_id] = {
            "status": "measured",
            "method_version": {
                "full_expansion": "full-descendant-enumeration-common-budget-0.1.0",
                "fixed_depth": FIXED_DEPTH_METHOD_VERSION,
                "goal_relevance_only": "fixture-goal-relevance-sort-0.1.0",
                "transparent_one_step": PLANNING_METHOD_VERSION,
            }[method_id],
            "candidate_order": order,
            "candidate_count_before_budget": len(order),
            "budget_selection": selection,
            "metrics": metrics,
            "comparison_input_sha256": shared_input_digest,
            "elapsed_seconds": round(perf_counter() - started, 8),
            "algorithm_calls": 1 if method_id == "transparent_one_step" else 0,
            "budget_selector_calls": 1,
            "retry_count": 0,
            "details": details or {},
        }

    def full_order() -> tuple[list[str], dict[str, Any]]:
        return sorted(candidate_ids), {"expansion_policy": "enumerate_all_descendants_then_apply_common_cumulative_budget"}

    def fixed_order() -> tuple[list[str], dict[str, Any]]:
        expanded = fixed_depth_nodes(graph, [target_id], depth=int(scenario.get("fixed_depth", 1)))
        return [node_id for node_id in expanded if node_id != target_id], {"depth": int(scenario.get("fixed_depth", 1))}

    def relevance_order() -> tuple[list[str], dict[str, Any]]:
        ordered = sorted(candidate_ids, key=lambda node_id: (-float(item_by_id[node_id].get("goal_relevance", 0.0)), node_id))
        return ordered, {"ranking_signal": "fixture-provided goal_relevance descending, no weighted proxy"}

    def transparent_order() -> tuple[list[str], dict[str, Any]]:
        expansion_candidates = []
        for node_id in candidate_ids:
            item = item_by_id[node_id]
            expansion_candidates.append({
                "action_id": f"expand:{node_id}",
                "parent_node_id": node_id,
                "reason": "Synthetic benchmark expansion proposal.",
                "goal_relevance": item.get("goal_relevance"),
                "evidence_gap": item.get("evidence_gap"),
                "scope_overshoot": item.get("scope_overshoot"),
                **costs[node_id],
            })
        context = {
            "goal": {"goal_id": "goal-expansion", "spec": {"boundary": {"excluded_topics": scenario.get("excluded_topics", [])}}},
            "target_node_ids": [target_id],
            "graph": graph,
            "capability_state": {"verified_node_ids": [target_id]},
            "budgets": budgets,
            "expansion_candidates": expansion_candidates,
            "user_preferences": {},
        }
        output, api_elapsed = _timed(lambda: plan_next_actions(context))
        ranked = [str(item.get("parent_node_id")) for item in output.get("expansion_suggestions", []) if item.get("parent_node_id")]
        order = list(dict.fromkeys(ranked))
        return order, {
            "planner_method_version": output.get("method_version"),
            "planner_status": output.get("status"),
            "planner_selected_action": output.get("selected_action"),
            "planner_warnings": output.get("warnings", []),
            "planner_blocked_candidates": output.get("blocked_candidates", []),
            "planner_output": output,
            "planner_api_elapsed_seconds": api_elapsed,
        }

    record_method("full_expansion", full_order)
    record_method("fixed_depth", fixed_order)
    record_method("goal_relevance_only", relevance_order)
    record_method("transparent_one_step", transparent_order)
    shared_digests = {result["comparison_input_sha256"] for result in methods.values()}

    expansion_candidates = []
    for node_id in candidate_ids:
        item = item_by_id[node_id]
        expansion_candidates.append({
            "action_id": f"expand:{node_id}", "parent_node_id": node_id,
            "reason": "Synthetic benchmark expansion proposal.",
            "goal_relevance": item.get("goal_relevance"), "evidence_gap": item.get("evidence_gap"),
            "scope_overshoot": item.get("scope_overshoot"), **costs[node_id],
        })
    common_context = {
        "goal": {"goal_id": "goal-expansion", "spec": {"boundary": {"excluded_topics": scenario.get("excluded_topics", [])}}},
        "target_node_ids": [target_id], "graph": graph,
        "capability_state": {"verified_node_ids": [target_id]}, "budgets": budgets,
        "expansion_candidates": expansion_candidates, "user_preferences": {},
    }
    common_plan, common_projection_elapsed = _timed(lambda: plan_next_actions(common_context))
    feasible_actions = [item for item in common_plan.get("actions", []) if isinstance(item, Mapping) and item.get("kind") == "expand" and item.get("action_id")]
    feasible_by_id = {str(item["action_id"]): item for item in feasible_actions}
    feasible_ids = sorted(feasible_by_id)
    feasible_costs = {
        action_id: {
            "estimated_minutes": feasible_by_id[action_id].get("estimated_minutes"),
            "system_calls": feasible_by_id[action_id].get("system_calls", 0),
            "estimated_new_nodes": feasible_by_id[action_id].get("estimated_new_nodes", 0),
        }
        for action_id in feasible_ids
    }
    depth_nodes = set(fixed_depth_nodes(graph, [target_id], depth=int(scenario.get("fixed_depth", 1))))
    full_order, full_order_elapsed = _timed(lambda: list(feasible_ids))
    fixed_order_same_pool, fixed_order_elapsed = _timed(lambda: sorted(feasible_ids, key=lambda action_id: (
        0 if feasible_by_id[action_id].get("parent_node_id") in depth_nodes else 1,
        str(feasible_by_id[action_id].get("parent_node_id", "")), action_id,
    )))
    relevance_order_same_pool, relevance_order_elapsed = _timed(lambda: [str(item["action_id"]) for item in sorted(feasible_actions, key=lambda item: (
        -float((item.get("proxy_components") or {}).get("goal_relevance", 0.0)), str(item.get("action_id", ""))
    ))])
    current_order_same_pool, current_order_elapsed = _timed(lambda: [str(item["action_id"]) for item in feasible_actions])
    same_constraint_orders = {
        "full_feasible_pool_stable_enumeration": full_order,
        "fixed_depth_priority_over_same_pool": fixed_order_same_pool,
        "goal_relevance_only_same_pool": relevance_order_same_pool,
        "transparent_one_step_same_pool": current_order_same_pool,
    }
    same_constraint_ranking_elapsed = {
        "full_feasible_pool_stable_enumeration": full_order_elapsed,
        "fixed_depth_priority_over_same_pool": fixed_order_elapsed,
        "goal_relevance_only_same_pool": relevance_order_elapsed,
        "transparent_one_step_same_pool": current_order_elapsed,
    }
    hard_matched_methods: dict[str, Any] = {}
    for method_id, order in same_constraint_orders.items():
        started = perf_counter()
        selector = budget_select_candidates(order, feasible_costs, budgets)
        selected_parents = [str(feasible_by_id[action_id].get("parent_node_id")) for action_id in selector["selected_candidate_ids"] if action_id in feasible_by_id]
        hard_matched_methods[method_id] = {
            "status": "measured",
            "candidate_order": order,
            "candidate_action_ids": feasible_ids,
            "selected_action_ids": selector["selected_candidate_ids"],
            "selected_node_ids": selected_parents,
            "budget_selection": selector,
            "metrics": candidate_selection_metrics(selected_parents, candidate_ids, relevant_ids, excluded_ids),
            "ranking_elapsed_seconds": same_constraint_ranking_elapsed[method_id],
            "budget_selection_and_metrics_elapsed_seconds": round(perf_counter() - started, 8),
            "elapsed_seconds": round(common_projection_elapsed + same_constraint_ranking_elapsed[method_id] + perf_counter() - started, 8),
            "elapsed_includes_shared_constraint_projection": True,
            "shared_planner_projection_calls": 1,
            "ranking_calls": 1,
            "budget_selector_calls": 1,
            "retry_count": 0,
            "method_version": common_plan.get("method_version") if method_id == "transparent_one_step_same_pool" else (
                FIXED_DEPTH_METHOD_VERSION if method_id == "fixed_depth_priority_over_same_pool" else (
                    "full-feasible-pool-stable-order-0.1.0" if method_id == "full_feasible_pool_stable_enumeration" else "goal-relevance-only-same-pool-0.1.0"
                )
            ),
        }
    hard_matched_pool_digest = _canonical_digest(feasible_actions)
    return {
        "status": "measured",
        "scenario": "same_graph_same_candidates_same_candidate_costs_same_cumulative_budget",
        "comparison_role": "candidate_enumeration_diagnostic_not_constraint_matched_ranking_comparison",
        "hard_constraint_matching": {
            "full_expansion": False,
            "fixed_depth": False,
            "goal_relevance_only": False,
            "transparent_one_step": True,
            "interpretation": "do not attribute differences to ranking; raw arms do not share planner hard-constraint filtering",
        },
        "input_sha256": shared_input_digest,
        "candidate_ids": candidate_ids,
        "required_relevant_candidate_ids": relevant_ids,
        "excluded_candidate_ids": excluded_ids,
        "budget": budgets,
        "budget_per_candidate": dict(configured_costs),
        "all_methods_received_same_comparison_input": len(shared_digests) == 1,
        "methods": methods,
        "same_constraint_ranking_comparison": {
            "status": "measured",
            "common_hard_constraint_method_version": common_plan.get("method_version"),
            "hard_constraint_projection_elapsed_seconds": common_projection_elapsed,
            "candidate_action_ids": feasible_ids,
            "candidate_pool_sha256": hard_matched_pool_digest,
            "all_methods_received_same_candidate_pool": all(item["candidate_action_ids"] == feasible_ids for item in hard_matched_methods.values()),
            "all_methods_received_same_input_and_budget": True,
            "methods": hard_matched_methods,
            "hard_constraint_rejections": common_plan.get("blocked_candidates", []),
            "interpretation": "primary ranking comparison conditional on the same planner-enforced boundary and individual budget filters; fixed depth is a priority ordering over the shared pool so no arm receives a different candidate set",
        },
        "limitations": [
            "The full-expansion arm enumerates the same pre-existing synthetic graph before the shared budget selector; it does not generate unbounded new graph nodes.",
            "The transparent planner returns a ranked proposal list; the evaluation layer applies the same cumulative budget envelope to each arm without modifying planner scores.",
            "Relevance labels are hand-authored synthetic software checks pending expert review, not validated learning targets.",
        ],
    }


def _diagnostic_graph() -> dict[str, Any]:
    coverage = ["select-element-by-id", "bind-click-event", "detect-empty-input"]
    foundations = [
        {"node_id": "foundation-select", "coverage": coverage[0], "title": "Select the intended DOM element"},
        {"node_id": "foundation-binding", "coverage": coverage[1], "title": "Bind the click handler"},
        {"node_id": "foundation-condition", "coverage": coverage[2], "title": "Check the conditional path"},
    ]
    nodes = [
        {
            "node_id": item["node_id"], "title": item["title"], "kind": "foundation",
            "goal_id": "goal-button",
            "scope": {"capability_id": item["node_id"], "coverage": [item["coverage"]], "depth": "basic", "context": "synthetic diagnostic benchmark"},
            "evidence_refs": [],
        }
        for item in foundations
    ]
    nodes.extend([
        {"node_id": "target-button", "title": "Make the button respond", "kind": "goal", "goal_id": "goal-button", "scope": {"capability_id": "target-button", "coverage": ["button responds to click"], "depth": "basic", "context": "synthetic diagnostic benchmark"}, "evidence_refs": []},
        {"node_id": "application-widget", "title": "Build a reusable widget", "kind": "application", "goal_id": "goal-button", "scope": {"capability_id": "application-widget", "coverage": ["reusable widget"], "depth": "application", "context": "optional application"}, "evidence_refs": []},
    ])
    edges = [
        {
            "edge_id": f"required-{item['node_id']}", "source_id": item["node_id"], "target_id": "target-button",
            "relation": "prerequisite", "requirement": "required",
            "prerequisite_group": {"group_id": "button-foundations", "rule": "all"}, "evidence_refs": [],
        }
        for item in foundations
    ]
    edges.append({"edge_id": "optional-application", "source_id": "target-button", "target_id": "application-widget", "relation": "application", "requirement": "optional", "prerequisite_group": None, "evidence_refs": []})
    return {"goal_id": "goal-button", "goal_version": 1, "graph_version": 1, "nodes": nodes, "edges": edges, "sources": [], "content_status": "synthetic"}


def _event_for_foundation(kind: str, event_id: str, node_id: str, coverage: str) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": event_id,
        "goal_id": "goal-button",
        "node_id": node_id,
        "graph_version": 1,
        "kind": kind,
        "scope": {"capability_id": node_id, "coverage": [coverage], "depth": "basic", "context": "synthetic diagnostic benchmark"},
        "occurred_at": "2026-10-03T10:00:00Z",
        "recorded_at": "2026-10-03T10:01:00Z",
    }
    if kind == "assessment":
        event["assessment"] = {"check_id": "check-js-select-id", "rubric_version": "synthetic-v1", "result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": [coverage]}
    return event


def _build_actual_capability_state(graph: Mapping[str, Any], event: Mapping[str, Any], trusted: bool) -> tuple[dict[str, Any], float]:
    context = {
        "authorized_events": [dict(event)],
        "current_graph": graph,
        "history_cutoff": "2026-10-04T07:00:00Z",
        "trusted_event_ids": [event["event_id"]] if trusted else [],
        "scope_map": {},
    }
    result, elapsed = _timed(lambda: build_learner_state(context))
    return result, elapsed


def _build_actual_planner_context(
    graph: Mapping[str, Any],
    capability_state: Mapping[str, Any],
    diagnostic_candidates: list[dict[str, Any]],
    declined_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "goal": {
            "goal_id": "goal-button",
            "spec": {"title": "Make the button respond", "boundary": {"included_topics": ["button response"], "excluded_topics": ["backend deployment"]}},
        },
        "target_node_ids": ["target-button"],
        "graph": graph,
        "capability_state": capability_state,
        "diagnostic_candidates": diagnostic_candidates,
        "user_preferences": {"declined_candidate_ids": declined_candidate_ids or []},
        "history_cursor": "synthetic-history-12",
        "budgets": {"learning_minutes_remaining": 12, "system_call_budget_remaining": 3, "generated_node_budget_remaining": 2},
        "action_catalog": {
            "foundation-select": {"estimated_minutes": 4},
            "foundation-binding": {"estimated_minutes": 4},
            "foundation-condition": {"estimated_minutes": 4},
        },
    }


def _run_planning_integration() -> dict[str, Any]:
    graph = _diagnostic_graph()
    self_report_event = _event_for_foundation("self_report", "evt-self-report-select", "foundation-select", "select-element-by-id")
    self_report_state, self_report_elapsed = _build_actual_capability_state(graph, self_report_event, trusted=False)
    diagnostic_candidates, diagnostics_elapsed = _timed(lambda: propose_checks({
        "issue_id": "button-no-response",
        "goal_ids": ["goal-button"],
        "evidence_refs": [self_report_event["event_id"]],
    }))
    self_report_context = _build_actual_planner_context(graph, self_report_state, diagnostic_candidates)
    self_report_plan, self_report_plan_elapsed = _timed(lambda: plan_next_actions(self_report_context))

    verified_event = _event_for_foundation("assessment", "evt-independent-select", "foundation-select", "select-element-by-id")
    verified_state, verified_state_elapsed = _build_actual_capability_state(graph, verified_event, trusted=True)
    verified_candidates, verified_diagnostics_elapsed = _timed(lambda: propose_checks({
        "issue_id": "button-no-response",
        "goal_ids": ["goal-button"],
        "evidence_refs": [verified_event["event_id"]],
    }))
    verified_context = _build_actual_planner_context(graph, verified_state, verified_candidates)
    verified_plan, verified_plan_elapsed = _timed(lambda: plan_next_actions(verified_context))

    statuses = {str(item.get("node_id")): item.get("evidence_status") for item in self_report_state.get("current_graph_targets", []) if isinstance(item, Mapping)}
    verified_statuses = {str(item.get("node_id")): item.get("evidence_status") for item in verified_state.get("current_graph_targets", []) if isinstance(item, Mapping)}
    actual_candidate_ids = {str(item.get("candidate_id")) for item in diagnostic_candidates}
    check_actions = [item for item in self_report_plan.get("actions", []) if item.get("kind") == "check"]
    preserved_ids = {str(item.get("candidate_ref", {}).get("candidate_id")) for item in check_actions if isinstance(item.get("candidate_ref"), Mapping)}
    check_refs_preserved = all(
        item.get("candidate_ref") == next((candidate for candidate in diagnostic_candidates if candidate.get("candidate_id") == item.get("candidate_ref", {}).get("candidate_id")), None)
        for item in check_actions
    )
    verified_select_actions = [
        item for item in verified_plan.get("actions", [])
        if item.get("target_node_id") == "foundation-select" and item.get("kind") in {"learn", "check"}
    ]
    checks = [
        _case_check("self-report-does-not-verify-foundation", statuses.get("foundation-select") == "self_reported", "self_reported", statuses.get("foundation-select")),
        _case_check("independent-trusted-assessment-verifies-foundation", verified_statuses.get("foundation-select") == "verified_independent", "verified_independent", verified_statuses.get("foundation-select")),
        _case_check("assessment-candidates-reach-planner-unchanged", bool(actual_candidate_ids) and actual_candidate_ids == preserved_ids and check_refs_preserved, sorted(actual_candidate_ids), sorted(preserved_ids)),
        _case_check("required-all-group-blocks-goal-advance", any(block.get("target_node_id") == "target-button" and "unsatisfied_prerequisite" in block.get("reason_codes", []) for block in self_report_plan.get("blocked_candidates", [])), "goal blocked while an all prerequisite remains unverified", self_report_plan.get("blocked_candidates", [])),
        _case_check("verified-foundation-is-not-rechecked-or-restudied", not verified_select_actions, "no learn/check action for foundation-select", verified_select_actions),
    ]

    decline_ids = sorted(actual_candidate_ids)
    declined_plan, declined_elapsed = _timed(lambda: plan_next_actions(_build_actual_planner_context(graph, self_report_state, diagnostic_candidates, decline_ids)))
    declined_checks = [item for item in declined_plan.get("actions", []) if item.get("kind") == "check" and item.get("candidate_ref", {}).get("candidate_id") in decline_ids]
    fallback_learning = [item for item in declined_plan.get("actions", []) if item.get("kind") == "learn"]
    checks.append(_case_check("declined-check-has-learning-fallback", not declined_checks and bool(fallback_learning), "no declined check repeated; at least one learn fallback", {"declined_checks": declined_checks, "learning_fallback_count": len(fallback_learning)}))

    any_graph = {
        "nodes": [
            {"node_id": node_id, "title": node_id, "kind": "foundation", "scope": {"coverage": [node_id], "depth": "basic"}}
            for node_id in ("route-python", "route-spreadsheet")
        ] + [{"node_id": "target-any", "title": "Data transform", "kind": "goal", "scope": {"coverage": ["data-transform"], "depth": "basic"}}],
        "edges": [
            {"source_id": node_id, "target_id": "target-any", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "either-route", "rule": "any"}}
            for node_id in ("route-python", "route-spreadsheet")
        ],
    }
    any_plan, any_elapsed = _timed(lambda: plan_next_actions({
        "goal": {"goal_id": "goal-any", "spec": {"boundary": {"excluded_topics": []}}},
        "target_node_ids": ["target-any"], "graph": any_graph,
        "capability_state": {"verified_node_ids": ["route-spreadsheet"]},
        "budgets": {"learning_minutes_remaining": 10, "system_call_budget_remaining": 1, "generated_node_budget_remaining": 0},
    }))
    any_metrics = route_metrics(
        any_plan.get("actions", []), prerequisite_groups=[{"group_id": "either-route", "rule": "any", "member_node_ids": ["route-python", "route-spreadsheet"]}],
        verified_node_ids=["route-spreadsheet"],
    )
    checks.append(_case_check("any-group-accepts-one-verified-alternative", not any_metrics["required_prerequisite_group_omissions"], "no any-group omission", any_metrics["required_prerequisite_group_omissions"]))

    optional_context = {
        "goal": {"goal_id": "goal-button", "spec": {"boundary": {"excluded_topics": []}}},
        "target_node_ids": ["target-button"], "graph": graph,
        "capability_state": {"verified_node_ids": ["foundation-select", "foundation-binding", "foundation-condition", "target-button"]},
        "budgets": {"learning_minutes_remaining": 10, "system_call_budget_remaining": 1, "generated_node_budget_remaining": 0},
    }
    optional_plan, optional_elapsed = _timed(lambda: plan_next_actions(optional_context))
    application_actions = [item for item in optional_plan.get("actions", []) if item.get("target_node_id") == "application-widget"]
    checks.append(_case_check("optional-application-not-required", not application_actions, "application branch not scheduled as a prerequisite", application_actions))

    budgets_graph = graph
    budget_context = {
        "goal": {"goal_id": "goal-button", "spec": {"boundary": {"excluded_topics": []}}},
        "target_node_ids": ["target-button"], "graph": budgets_graph,
        "capability_state": {"verified_node_ids": ["foundation-select", "foundation-binding", "foundation-condition", "target-button"]},
        "budgets": {"learning_minutes_remaining": 8, "system_call_budget_remaining": 2, "generated_node_budget_remaining": 2},
        "expansion_candidates": [
            {"action_id": "expand:fits", "parent_node_id": "target-button", "estimated_minutes": 4, "system_calls": 1, "estimated_new_nodes": 1, "goal_relevance": 0.8, "evidence_gap": 0.5},
            {"action_id": "expand:too-many-minutes", "parent_node_id": "target-button", "estimated_minutes": 9, "system_calls": 1, "estimated_new_nodes": 1, "goal_relevance": 0.9, "evidence_gap": 0.8},
            {"action_id": "expand:too-many-calls", "parent_node_id": "target-button", "estimated_minutes": 4, "system_calls": 3, "estimated_new_nodes": 1, "goal_relevance": 0.9, "evidence_gap": 0.8},
            {"action_id": "expand:too-many-nodes", "parent_node_id": "target-button", "estimated_minutes": 4, "system_calls": 1, "estimated_new_nodes": 3, "goal_relevance": 0.9, "evidence_gap": 0.8},
        ],
    }
    budget_plan, budget_elapsed = _timed(lambda: plan_next_actions(budget_context))
    rejected_by_id = {str(item.get("action_id")): item.get("reason_code") for item in budget_plan.get("blocked_candidates", []) if item.get("action_id")}
    expected_budget_rejections = {
        "expand:too-many-minutes": "exceeds_user_learning_budget",
        "expand:too-many-calls": "exceeds_system_call_budget",
        "expand:too-many-nodes": "exceeds_system_node_budget",
    }
    checks.append(_case_check("three-independent-planner-budgets-enforced", all(rejected_by_id.get(action_id) == reason for action_id, reason in expected_budget_rejections.items()), expected_budget_rejections, rejected_by_id))
    selected_budget_metrics = route_metrics(
        [budget_plan["selected_action"]] if budget_plan.get("selected_action") else [],
        user_learning_minutes_budget=8, system_call_budget=2, generated_node_budget=2,
    )
    checks.append(_case_check("fitting-action-within-all-three-budgets", budget_plan.get("selected_action", {}).get("action_id") == "expand:fits" and not selected_budget_metrics["budget_violations"], "expand:fits selected and no budget violation", {"selected_action": budget_plan.get("selected_action"), "budget_violations": selected_budget_metrics["budget_violations"]}))

    required_ids = ["foundation-select", "foundation-binding", "foundation-condition"]
    verified_ids = [node_id for node_id, status in statuses.items() if status == "verified_independent"]
    prerequisite_metrics = route_metrics(
        self_report_plan.get("actions", []), required_prerequisite_node_ids=required_ids,
        verified_node_ids=verified_ids,
        prerequisite_groups=[{"group_id": "button-foundations", "rule": "all", "member_node_ids": required_ids}],
    )

    return {
        "status": "measured",
        "upstream_modules": {
            "learner_model_state_version": self_report_state.get("state_version"),
            "diagnostic_candidate_versions": sorted({str(item.get("candidate_version")) for item in diagnostic_candidates}),
            "planner_method_version": self_report_plan.get("method_version"),
        },
        "integration": {
            "self_report": {"event": self_report_event, "capability_state": self_report_state, "planner_context": self_report_context, "plan": self_report_plan},
            "trusted_independent_assessment": {"event": verified_event, "capability_state": verified_state, "planner_context": verified_context, "plan": verified_plan},
        },
        "constraint_scenarios": {
            "declined_diagnostic": {"status": declined_plan.get("status"), "plan": declined_plan},
            "any_prerequisite_group": {"plan": any_plan, "metrics": any_metrics},
            "optional_application": {"plan": optional_plan},
            "three_budgets": {"plan": budget_plan, "selected_action_metrics": selected_budget_metrics},
            "all_group_prerequisite_metrics": prerequisite_metrics,
        },
        "checks": checks,
        "elapsed_seconds": {
            "learner_self_report": self_report_elapsed,
            "assessment_candidates": diagnostics_elapsed,
            "planner_self_report": self_report_plan_elapsed,
            "learner_trusted_assessment": verified_state_elapsed,
            "assessment_candidates_trusted": verified_diagnostics_elapsed,
            "planner_trusted_assessment": verified_plan_elapsed,
            "planner_decline_fallback": declined_elapsed,
            "planner_any_group": any_elapsed,
            "planner_optional_application": optional_elapsed,
            "planner_budget_cases": budget_elapsed,
        },
        "limitations": ["All events and graph objects in this integration scenario are synthetic; the run validates module wiring and evidence-status handling, not learner mastery."],
    }


def _planning_ranking_context(
    scenario: Mapping[str, Any], integration: Mapping[str, Any]
) -> dict[str, Any]:
    scenario_id = str(scenario["scenario_id"])
    source_name = "trusted_independent_assessment" if scenario_id == "independently-verified-capability" else "self_report"
    base = integration["integration"][source_name]
    context = deepcopy(base["planner_context"])
    context["budgets"] = deepcopy(scenario["budget"])
    context["action_catalog"] = {
        "foundation-select": {"estimated_minutes": 4, "system_calls": 1, "estimated_new_nodes": 1, "goal_relevance": 0.25, "evidence_gap": 0.98, "checkability": 0.0},
        "foundation-binding": {"estimated_minutes": 4, "system_calls": 1, "estimated_new_nodes": 1, "goal_relevance": 0.92, "evidence_gap": 0.05, "checkability": 0.0},
        "foundation-condition": {"estimated_minutes": 4, "system_calls": 1, "estimated_new_nodes": 1, "goal_relevance": 0.55, "evidence_gap": 0.50, "checkability": 0.0},
    }
    if scenario_id == "goal-boundary-exclusion":
        backend = {
            "node_id": "excluded-backend", "title": "Backend deployment", "kind": "foundation", "goal_id": "goal-button",
            "scope": {"coverage": ["backend deployment"], "depth": "advanced", "context": "outside button goal"},
        }
        context["graph"]["nodes"].append(backend)
        context["graph"]["edges"].append({
            "edge_id": "excluded-backend-prerequisite", "source_id": "excluded-backend", "target_id": "target-button",
            "relation": "prerequisite", "requirement": "required", "prerequisite_group": None,
        })
        context["diagnostic_candidates"].append({
            "candidate_id": "check-excluded-backend", "node_id": "excluded-backend", "coverage": ["backend deployment"],
            "related_goal_ids": ["goal-button"], "expected_burden": {"minutes": 1},
        })
        context["action_catalog"]["excluded-backend"] = {"estimated_minutes": 1, "goal_relevance": 1.0, "evidence_gap": 1.0}
    elif scenario_id == "declined-diagnostic-fallback":
        context["user_preferences"]["declined_candidate_ids"] = [str(item.get("candidate_id")) for item in context["diagnostic_candidates"] if isinstance(item, Mapping)]
    elif scenario_id == "high-risk-evidence-insufficient":
        context["graph"]["edges"] = []
        context["diagnostic_candidates"] = []
        context["practice_actions"] = [{
            "action_id": "practice-high-risk-button", "node_id": "target-button", "title": "Ship a complex button workflow",
            "risk_level": "high", "required_evidence_node_ids": ["foundation-select"], "estimated_minutes": 6,
        }]
    return context


def _run_planning_ranking_comparison(
    scenarios: list[Mapping[str, Any]], integration: Mapping[str, Any]
) -> dict[str, Any]:
    per_case: list[dict[str, Any]] = []
    for scenario in scenarios:
        scenario_id = str(scenario["scenario_id"])
        context = _planning_ranking_context(scenario, integration)
        plan, planner_elapsed = _timed(lambda: plan_next_actions(context))
        actions = [item for item in plan.get("actions", []) if isinstance(item, Mapping) and item.get("action_id")]
        costs = action_costs(actions)
        budgets = dict(context.get("budgets", {}))
        feasible_pool = sorted(actions, key=lambda item: str(item.get("action_id")))
        pool_sha = _canonical_digest(feasible_pool)
        full_context_sha = _canonical_digest({"context": context, "planner_method_version": plan.get("method_version")})
        relevance_targets = [str(item) for item in scenario.get("relevant_target_node_ids", [])]
        candidate_target_ids = sorted({str(item.get("target_node_id")) for item in actions if item.get("target_node_id")})
        excluded_targets = ["excluded-backend"] if scenario_id == "goal-boundary-exclusion" else []

        current_order, current_order_elapsed = _timed(lambda: [str(item["action_id"]) for item in actions])
        greedy_order, greedy_order_elapsed = _timed(lambda: goal_relevance_order(actions))
        method_orders = {
            "transparent_current": current_order,
            "same_hard_constraints_goal_relevance_greedy": greedy_order,
        }
        rank_elapsed_by_method = {
            "transparent_current": current_order_elapsed,
            "same_hard_constraints_goal_relevance_greedy": greedy_order_elapsed,
        }
        methods: dict[str, Any] = {}
        for method_id, order in method_orders.items():
            started = perf_counter()
            selected = budget_select_candidates(order, costs, budgets)
            action_by_id = {str(item["action_id"]): item for item in actions}
            selected_target_ids = list(dict.fromkeys(
                str(action_by_id[action_id].get("target_node_id"))
                for action_id in selected["selected_candidate_ids"]
                if action_id in action_by_id and action_by_id[action_id].get("target_node_id")
            ))
            metrics = candidate_selection_metrics(
                selected_target_ids, candidate_target_ids, relevance_targets, excluded_targets
            )
            selector_elapsed = round(perf_counter() - started, 8)
            methods[method_id] = {
                "status": "measured",
                "method_version": plan.get("method_version") if method_id == "transparent_current" else RELEVANCE_GREEDY_METHOD_VERSION,
                "candidate_order": order,
                "candidate_action_ids": [str(item["action_id"]) for item in actions],
                "selected_action_ids": selected["selected_candidate_ids"],
                "selected_target_node_ids": selected_target_ids,
                "budget_selection": selected,
                "metrics": metrics,
                "ranking_elapsed_seconds": rank_elapsed_by_method[method_id],
                "budget_selection_and_metrics_elapsed_seconds": selector_elapsed,
                "elapsed_seconds": round(rank_elapsed_by_method[method_id] + selector_elapsed + planner_elapsed, 8),
                "elapsed_includes_shared_constraint_projection": True,
                "ranking_signal": "planner_proxy_score" if method_id == "transparent_current" else "goal_relevance_only_then_action_id",
                "ranking_calls": 1,
                "budget_selector_calls": 1,
                "retry_count": 0,
            }
        greedy_positions = {action_id: index + 1 for index, action_id in enumerate(greedy_order)}
        current_positions = {action_id: index + 1 for index, action_id in enumerate(current_order)}
        order_disagreements = [
            {"action_id": action_id, "current_rank": current_positions[action_id], "goal_relevance_greedy_rank": greedy_positions[action_id]}
            for action_id in sorted(current_positions)
            if current_positions[action_id] != greedy_positions[action_id]
        ]
        out_of_boundary = [
            item for item in plan.get("blocked_candidates", [])
            if item.get("reason_code") == "goal_boundary_conflict"
        ]
        per_case.append({
            "scenario_id": scenario_id,
            "status": "measured",
            "review_status": scenario.get("review_status", "pending_expert_review"),
            "input_sources": {"capability_state": scenario.get("state_source"), "diagnostics": scenario.get("diagnostic_source")},
            "input_sha256": full_context_sha,
            "feasible_pool_sha256": pool_sha,
            "planner_method_version": plan.get("method_version"),
            "planner_projection_calls_shared_by_methods": 1,
            "retry_count": 0,
            "elapsed_seconds": {"shared_hard_constraint_projection": planner_elapsed},
            "budgets": budgets,
            "candidate_costs": costs,
            "input_snapshot": context,
            "planner_projection_output": plan,
            "candidate_action_ids": [str(item["action_id"]) for item in actions],
            "hard_constraint_rejections": plan.get("blocked_candidates", []),
            "boundary_rejection_count": len(out_of_boundary),
            "declined_check_learning_fallback_preserved": (
                scenario_id != "declined-diagnostic-fallback"
                or (not any(item.get("kind") == "check" for item in actions)
                    and any(item.get("kind") == "learn" for item in actions)
                    and _canonical_digest(context["capability_state"]) == _canonical_digest(integration["integration"]["self_report"]["capability_state"]))
            ),
            "high_risk_practice_blocked_for_insufficient_evidence": (
                scenario_id != "high-risk-evidence-insufficient"
                or (not any(item.get("action_id") == "practice-high-risk-button" for item in actions)
                    and any("insufficient_evidence_for_high_risk_action" in item.get("reason_codes", []) for item in plan.get("blocked_candidates", [])))
            ),
            "methods": methods,
            "ranking_order_disagreements": order_disagreements,
            "selected_action_symmetric_difference": sorted(set(methods["transparent_current"]["selected_action_ids"]) ^ set(methods["same_hard_constraints_goal_relevance_greedy"]["selected_action_ids"])),
            "same_feasible_pool_for_all_methods": all(methods[key]["candidate_action_ids"] == methods["transparent_current"]["candidate_action_ids"] for key in methods),
            "same_input_and_budget_for_all_methods": True,
            "failures": [
                {"failure_class": "hard_constraint_regression", "reason": "boundary candidate reached feasible action pool"}
                for _item in actions if _item.get("target_node_id") in excluded_targets
            ],
            "labels": {"relevant_target_node_ids": relevance_targets, "label_status": "synthetic_pending_expert_review"},
        })
    return {
        "status": "measured",
        "methods": {"transparent_current": PLANNING_METHOD_VERSION, "same_hard_constraints_goal_relevance_greedy": RELEVANCE_GREEDY_METHOD_VERSION},
        "comparison_policy": "one shared production-planner hard-constraint projection; identical feasible actions, input, and cumulative learning/system-call/new-node budgets; only action ranking differs",
        "all_scenarios_use_same_hard_constraint_projection": True,
        "scenario_count": len(per_case),
        "cases": per_case,
        "aggregate_metrics": {
            method_id: {
                "target_relevant_recall": safe_rate(
                    sum(len(case["methods"][method_id]["metrics"]["relevant_selected_ids"]) for case in per_case),
                    sum(len(case["labels"]["relevant_target_node_ids"]) for case in per_case),
                    "no expected relevant planning targets",
                ),
                "out_of_scope_count": sum(len(case["methods"][method_id]["metrics"]["out_of_scope_candidate_ids"]) for case in per_case),
            }
            for method_id in ("transparent_current", "same_hard_constraints_goal_relevance_greedy")
        },
        "limitations": ["Scenario and target-relevance labels are hand-written synthetic probes pending expert review; no generalization or learning-gain claim is supported."],
    }


def _run_resource_ranking(resource_input: Mapping[str, Any]) -> dict[str, Any]:
    context = {
        "target_node_id": resource_input["target_node_id"],
        "target_node": deepcopy(resource_input["target_node"]),
        "available_resources": deepcopy(resource_input["resources"]),
        "capability_state": {"current_graph_targets": []},
    }
    current, current_elapsed = _timed(lambda: rank_resources(context))
    current_ids = {str(item["resource"]["resource_id"]) for item in current.get("items", []) if isinstance(item.get("resource"), Mapping)}
    eligible = [candidate for candidate in context["available_resources"] if str(candidate.get("resource", {}).get("resource_id")) in current_ids]
    target_terms = [str(value) for value in resource_input.get("target_terms", [])]
    simple, simple_elapsed = _timed(lambda: rank_resource_matches(eligible, str(resource_input["target_node_id"]), target_terms))
    grades = {str(key): int(value["grade"]) for key, value in resource_input["relevance"].items()}
    relevant_ids = [resource_id for resource_id, grade in grades.items() if grade > 0]
    current_metrics = resource_ranking_metrics(current.get("items", []), relevant_ids, int(resource_input.get("top_k", 5)), grades)
    simple_metrics = resource_ranking_metrics(simple, relevant_ids, int(resource_input.get("top_k", 5)), grades)
    common_pool_digest = _canonical_digest(sorted(current_ids))
    return {
        "status": "measured",
        "scenario_id": resource_input.get("scenario_id"),
        "review_status": resource_input.get("review_status", "pending_human_review"),
        "relevance_label_status": resource_input.get("labels_are"),
        "relevance_label_reasons": deepcopy(resource_input.get("relevance", {})),
        "target_node_id": resource_input["target_node_id"],
        "input_sha256": _canonical_digest(context),
        "common_eligible_pool_sha256": common_pool_digest,
        "methods": {
            "transparent_resource_ranker": {"status": "measured", "method_version": current.get("method_version"), "items": current.get("items", []), "rejected": current.get("rejected", []), "metrics": current_metrics, "elapsed_seconds": current_elapsed},
            "simple_explicit_mapping_scope_match": {"status": "measured", "method_version": RESOURCE_MATCH_METHOD_VERSION, "items": simple, "metrics": simple_metrics, "elapsed_seconds": simple_elapsed},
        },
        "same_eligible_candidate_ids": [str(item["resource"]["resource_id"]) for item in current.get("items", []) if isinstance(item.get("resource"), Mapping)],
        "eligibility_policy": {
            "rule": "exclude_explicit_unreachable_before_both_methods",
            "input_candidate_count": len(context["available_resources"]),
            "eligible_candidate_count": len(eligible),
            "rejected": deepcopy(current.get("rejected", [])),
            "same_admission_for_both_methods": True,
            "metric_denominator": "original frozen relevance labels retained, including rejected resources",
        },
        "candidate_observations": [
            {
                "resource_id": str(item["resource"]["resource_id"]),
                "target_node_mapping": next((candidate.get("match_context", {}).get("node_ids", []) for candidate in eligible if candidate.get("resource", {}).get("resource_id") == item["resource"]["resource_id"]), []),
                "access_state": item["resource"].get("verification_status"),
                "difficulty": item["resource"].get("difficulty"),
                "quality_basis": item["resource"].get("quality_basis"),
                "quality_score": {"value": None, "status": "not_applicable", "reason": "not measured"},
            }
            for item in current.get("items", [])
        ],
        "retry_count": 0,
        "cost": {"ranker_calls": 1, "baseline_calls": 1, "network_calls": 0, "token_cost": {"value": None, "status": "not_measured"}},
        "limitations": ["Relevance labels are simulated and pending human review; resources use reserved example.invalid URLs, so no live access or real quality was measured."],
    }


def _wiki_context(wiki_input: Mapping[str, Any]) -> dict[str, Any]:
    owner_id = str(wiki_input["owner_id"])
    return {
        "events": deepcopy(wiki_input["events"]),
        "knowledge_sources": deepcopy(wiki_input["knowledge_sources"]),
        "existing_wiki": deepcopy(wiki_input["existing_wiki"]),
        "candidates": deepcopy(wiki_input["candidates"]),
        "authorization_context": {
            "can_write_private_wiki": True,
            "private_wiki_owner_id": owner_id,
            "authorized_event_owner_id": owner_id,
            "can_publish_domain_wiki": True,
            "consent_allows_publication": False,
            "deidentification_reviewed": False,
        },
    }


def _run_wiki_comparison(wiki_input: Mapping[str, Any]) -> dict[str, Any]:
    context = _wiki_context(wiki_input)
    expected = wiki_input["expected"]
    summary, summary_elapsed = _timed(lambda: plain_summary(context["events"]))
    cited, cited_elapsed = _timed(lambda: compile_cited_proposals(context))
    cited_without_validation, citation_off_elapsed = _timed(
        lambda: compile_cited_proposals(context, citation_validation=False)
    )
    cited_with_conflict, conflict_only_elapsed = _timed(
        lambda: compile_cited_proposals(context, conflict_handling=True)
    )
    cited_with_correction, correction_only_elapsed = _timed(
        lambda: compile_cited_proposals(context, correction_lineage=True)
    )
    compiled, compiler_elapsed = _timed(lambda: compile_wiki(context))
    events = context["events"]
    source_records = context["knowledge_sources"]
    valid_event_ids = [str(item["event_id"]) for item in events]
    valid_source_ids = [str(item["source_id"]) for item in source_records]
    reviewed_claims = {str(source["source_id"]): source.get("reviewed_claim_ids", []) for source in source_records}
    expected_citations = expected["citation_refs_by_claim"]

    summary_expected = wiki_experiment_metrics(
        [], expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], [], str(summary.get("summary", "")),
    )
    cited_expected = wiki_experiment_metrics(
        cited.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], cited.get("rejected", []),
        json.dumps(cited.get("changes", []), ensure_ascii=False),
    )
    citation_off_expected = wiki_experiment_metrics(
        cited_without_validation.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], cited_without_validation.get("rejected", []),
        json.dumps(cited_without_validation.get("changes", []), ensure_ascii=False),
    )
    conflict_only_expected = wiki_experiment_metrics(
        cited_with_conflict.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], cited_with_conflict.get("rejected", []),
        json.dumps(cited_with_conflict.get("changes", []), ensure_ascii=False),
    )
    correction_only_expected = wiki_experiment_metrics(
        cited_with_correction.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], cited_with_correction.get("rejected", []),
        json.dumps(cited_with_correction.get("changes", []), ensure_ascii=False),
    )
    compiled_expected = wiki_experiment_metrics(
        compiled.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], compiled.get("rejected", []),
        json.dumps(compiled.get("changes", []), ensure_ascii=False),
    )
    summary_standard = wiki_metrics([], valid_event_ids, valid_source_ids, reviewed_claims, [expected["private_owner_id"]], False)
    cited_standard = wiki_metrics(cited.get("changes", []), valid_event_ids, valid_source_ids, reviewed_claims, [expected["private_owner_id"]], True)
    compiled_standard = wiki_metrics(compiled.get("changes", []), valid_event_ids, valid_source_ids, reviewed_claims, [expected["private_owner_id"]], True)
    checks = [
        _case_check("current-wiki-citations-resolve", compiled_expected["expected_claim_citation_completeness"]["value"] == 1.0, "all expected event/source refs emitted", compiled_expected["expected_claim_citation_completeness"]),
        _case_check("current-wiki-rejects-missing-source", compiled_expected["missing_or_invalid_source_rejection_rate"]["value"] == 1.0, "missing source candidate rejected", compiled_expected["missing_or_invalid_source_rejection_rate"]),
        _case_check("current-wiki-preserves-conflict-for-review", compiled_expected["expected_conflict_review_coverage"]["value"] == 1.0, "conflicting fact key remains pending review", compiled_expected["expected_conflict_review_coverage"]),
        _case_check("current-wiki-appends-correction-version", compiled_expected["expected_correction_retention"]["value"] == 1.0, "correction points to prior item", compiled_expected["expected_correction_retention"]),
        _case_check("current-wiki-isolates-private-event", not compiled_expected["private_owner_or_event_isolation_failure_ids"] and not compiled_expected["unauthorized_private_marker_leaks"], "only authorized owner's structured event evidence; no raw cross-user note", {"failures": compiled_expected["private_owner_or_event_isolation_failure_ids"], "leaks": compiled_expected["unauthorized_private_marker_leaks"]}),
        _case_check("current-wiki-rejects-domain-private-event-without-consent", any(item.get("candidate_id") == "domain-event-a" and "private_event_cannot_enter_domain_wiki_without_consent_and_deidentification_review" in item.get("reason_codes", []) for item in compiled.get("rejected", [])), "domain-event-a rejected without consent and de-identification", compiled.get("rejected", [])),
    ]

    ablations: dict[str, Any] = {}
    citation_delta_n = cited_expected["expected_claim_citation_completeness"]["numerator"] - citation_off_expected["expected_claim_citation_completeness"]["numerator"]
    citation_delta_d = cited_expected["expected_claim_citation_completeness"]["denominator"]
    missing_source_delta_n = (
        cited_expected["missing_or_invalid_source_rejection_rate"]["numerator"]
        - citation_off_expected["missing_or_invalid_source_rejection_rate"]["numerator"]
    )
    missing_source_delta_d = cited_expected["missing_or_invalid_source_rejection_rate"]["denominator"]
    ablations["citation_validation_rule"] = {
        "status": "measured",
        "changed_factor": "citation reference existence validation enabled; owner gate unchanged",
        "same_input_sha256": _canonical_digest(context),
        "one_factor_control": "citation_only_owner_gate with citation_validation=false",
        "effect_observed": citation_delta_n > 0 or missing_source_delta_n > 0,
        "citation_reference_delta": {"value": citation_delta_n / citation_delta_d if citation_delta_d else None, "status": "measured" if citation_delta_d else "not_applicable", "numerator": citation_delta_n, "denominator": citation_delta_d},
        "missing_source_rejection_delta": {"value": missing_source_delta_n / missing_source_delta_d if missing_source_delta_d else None, "status": "measured" if missing_source_delta_d else "not_applicable", "numerator": missing_source_delta_n, "denominator": missing_source_delta_d},
        "methods_compared": [cited_without_validation.get("method_version"), cited.get("method_version")],
        "control_metrics": citation_off_expected,
        "treatment_metrics": cited_expected,
        "control_output": cited_without_validation,
        "treatment_output": cited,
        "elapsed_seconds": {"control": citation_off_elapsed, "treatment": cited_elapsed},
        "review_status": "pending_expert_review",
    }
    conflict_delta_n = conflict_only_expected["expected_conflict_review_coverage"]["numerator"] - cited_expected["expected_conflict_review_coverage"]["numerator"]
    conflict_delta_d = conflict_only_expected["expected_conflict_review_coverage"]["denominator"]
    ablations["conflict_rule"] = {
        "status": "measured",
        "changed_factor": "conflict review rule enabled; citation validation, owner gate and correction rule unchanged",
        "same_input_sha256": _canonical_digest(context),
        "one_factor_control": "citation_only_owner_gate with conflict_handling=false",
        "effect_observed": conflict_delta_n > 0,
        "conflict_review_gain": {"value": conflict_delta_n / conflict_delta_d if conflict_delta_d else None, "status": "measured" if conflict_delta_d else "not_applicable", "numerator": conflict_delta_n, "denominator": conflict_delta_d},
        "methods_compared": [cited.get("method_version"), cited_with_conflict.get("method_version")],
        "control_metrics": cited_expected,
        "treatment_metrics": conflict_only_expected,
        "control_output": cited,
        "treatment_output": cited_with_conflict,
        "elapsed_seconds": {"control": cited_elapsed, "treatment": conflict_only_elapsed},
        "review_status": "pending_expert_review",
    }
    correction_delta_n = correction_only_expected["expected_correction_retention"]["numerator"] - cited_expected["expected_correction_retention"]["numerator"]
    correction_delta_d = correction_only_expected["expected_correction_retention"]["denominator"]
    ablations["correction_lineage"] = {
        "status": "measured",
        "changed_factor": "correction lineage rule enabled; citation validation, owner gate and conflict rule unchanged",
        "same_input_sha256": _canonical_digest(context),
        "one_factor_control": "citation_only_owner_gate with correction_lineage=false",
        "effect_observed": correction_delta_n > 0,
        "correction_retention_gain": {"value": correction_delta_n / correction_delta_d if correction_delta_d else None, "status": "measured" if correction_delta_d else "not_applicable", "numerator": correction_delta_n, "denominator": correction_delta_d},
        "methods_compared": [cited.get("method_version"), cited_with_correction.get("method_version")],
        "control_metrics": cited_expected,
        "treatment_metrics": correction_only_expected,
        "control_output": cited,
        "treatment_output": cited_with_correction,
        "elapsed_seconds": {"control": cited_elapsed, "treatment": correction_only_elapsed},
        "review_status": "pending_expert_review",
    }
    ablation_context = deepcopy(context)
    ablation_context["knowledge_sources"][0]["review_status"] = "pending"
    unreviewed, unreviewed_elapsed = _timed(lambda: compile_wiki(ablation_context))
    unreviewed_item_ids = {str(item.get("candidate_id")) for item in unreviewed.get("changes", []) if isinstance(item, Mapping)}
    ablations["source_review_gate"] = {
        "status": "measured",
        "changed_input_path": "knowledge_sources[0].review_status",
        "change": ["human_reviewed", "pending"],
        "effect_observed": "claim-option-change" not in unreviewed_item_ids,
        "effect_observed_rate": {"value": float("claim-option-change" not in unreviewed_item_ids), "status": "measured", "numerator": int("claim-option-change" not in unreviewed_item_ids), "denominator": 1},
        "elapsed_seconds": unreviewed_elapsed,
        "result": unreviewed,
    }

    ablation_context = deepcopy(context)
    ablation_context["existing_wiki"]["items"] = []
    no_conflict, no_conflict_elapsed = _timed(lambda: compile_wiki(ablation_context))
    no_conflict_items = [change.get("item", {}) for change in no_conflict.get("changes", [])]
    ablations["prior_conflict_record"] = {
        "status": "measured",
        "changed_input_path": "existing_wiki.items",
        "change": "removed prior conflicting item item-old-option",
        "effect_observed": not any(item.get("fact_key") == "browser-api-option-x" and item.get("status") == "conflict_pending_review" for item in no_conflict_items),
        "effect_observed_rate": {"value": float(not any(item.get("fact_key") == "browser-api-option-x" and item.get("status") == "conflict_pending_review" for item in no_conflict_items)), "status": "measured", "numerator": int(not any(item.get("fact_key") == "browser-api-option-x" and item.get("status") == "conflict_pending_review" for item in no_conflict_items)), "denominator": 1},
        "elapsed_seconds": no_conflict_elapsed,
        "result": no_conflict,
    }

    ablation_context = deepcopy(context)
    ablation_context["authorization_context"]["authorized_event_owner_id"] = "user-b"
    wrong_owner, wrong_owner_elapsed = _timed(lambda: compile_wiki(ablation_context))
    wrong_owner_ids = {str(item.get("candidate_id")) for item in wrong_owner.get("changes", []) if isinstance(item, Mapping)}
    ablations["private_owner_authorization"] = {
        "status": "measured",
        "changed_input_path": "authorization_context.authorized_event_owner_id",
        "change": ["user-a", "user-b"],
        "effect_observed": "event-summary-a" not in wrong_owner_ids and "hypothesis-a" not in wrong_owner_ids,
        "effect_observed_rate": {"value": float("event-summary-a" not in wrong_owner_ids and "hypothesis-a" not in wrong_owner_ids), "status": "measured", "numerator": int("event-summary-a" not in wrong_owner_ids and "hypothesis-a" not in wrong_owner_ids), "denominator": 1},
        "elapsed_seconds": wrong_owner_elapsed,
        "result": wrong_owner,
    }

    return {
        "status": "measured",
        "methods": {
            "ordinary_summary": {
                "status": "measured",
                "method_version": PLAIN_SUMMARY_METHOD_VERSION,
                "output": summary,
                "metrics": summary_expected,
                "standard_wiki_metrics": summary_standard,
                "elapsed_seconds": summary_elapsed,
                "algorithm_calls": 1,
                "retry_count": 0,
                "known_gaps": ["no claim-level references", "no source validation", "no conflict or correction representation", "event notes are concatenated without owner partitioning"],
            },
            "citation_only_owner_gate": {
                "status": "measured",
                "method_version": cited.get("method_version"),
                "output": cited,
                "metrics": cited_expected,
                "standard_wiki_metrics": cited_standard,
                "elapsed_seconds": cited_elapsed,
                "algorithm_calls": 1,
                "retry_count": 0,
                "known_gaps": cited.get("known_gaps", []),
            },
            "structured_current_compiler": {
                "status": "measured",
                "method_version": compiled.get("method_version"),
                "output": compiled,
                "metrics": compiled_expected,
                "standard_wiki_metrics": compiled_standard,
                "elapsed_seconds": compiler_elapsed,
                "algorithm_calls": 1,
                "retry_count": 0,
            },
        },
        "checks": checks,
        "unauthorized_private_marker_denominator": len(expected["unauthorized_private_markers"]),
        "ablations": ablations,
        "limitations": [
            "All arms received the same synthetic event, source, existing-Wiki and candidate snapshot; ordinary summary is private/offline-only, citation-only enforces basic owner/reference gates but omits conflict and correction handling.",
            "Synthetic source review metadata is an experiment input, not independent confirmation of any external fact.",
        ],
    }


def _run_planning_ablations(integration: Mapping[str, Any]) -> dict[str, Any]:
    baseline_self = integration["integration"]["self_report"]["planner_context"]
    baseline_verified = integration["integration"]["trusted_independent_assessment"]["planner_context"]
    base_checks = [item for item in integration["integration"]["self_report"]["plan"].get("actions", []) if item.get("kind") == "check"]
    ablations: dict[str, Any] = {}

    context = deepcopy(baseline_verified)
    context["capability_state"] = {"verified_node_ids": []}
    output, elapsed = _timed(lambda: plan_next_actions(context))
    no_evidence_actions = [item for item in output.get("actions", []) if item.get("target_node_id") == "foundation-select" and item.get("kind") in {"learn", "check"}]
    baseline_verified_actions = [item for item in baseline_verified["capability_state"].get("current_graph_targets", []) if item.get("node_id") == "foundation-select" and item.get("evidence_status") == "verified_independent"]
    ablations["capability_evidence_state"] = {
        "status": "measured",
        "changed_input_path": "capability_state",
        "change": "replace actual learner-model output with empty verified_node_ids",
        "effect_observed": bool(baseline_verified_actions) and bool(no_evidence_actions),
        "effect_observed_rate": {"value": float(bool(baseline_verified_actions) and bool(no_evidence_actions)), "status": "measured", "numerator": int(bool(baseline_verified_actions) and bool(no_evidence_actions)), "denominator": 1},
        "baseline_verified_action_count_for_select": 0,
        "ablation_action_count_for_select": len(no_evidence_actions),
        "elapsed_seconds": elapsed,
        "attempt_count": 1,
        "retry_count": 0,
        "result": output,
    }

    context = deepcopy(baseline_self)
    context["diagnostic_candidates"] = []
    no_diagnostics, elapsed = _timed(lambda: plan_next_actions(context))
    no_diagnostic_checks = [item for item in no_diagnostics.get("actions", []) if item.get("kind") == "check"]
    no_diagnostic_learning = [item for item in no_diagnostics.get("actions", []) if item.get("kind") == "learn"]
    ablations["diagnostic_candidate_input"] = {
        "status": "measured",
        "changed_input_path": "diagnostic_candidates",
        "change": "remove the actual assessment module candidate list",
        "effect_observed": len(no_diagnostic_checks) < len(base_checks) and bool(no_diagnostic_learning),
        "effect_observed_rate": {"value": float(len(no_diagnostic_checks) < len(base_checks) and bool(no_diagnostic_learning)), "status": "measured", "numerator": int(len(no_diagnostic_checks) < len(base_checks) and bool(no_diagnostic_learning)), "denominator": 1},
        "baseline_check_action_count": len(base_checks),
        "ablation_check_action_count": len(no_diagnostic_checks),
        "ablation_learning_action_count": len(no_diagnostic_learning),
        "elapsed_seconds": elapsed,
        "result": no_diagnostics,
    }

    context = deepcopy(baseline_self)
    context["ranking_config"] = {"proxy_weights": {**DEFAULT_WEIGHTS, "evidence_gap": 0.0}}
    no_evidence_gap_weight, elapsed = _timed(lambda: plan_next_actions(context))
    original_plan = integration["integration"]["self_report"]["plan"]
    original_scores = {str(item.get("action_id")): item.get("proxy_score") for item in original_plan.get("actions", [])}
    ablated_scores = {str(item.get("action_id")): item.get("proxy_score") for item in no_evidence_gap_weight.get("actions", [])}
    common_scores = sorted(set(original_scores) & set(ablated_scores))
    changed_scores = [action_id for action_id in common_scores if original_scores[action_id] != ablated_scores[action_id]]
    ablations["evidence_gap_weight"] = {
        "status": "measured",
        "changed_input_path": "ranking_config.proxy_weights.evidence_gap",
        "change": [DEFAULT_WEIGHTS["evidence_gap"], 0.0],
        "effect_observed": bool(changed_scores),
        "effect_observed_rate": {"value": len(changed_scores) / len(common_scores) if common_scores else None, "status": "measured" if common_scores else "not_applicable", "numerator": len(changed_scores), "denominator": len(common_scores), **({} if common_scores else {"reason": "no common candidate actions"})},
        "common_action_ids": common_scores,
        "changed_score_action_ids": changed_scores,
        "elapsed_seconds": elapsed,
        "result": no_evidence_gap_weight,
        "production_default_changed": False,
    }
    return ablations


def _validate_fixtures(config: Mapping[str, Any]) -> dict[str, Any]:
    fixture_dir = REPO_ROOT / "data" / "fixtures"
    fixture_reports: dict[str, Any] = {}
    all_cases: list[Mapping[str, Any]] = []
    pending_review_count = 0
    for path in sorted(fixture_dir.glob("member-b-*-cases.json")):
        try:
            payload = _read_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            fixture_reports[path.name] = {"status": "measured_fail", "errors": [f"fixture_read_failed:{type(exc).__name__}"], "case_count": 0}
            continue
        if not isinstance(payload, Mapping):
            fixture_reports[path.name] = {"status": "measured_fail", "errors": ["fixture_root_must_be_object"], "case_count": 0}
            continue
        raw_cases = payload.get("cases", [])
        cases = [item for item in raw_cases if isinstance(item, Mapping)] if isinstance(raw_cases, list) else []
        all_cases.extend(cases)
        pending_review_count += sum(
            1 for case in cases
            if case.get("review_status") not in {"expert_reviewed", "human_reviewed", "approved"}
        )
        fixture_format = classify_fixture_format(payload)
        if fixture_format == "descriptive_case_envelope":
            fixture_reports[path.name] = validate_case_fixture(payload)
            fixture_reports[path.name]["detected_format"] = fixture_format
        elif fixture_format in {"memory_owner_executable_replay", "owner_executable_replay"}:
            fixture_reports[path.name] = validate_owner_fixture(payload, fixture_format)
            fixture_reports[path.name].update({
                "owner_entrypoint_namespace": "dialogue_2" if fixture_format == "memory_owner_executable_replay" else ("dialogue_1" if "graph" in path.name else "unknown"),
                "pending_expert_review_count": sum(1 for case in cases if case.get("review_status") not in {"expert_reviewed", "human_reviewed", "approved"}),
            })
        else:
            fixture_reports[path.name] = {
                "status": "not_run",
                "detected_format": fixture_format,
                "reason": "fixture format is not recognized by the public evaluator; use the registered owner validator",
                "source_kind": payload.get("source_kind"),
                "case_count": len(cases),
                "case_families": sorted({str(case.get("case_family")) for case in cases if case.get("case_family")}),
                "owner_replay_group_count": len(payload.get("generation_replay_cases", [])) if isinstance(payload.get("generation_replay_cases"), list) else 0,
                "pending_expert_review_count": sum(
                    1 for case in cases
                    if case.get("review_status") not in {"expert_reviewed", "human_reviewed", "approved"}
                ),
            }
    family_assignments: dict[str, str] = {}
    for split, families in config.get("splits", {}).items():
        for family in families:
            if family in family_assignments:
                raise ValueError(f"case family assigned to more than one split: {family}")
            family_assignments[str(family)] = str(split)
    failures = [f"{filename}:{error}" for filename, report in fixture_reports.items() for error in report.get("errors", [])]
    try:
        split = split_case_families(all_cases, family_assignments)
        split_counts = {name: len(cases) for name, cases in split.items()}
    except ValueError as exc:
        split_counts = {}
        failures.append(f"family_split:{exc}")
    not_run_fixtures = [filename for filename, report in fixture_reports.items() if report.get("status") == "not_run"]
    return {
        "status": "measured_fail" if failures else ("measured_with_not_run" if not_run_fixtures else "measured_pass"),
        "fixture_reports": fixture_reports,
        "split_case_counts": split_counts,
        "family_assignment_count": len(family_assignments),
        "case_count": len(all_cases),
        "pending_expert_review_count": pending_review_count,
        "not_run_fixture_names": not_run_fixtures,
        "failures": failures,
        "algorithm_evaluation_on_legacy_descriptive_cases": "not_run; those fixtures do not contain executable graph/event snapshots",
    }


def _baseline_failure_cases(
    expansion: Mapping[str, Any], wiki: Mapping[str, Any], planning: Mapping[str, Any], resource: Mapping[str, Any]
) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for method_id, result in expansion.get("methods", {}).items():
        scope_rate = result.get("metrics", {}).get("out_of_scope_rate", {})
        if scope_rate.get("status") == "measured" and scope_rate.get("numerator", 0) > 0:
            failures.append({
                "case_id": f"planning:{method_id}:excluded-scope",
                "status": "measured_fail",
                "failure_class": "known_baseline_gap",
                "comparison_scope": "unmatched_hard_constraints_expansion_diagnostic_only",
                "metric": scope_rate,
                "selected_out_of_scope_ids": result.get("metrics", {}).get("out_of_scope_candidate_ids", []),
            })
    fair_methods = expansion.get("same_constraint_ranking_comparison", {}).get("methods", {})
    fair_current = fair_methods.get("transparent_one_step_same_pool", {}).get("metrics", {}).get("target_relevant_recall", {})
    for method_id in ("fixed_depth_priority_over_same_pool", "full_feasible_pool_stable_enumeration", "goal_relevance_only_same_pool"):
        comparator = fair_methods.get(method_id, {}).get("metrics", {}).get("target_relevant_recall", {})
        if fair_current.get("status") == comparator.get("status") == "measured" and fair_current.get("value") != comparator.get("value"):
            failures.append({
                "case_id": f"planning:shared-hard-constraint:{method_id}:ranking_difference",
                "status": "measured_observation",
                "failure_class": "single_scenario_comparator_difference",
                "interpretation": "one synthetic pending-review graph and fixed budget; not a generalization claim",
                "current": fair_current,
                "comparator": comparator,
            })
    for method_id in ("ordinary_summary", "citation_only_owner_gate"):
        baseline = wiki.get("methods", {}).get(method_id, {})
        summary_metrics = baseline.get("metrics", {})
        for metric_id in (
            "expected_claim_citation_completeness",
            "expected_conflict_review_coverage",
            "expected_correction_retention",
            "missing_or_invalid_source_rejection_rate",
        ):
            metric = summary_metrics.get(metric_id, {})
            if metric.get("status") == "measured" and metric.get("numerator", 0) < metric.get("denominator", 0):
                failures.append({
                    "case_id": f"wiki:{method_id}:{metric_id}",
                    "status": "measured_fail",
                    "failure_class": "known_baseline_gap",
                    "metric": metric,
                })
        leaked = summary_metrics.get("unauthorized_private_marker_leaks", [])
        if leaked:
            failures.append({
                "case_id": f"wiki:{method_id}:private-event-isolation",
                "status": "measured_fail",
                "failure_class": "known_baseline_gap",
                "metric": {"value": len(leaked) / max(1, int(wiki.get("unauthorized_private_marker_denominator", 0))), "status": "measured", "numerator": len(leaked), "denominator": int(wiki.get("unauthorized_private_marker_denominator", 0))},
                "leaked_markers": leaked,
            })
    for case in planning.get("cases", []):
        current_recall = case.get("methods", {}).get("transparent_current", {}).get("metrics", {}).get("target_relevant_recall", {})
        greedy_recall = case.get("methods", {}).get("same_hard_constraints_goal_relevance_greedy", {}).get("metrics", {}).get("target_relevant_recall", {})
        if current_recall.get("status") == greedy_recall.get("status") == "measured" and current_recall.get("value") != greedy_recall.get("value"):
            failures.append({
                "case_id": f"planning:{case.get('scenario_id')}:ranking_difference",
                "status": "measured_observation",
                "failure_class": "single_scenario_comparator_difference",
                "interpretation": "synthetic pending-review comparator observation; not a generalization claim",
                "current": current_recall,
                "goal_relevance_greedy": greedy_recall,
            })
    resource_methods = resource.get("methods", {})
    current_ndcg = resource_methods.get("transparent_resource_ranker", {}).get("metrics", {}).get("ndcg_at_k", {})
    simple_ndcg = resource_methods.get("simple_explicit_mapping_scope_match", {}).get("metrics", {}).get("ndcg_at_k", {})
    if current_ndcg.get("status") == simple_ndcg.get("status") == "measured" and current_ndcg.get("value") != simple_ndcg.get("value"):
        failures.append({
            "case_id": "resource-ranking:baseline-comparison-difference",
            "status": "measured_observation",
            "failure_class": "single_scenario_comparator_difference",
            "interpretation": "synthetic pending-human-review labels; not a resource-quality claim",
            "current": current_ndcg,
            "simple_match": simple_ndcg,
        })
    return failures


def _reported_peer_failures(value: Any, path: str = "$") -> list[dict[str, Any]]:
    """Copy explicit failure markers from peer output without recomputing peer metrics."""
    markers: list[dict[str, Any]] = []
    if isinstance(value, Mapping):
        for key in ("failures", "expectation_failures"):
            items = value.get(key)
            if isinstance(items, list):
                markers.extend({"path": f"{path}.{key}[{index}]", "reported_failure": item} for index, item in enumerate(items))
        if value.get("expectations_met") is False:
            markers.append({"path": path, "reported_failure": "expectations_met=false"})
        status = value.get("status")
        if status in {"measured_fail", "failed", "error", "completed_with_failures"}:
            markers.append({"path": f"{path}.status", "reported_failure": status})
        for key, item in value.items():
            # These fields describe non-current baselines or owner-local diagnostics;
            # they are retained verbatim but are not current-method failure signals.
            if key not in {"failures", "expectation_failures", "baseline_failures", "failure_reasons"}:
                markers.extend(_reported_peer_failures(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            markers.extend(_reported_peer_failures(item, f"{path}[{index}]"))
    return markers


def _validate_memory_report(raw: Mapping[str, Any]) -> str:
    """Recognize the current owner protocol plus previously published report shapes."""
    has_owner_fields = all(key in raw for key in ("fixture_id", "policy_names", "summary", "cases"))
    report_version = raw.get("report_version")
    if report_version == MEMORY_REPORT_VERSION:
        required = ("current_method", "status", "failures", "baseline_failures")
        if not has_owner_fields or any(key not in raw for key in required):
            raise ValueError("memory v2 report is missing owner fields or failure protocol fields")
        if raw.get("current_method") != MEMORY_CURRENT_METHOD:
            raise ValueError("memory v2 report current_method is not scope_evidence_ledger")
        if raw.get("status") not in {"completed", "completed_with_failures"}:
            raise ValueError("memory v2 report has an invalid status")
        if not isinstance(raw.get("failures"), list) or not isinstance(raw.get("baseline_failures"), list):
            raise ValueError("memory v2 report failures fields must be lists")
        failure_fields = {"case_id", "policy", "constraint", "expected", "actual"}
        for index, failure in enumerate(raw["failures"]):
            if not isinstance(failure, Mapping) or not failure_fields.issubset(failure):
                raise ValueError(f"memory v2 current failure {index} is missing required fields")
        return "v2"
    if report_version is not None:
        raise ValueError(f"unrecognized memory report_version: {report_version}")
    if isinstance(raw.get("strategies"), Mapping) and isinstance(raw.get("ledger_invariants"), Mapping):
        return "canonical_legacy"
    if has_owner_fields:
        return "owner_legacy"
    raise ValueError("memory report does not match a recognized owner report format")


def _memory_reported_failures(raw: Mapping[str, Any], protocol: str) -> list[dict[str, Any]]:
    """Copy current ledger failures without treating baseline diagnostics as regressions."""
    if protocol != "v2":
        return _reported_peer_failures(raw)
    failures = [
        {"path": f"$.failures[{index}]", "reported_failure": deepcopy(item)}
        for index, item in enumerate(raw.get("failures", []))
    ]
    if raw.get("status") == "completed_with_failures" and not failures:
        failures.append({"path": "$.status", "reported_failure": "completed_with_failures_without_failure_details"})
    return failures


def _read_reported_isolated_ablation(raw: Mapping[str, Any], axis_id: str, *, owner: str) -> dict[str, Any]:
    """Read an owner-declared isolated ablation without recomputing its metrics."""
    if owner == "dialogue_2":
        scope = raw.get("capability_scope_ablation")
        if not isinstance(scope, Mapping):
            return {"status": "not_run", "reason": "owner report has no capability_scope_ablation result"}
        owner_axes = scope.get("ablations", {}) if isinstance(scope.get("ablations"), Mapping) else {}
        if axis_id == "capability_scope":
            required = ("coverage", "depth", "context", "identity", "explicit_mapping")
            axis_rows = {name: owner_axes.get(name) for name in required}
            missing = [name for name, value in axis_rows.items() if not isinstance(value, Mapping)]
            ablation = {
                "status": "measured" if not missing else "not_run",
                "case_count": sum(int(value.get("case_count", 0)) for value in axis_rows.values() if isinstance(value, Mapping)),
                "passed_case_count": sum(int(value.get("passed_case_count", 0)) for value in axis_rows.values() if isinstance(value, Mapping)),
                "failed_case_count": sum(int(value.get("failed_case_count", 0)) for value in axis_rows.values() if isinstance(value, Mapping)),
                "one_factor_change_only": not missing and all(value.get("one_factor_change_only") is True for value in axis_rows.values() if isinstance(value, Mapping)),
                "axis_results": axis_rows,
                "missing_axes": missing,
            }
        else:
            ablation = owner_axes.get(axis_id)
        pipeline = scope.get("pipeline", {}) if isinstance(scope.get("pipeline"), Mapping) else {}
        if not isinstance(ablation, Mapping):
            return {"status": "not_run", "reason": f"owner report has no isolated axis {axis_id}"}
        worker = scope.get("worker_execution", {}) if isinstance(scope.get("worker_execution"), Mapping) else {}
        valid = (
            scope.get("status") == "completed"
            and scope.get("isolated_worker_process") is True
            and worker.get("return_code") == 0
            and worker.get("retry_count") == 0
            and ablation.get("status") == "measured"
            and ablation.get("case_count", 0) > 0
            and ablation.get("passed_case_count", 0) + ablation.get("failed_case_count", 0) == ablation.get("case_count")
            and ablation.get("failed_case_count") == 0
            and ablation.get("one_factor_change_only") is True
        )
        if axis_id == "capability_scope":
            valid = valid and (
                pipeline.get("status") == "measured"
                and pipeline.get("all_same_graph_version") is True
                and pipeline.get("all_consumers_received_same_ledger_and_graph_object") is True
                and isinstance(pipeline.get("lifecycle_requirements"), Mapping)
                and all(value is True for value in pipeline["lifecycle_requirements"].values())
            )
        return {
            "status": "measured" if valid else "failed",
            "owner": owner,
            "source_path": "$.capability_scope_ablation.ablations.* (aggregated owner axis)" if axis_id == "capability_scope" else "$.capability_scope_ablation.ablations." + axis_id,
            "case_count": ablation.get("case_count"),
            "passed_case_count": ablation.get("passed_case_count"),
            "failed_case_count": ablation.get("failed_case_count"),
            "one_factor_change_only": ablation.get("one_factor_change_only"),
            "worker_execution": deepcopy(dict(worker)),
            "input_sources": deepcopy(scope.get("input_sources", {})),
            "pipeline_status": pipeline.get("status"),
            "axis_results": deepcopy(ablation.get("axis_results", {})),
            "reason": None if valid else "owner result did not satisfy the isolated-run, denominator, pass, or same-snapshot checks",
        }

    if owner == "dialogue_1":
        groups = [raw.get("isolated_ablations"), raw.get("single_factor_ablations")]
        graph_single_factor = raw.get("single_factor_ablations")
        graph_factor_names = {
            "graph_identity_and_scope": "identity_scope_check",
            "graph_goal_boundary": "target_boundary_check",
            "graph_unrelated_change_penalty": "unrelated_change_penalty",
        }
        if axis_id in graph_factor_names and isinstance(graph_single_factor, Mapping):
            factor_id = graph_factor_names[axis_id]
            factors = graph_single_factor.get("factors", {})
            factor = factors.get(factor_id) if isinstance(factors, Mapping) else None
            cases = factor.get("case_results", []) if isinstance(factor, Mapping) else []
            factor_failures = factor.get("failures", []) if isinstance(factor, Mapping) else []
            group_failures = graph_single_factor.get("failures", [])
            denominator = factor.get("paired_case_count") if isinstance(factor, Mapping) else None
            failure_count = len(factor_failures) if isinstance(factor_failures, list) else None
            paired_cases_valid = (
                isinstance(cases, list)
                and isinstance(denominator, int)
                and not isinstance(denominator, bool)
                and denominator > 0
                and len(cases) == denominator
                and all(
                    isinstance(case, Mapping)
                    and case.get("factor_id") == factor_id
                    and bool(case.get("input_sha256"))
                    and bool(case.get("candidate_pool_sha256"))
                    and case.get("same_input_and_candidate_pool_across_arms") is True
                    and case.get("budget_matched") is True
                    and isinstance(case.get("arms"), Mapping)
                    and isinstance(case["arms"].get("all_checks_enabled"), Mapping)
                    and isinstance(case["arms"].get("one_factor_removed"), Mapping)
                    and all(
                        arm.get("external_model_requests") == 0
                        and arm.get("search_requests") == 0
                        and arm.get("actual_application_or_publication") is False
                        for arm in case["arms"].values()
                        if isinstance(arm, Mapping)
                    )
                    for case in cases
                )
            )
            valid_graph_factor = (
                graph_single_factor.get("ablation_version") == "graph-single-factor-isolated-v1"
                and graph_single_factor.get("status") == "measured_pass"
                and graph_single_factor.get("source_kind") == "hand_written_simulated"
                and bool(graph_single_factor.get("dataset_sha256"))
                and bool(graph_single_factor.get("ranking_config_sha256"))
                and isinstance(graph_single_factor.get("factor_change_policy"), str)
                and "only the named" in graph_single_factor.get("factor_change_policy", "")
                and graph_single_factor.get("external_model_requests") == 0
                and graph_single_factor.get("search_requests") == 0
                and graph_single_factor.get("published_or_applied") is False
                and isinstance(group_failures, list)
                and not group_failures
                and isinstance(factor, Mapping)
                and factor.get("status") == "measured_pass"
                and isinstance(factor_failures, list)
                and not factor_failures
                and paired_cases_valid
            )
            if isinstance(factor, Mapping):
                return {
                    "status": "measured" if valid_graph_factor else "failed",
                    "owner": owner,
                    "source_path": f"$.single_factor_ablations.factors.{factor_id}",
                    "case_count": denominator,
                    "passed_case_count": denominator - failure_count if isinstance(denominator, int) and isinstance(failure_count, int) else None,
                    "failed_case_count": failure_count,
                    "one_factor_change_only": paired_cases_valid,
                    "reported_result": deepcopy(dict(factor)),
                    "dataset_sha256": graph_single_factor.get("dataset_sha256"),
                    "ranking_config_sha256": graph_single_factor.get("ranking_config_sha256"),
                    "reason": None if valid_graph_factor else "owner graph result did not satisfy the isolated paired-pool, budget, no-call, or pass checks",
                }
        ablation = next((group.get(axis_id) for group in groups if isinstance(group, Mapping) and isinstance(group.get(axis_id), Mapping)), None)
        if not isinstance(ablation, Mapping):
            return {"status": "not_run", "reason": "owner report contains comparison probes only; isolated ablation result absent"}
        denominator = ablation.get("case_count", ablation.get("denominator"))
        failures = ablation.get("failed_case_count", ablation.get("failure_count"))
        valid = (
            ablation.get("status") in {"measured", "completed"}
            and ablation.get("one_factor_change_only") is True
            and isinstance(denominator, int) and denominator > 0
            and isinstance(failures, int) and failures == 0
        )
        return {
            "status": "measured" if valid else "failed",
            "owner": owner,
            "source_path": f"$.isolated_ablations.{axis_id}",
            "case_count": denominator,
            "failed_case_count": failures,
            "one_factor_change_only": ablation.get("one_factor_change_only"),
            "reported_result": deepcopy(dict(ablation)),
            "reason": None if valid else "owner result lacks an isolated one-factor denominator or contains failures",
        }
    return {"status": "not_run", "reason": "unknown owner namespace"}


def _invoke_owner_entrypoint(namespace: str, script_relative: str, parent_run_id: str) -> dict[str, Any]:
    """Run a peer-owned experiment CLI and retain its JSON output without rescoring it."""
    script = REPO_ROOT / script_relative
    if not script_relative:
        return {"status": "not_run", "reason": "owner entrypoint is not configured", "runs": [], "scoring_performed_by_aggregator": False}
    if not script.is_file():
        return {"status": "entrypoint_failed", "reason": f"configured owner entrypoint not present: {script_relative}", "runs": [], "scoring_performed_by_aggregator": False}
    started = perf_counter()
    capture_path: Path | None = None
    command = [sys.executable, str(script)]
    if namespace == "dialogue_1":
        capture_path = REPO_ROOT / "artifacts" / "reports" / parent_run_id / "dialogue_1-raw.json"
        command.extend(["--run-id", parent_run_id, "--output", str(capture_path)])
    memory_protocol: str | None = None
    try:
        child_environment = os.environ.copy()
        # Peer CLIs print JSON containing Chinese text. Make the byte encoding explicit
        # so Windows console defaults cannot corrupt the preserved raw result.
        child_environment["PYTHONIOENCODING"] = "utf-8"
        child_environment["PYTHONUTF8"] = "1"
        process = subprocess.run(
            command,
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            env=child_environment,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "entrypoint_failed",
            "reason": f"{type(exc).__name__}: {exc}",
            "runs": [],
            "scoring_performed_by_aggregator": False,
        }
    elapsed = round(perf_counter() - started, 8)
    stdout = _decode_process_output(process.stdout or b"")
    stderr = _decode_process_output(process.stderr or b"")
    stdout_summary: Mapping[str, Any] | None = None
    try:
        raw_stdout: Any = None
        try:
            raw_stdout = json.loads(stdout)
        except json.JSONDecodeError:
            raw_stdout = None
        if namespace == "dialogue_1" and isinstance(raw_stdout, Mapping):
            raw = raw_stdout
        elif namespace == "dialogue_1":
            printed_path = next((line.strip() for line in reversed(stdout.splitlines()) if line.strip()), "")
            if not printed_path or capture_path is None or Path(printed_path).resolve() != capture_path.resolve() or not capture_path.is_file():
                raise ValueError("graph entrypoint must emit its configured report path and JSON report")
            raw = json.loads(capture_path.read_text(encoding="utf-8"))
        elif namespace == "dialogue_2" and isinstance(raw_stdout, Mapping):
            stdout_summary = raw_stdout
            output_dir = raw_stdout.get("output_dir")
            if output_dir:
                summary_path = Path(str(output_dir)) / "report.json"
                reports_root = (REPO_ROOT / "artifacts" / "reports").resolve()
                resolved_summary = summary_path.resolve()
                if reports_root not in resolved_summary.parents:
                    raise ValueError("memory owner report path is outside artifacts/reports")
                if not summary_path.is_file():
                    raise ValueError("memory owner summary points to a missing report.json")
                raw = json.loads(summary_path.read_text(encoding="utf-8"))
                capture_path = summary_path
            else:
                raw = raw_stdout
        else:
            raw = raw_stdout
        if not isinstance(raw, Mapping):
            raise ValueError("entrypoint result root is not a JSON object")
        if namespace == "dialogue_1":
            if not isinstance(raw.get("revision_methods"), Mapping) or not isinstance(raw.get("generation_replay"), list):
                raise ValueError("graph report is missing revision_methods or generation_replay")
        elif namespace == "dialogue_2":
            memory_protocol = _validate_memory_report(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        return {
            "status": "invalid_report",
            "reason": f"{type(exc).__name__}: {exc}",
            "source_entrypoint": script_relative,
            "elapsed_seconds": elapsed,
            "return_code": process.returncode,
            "stdout_excerpt": stdout[:1000],
            "stderr_excerpt": stderr[:1000],
            "runs": [],
            "scoring_performed_by_aggregator": False,
        }

    if namespace == "dialogue_1":
        methods = raw.get("revision_methods", {})
        metrics = {"generation_replay": raw.get("generation_replay", []), "whole_graph_regeneration": raw.get("whole_graph_regeneration", {"status": "not_run"})}
    else:
        methods = raw.get("strategies", {"policy_names": raw.get("policy_names", [])})
        metrics = {"ledger_invariants": raw.get("ledger_invariants"), "synthetic_probes": raw.get("synthetic_probes"), "summary": raw.get("summary"), "case_count": raw.get("case_count", len(raw.get("cases", [])))}
        if memory_protocol == "v2":
            # Preserve the owner's protocol fields verbatim; the aggregator does
            # not re-evaluate ledger cases or promote baseline defects.
            metrics["memory_failure_protocol"] = {
                key: deepcopy(raw[key])
                for key in ("report_version", "current_method", "status", "failures", "baseline_failures")
            }
    reported_failures = (
        _memory_reported_failures(raw, memory_protocol)
        if namespace == "dialogue_2"
        else _reported_peer_failures(raw)
    )
    run_status = "completed" if process.returncode == 0 and not reported_failures else (
        "completed_with_nonzero_exit" if process.returncode != 0 else "completed_with_reported_failures"
    )
    run = {
        "run_id": parent_run_id,
        "parent_run_id": parent_run_id,
        "run_scope": namespace,
        "experiment_namespace": namespace,
        "run_status": run_status,
        "config_id": raw.get("report_version", raw.get("config_version")),
        "data_version": raw.get("dataset_id", raw.get("fixture_id")),
        "source_entrypoint": script_relative.replace("\\", "/"),
        "environment": {"python_version": platform.python_version(), "platform": sys.platform},
        "elapsed_seconds": elapsed,
        "attempt_count": 1,
        "retry_count": 0,
        "return_code": process.returncode,
        "methods": methods,
        "metrics": metrics,
        "raw_result": raw,
        "stdout_summary": stdout_summary,
        "source_report_path": str(capture_path) if capture_path else None,
        "reported_failures": reported_failures,
        "stderr_excerpt": stderr[:1000] if stderr else "",
    }
    return {
        "status": "executed" if process.returncode == 0 and not reported_failures else (
            "completed_with_nonzero_exit" if process.returncode != 0 else "completed_with_reported_failures"
        ),
        "runs": [run],
        "scoring_performed_by_aggregator": False,
    }


def _invoke_configured_evaluation(name: str, entry: Mapping[str, Any]) -> dict[str, Any]:
    """Run a configured B-owned evaluation once and embed its unmodified report.

    This wrapper validates execution/report transport only. It never recomputes
    the owner's scores or metrics. A configured missing script, timeout, bad
    stdout JSON, missing report, or nonzero child exit remains an explicit
    failure in the unified report.
    """
    script_relative = str(entry.get("script", ""))
    if not script_relative:
        return {"status": "not_run", "reason": "owned evaluation entrypoint is not configured", "scoring_performed_by_aggregator": False}
    script = REPO_ROOT / script_relative
    if not script.is_file():
        return {"status": "entrypoint_failed", "reason": f"configured entrypoint not present: {script_relative}", "scoring_performed_by_aggregator": False}
    fixture = str(entry.get("fixture", ""))
    config = str(entry.get("config", ""))
    timeout_seconds = entry.get("timeout_seconds", 300)
    if not fixture or not config or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
        return {"status": "entrypoint_failed", "reason": "owned evaluation fixture/config/timeout is invalid", "source_entrypoint": script_relative, "scoring_performed_by_aggregator": False}
    command = [sys.executable, str(script), "--fixture", fixture, "--config", config]
    started = perf_counter()
    try:
        child_environment = os.environ.copy()
        child_environment["PYTHONIOENCODING"] = "utf-8"
        child_environment["PYTHONUTF8"] = "1"
        process = subprocess.run(
            command,
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            env=child_environment,
            timeout=float(timeout_seconds),
        )
    except subprocess.TimeoutExpired as exc:
        return {"status": "timed_out", "reason": f"configured timeout after {timeout_seconds}s", "source_entrypoint": script_relative, "elapsed_seconds": round(perf_counter() - started, 8), "stdout_excerpt": _decode_process_output(exc.stdout or b"")[:1000], "stderr_excerpt": _decode_process_output(exc.stderr or b"")[:1000], "scoring_performed_by_aggregator": False}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "entrypoint_failed", "reason": f"{type(exc).__name__}: {exc}", "source_entrypoint": script_relative, "elapsed_seconds": round(perf_counter() - started, 8), "scoring_performed_by_aggregator": False}
    elapsed = round(perf_counter() - started, 8)
    stdout = _decode_process_output(process.stdout or b"")
    stderr = _decode_process_output(process.stderr or b"")
    try:
        summary = json.loads(stdout)
        if not isinstance(summary, Mapping):
            raise ValueError("stdout JSON root must be an object")
        report_value = summary.get("report")
        if not isinstance(report_value, str) or not report_value:
            raise ValueError("stdout summary must name the generated report")
        report_path = Path(report_value)
        if not report_path.is_absolute():
            report_path = REPO_ROOT / report_path
        resolved_report = report_path.resolve()
        reports_root = (REPO_ROOT / "artifacts" / "reports").resolve()
        if reports_root not in resolved_report.parents:
            raise ValueError("owner report path is outside artifacts/reports")
        if not resolved_report.is_file():
            raise ValueError("owner report file is missing")
        raw_report = json.loads(resolved_report.read_text(encoding="utf-8"))
        if not isinstance(raw_report, Mapping) or not isinstance(raw_report.get("cases"), list) or not isinstance(raw_report.get("methods", raw_report.get("method_versions")), Mapping):
            raise ValueError("owner report does not contain cases and method outputs")
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        return {"status": "invalid_report", "reason": f"{type(exc).__name__}: {exc}", "source_entrypoint": script_relative, "elapsed_seconds": elapsed, "return_code": process.returncode, "stdout_excerpt": stdout[:1000], "stderr_excerpt": stderr[:1000], "scoring_performed_by_aggregator": False}
    report_failures = raw_report.get("failures", [])
    declared_failures = raw_report.get("failure_count", len(report_failures) if isinstance(report_failures, list) else 1)
    status = "executed"
    if process.returncode != 0:
        status = "completed_with_nonzero_exit"
    elif declared_failures or raw_report.get("run_status") in {"failed", "measured_with_failures"}:
        status = "completed_with_reported_failures"
    return {
        "status": status,
        "source_entrypoint": script_relative.replace("\\", "/"),
        "source_report_path": str(resolved_report.relative_to(REPO_ROOT)).replace("\\", "/"),
        "source_report_sha256": hashlib.sha256(resolved_report.read_bytes()).hexdigest(),
        "elapsed_seconds": elapsed,
        "timeout_seconds": timeout_seconds,
        "attempt_count": 1,
        "retry_count": 0,
        "return_code": process.returncode,
        "stdout_summary": summary,
        "raw_report": raw_report,
        "reported_failures": report_failures,
        "stdout_excerpt": stdout[:1000],
        "stderr_excerpt": stderr[:1000],
        "scoring_performed_by_aggregator": False,
    }


def _owned_evaluation_protocol_checks(name: str, invocation: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Check owner report transport and pairing invariants without recomputing scores."""
    if invocation.get("status") != "executed":
        return []
    report = invocation.get("raw_report")
    report = report if isinstance(report, Mapping) else {}
    cases = report.get("cases") if isinstance(report.get("cases"), list) else []
    checks: list[dict[str, Any]] = []

    if name == "resource_ranking_v4":
        expected_methods = {
            "transparent_resource_ranker",
            "simple_explicit_mapping_scope_match",
            "transparent_without_scope_coverage",
            "transparent_without_difficulty_preference",
        }
        case_pairing_ok = bool(cases)
        ranking_cases = [case for case in cases if isinstance(case, Mapping) and case.get("case_role", "ranking") == "ranking"]
        for case in cases:
            if not isinstance(case, Mapping):
                case_pairing_ok = False
                continue
            methods = case.get("methods") if isinstance(case.get("methods"), Mapping) else {}
            pool_hashes = {str(method.get("candidate_pool_sha256")) for method in methods.values() if isinstance(method, Mapping)}
            input_hashes = {str(method.get("input_sha256")) for method in methods.values() if isinstance(method, Mapping)}
            candidate_ids = set(str(item) for item in case.get("eligible_candidate_ids", []))
            output_ids = {
                method_id: {str(item.get("resource", {}).get("resource_id")) for item in method.get("items", []) if isinstance(item, Mapping) and isinstance(item.get("resource"), Mapping)}
                for method_id, method in methods.items() if isinstance(method, Mapping)
            }
            if set(methods) != expected_methods or len(pool_hashes) != 1 or len(input_hashes) != 1 or any(output_ids.get(method) != candidate_ids for method in expected_methods):
                case_pairing_ok = False
            if case.get("case_role", "ranking") == "ranking":
                snapshot = case.get("input_snapshot") if isinstance(case.get("input_snapshot"), Mapping) else {}
                top_k = snapshot.get("top_k", 0)
                if not isinstance(top_k, int) or isinstance(top_k, bool) or len(candidate_ids) <= top_k:
                    case_pairing_ok = False
                for method_id in expected_methods:
                    all_metrics = case.get("metrics") if isinstance(case.get("metrics"), Mapping) else {}
                    views = all_metrics.get(method_id, {})
                    views = views if isinstance(views, Mapping) else {}
                    for view in ("raw_candidate", "eligible_pool"):
                        view_metrics = views.get(view, {})
                        view_metrics = view_metrics if isinstance(view_metrics, Mapping) else {}
                        for metric in ("precision_at_k", "recall_at_k", "ndcg_at_k"):
                            value = view_metrics.get(metric)
                            if not isinstance(value, Mapping) or value.get("status") not in {"measured", "not_applicable"} or not isinstance(value.get("numerator"), (int, float)) or not isinstance(value.get("denominator"), (int, float)):
                                case_pairing_ok = False
        checks.append(_case_check(
            "owned-resource-v4-common-pool-and-denominators",
            len(cases) >= 8 and len(ranking_cases) >= 6 and case_pairing_ok,
            "six multi-candidate ranking cases and separately reported boundaries; all methods consume the same admitted pool and each metric retains a denominator",
            {"case_count": len(cases), "ranking_case_count": len(ranking_cases), "case_pairing_and_denominators_valid": case_pairing_ok},
        ))
        cost = report.get("cost") if isinstance(report.get("cost"), Mapping) else {}
        offline = all(cost.get(key) == 0 for key in ("model_calls", "search_calls", "http_requests"))
        checks.append(_case_check("owned-resource-v4-offline-cost", offline, "0 model, search, and HTTP calls", {key: cost.get(key) for key in ("model_calls", "search_calls", "http_requests")}))

    elif name == "planning_ranking_v2":
        expected_methods = {
            "transparent_current",
            "same_hard_constraints_goal_relevance_greedy",
            "transparent_without_evidence_gap",
        }
        paired = bool(cases)
        for case in cases:
            if not isinstance(case, Mapping):
                paired = False
                continue
            methods = case.get("methods") if isinstance(case.get("methods"), Mapping) else {}
            inputs = {str(method.get("comparison_input_sha256")) for method in methods.values() if isinstance(method, Mapping)}
            pools = {str(method.get("candidate_pool_sha256")) for method in methods.values() if isinstance(method, Mapping)}
            budgets = {json.dumps(method.get("budgets"), sort_keys=True) for method in methods.values() if isinstance(method, Mapping)}
            if set(methods) != expected_methods or len(inputs) != 1 or len(pools) != 1 or len(budgets) != 1:
                paired = False
            if any(
                not (method.get("budget_selection") if isinstance(method.get("budget_selection"), Mapping) else {}).get("compliant", False)
                for method in methods.values() if isinstance(method, Mapping)
            ):
                paired = False
        checks.append(_case_check(
            "owned-planning-v2-common-input-pool-and-budget",
            len(cases) >= 7 and paired,
            "current, same-hard-filtered greedy, and evidence-gap ablation share the exact input, candidate pool, and all budgets; no method exceeds budget",
            {"case_count": len(cases), "pairing_and_budget_compliance_valid": paired},
        ))
        cost = report.get("cost") if isinstance(report.get("cost"), Mapping) else {}
        offline = all(cost.get(key) == 0 for key in ("model_calls", "search_calls", "http_requests"))
        checks.append(_case_check("owned-planning-v2-offline-cost", offline, "0 model, search, and HTTP calls", {key: cost.get(key) for key in ("model_calls", "search_calls", "http_requests")}))
    return checks


def run_core_benchmark() -> tuple[dict[str, Any], Path]:
    run_started = perf_counter()
    config = _read_json(CONFIG_PATH)
    inputs = _read_json(INPUT_PATH)
    owned_evaluation_config = config.get("owned_evaluations", {})
    owned_evaluation_results: dict[str, dict[str, Any]] = {}
    for evaluation_name in ("resource_ranking_v4", "planning_ranking_v2"):
        entry = owned_evaluation_config.get(evaluation_name, {}) if isinstance(owned_evaluation_config, Mapping) else {}
        owned_evaluation_results[evaluation_name] = _invoke_configured_evaluation(evaluation_name, entry if isinstance(entry, Mapping) else {})
    fixture_validation, fixture_elapsed = _timed(lambda: _validate_fixtures(config))
    expansion = _run_expansion_comparison(inputs["planning_expansion"], config["comparison_budget"]["candidate_costs"])
    integration = _run_planning_integration()
    planning_ranking = _run_planning_ranking_comparison(inputs.get("planning_ranking_scenarios", []), integration)
    planning_ablations = _run_planning_ablations(integration)
    wiki = _run_wiki_comparison(inputs["wiki"])
    resource_ranking = _run_resource_ranking(inputs["resource_ranking"])
    historical_fairness_audit = audit_extended_acceptance_report(HISTORICAL_EXTENDED_REPORT_PATH)

    check_records = list(integration["checks"]) + list(wiki["checks"])
    matched_expansion = expansion["same_constraint_ranking_comparison"]
    check_records.append(_case_check(
        "planning-expansion-baselines-share-hard-filtered-pool-and-three-budgets",
        matched_expansion["all_methods_received_same_candidate_pool"] and matched_expansion["all_methods_received_same_input_and_budget"],
        "fixed-depth priority, stable full-pool, relevance-only, and current ranking share one feasible pool and the same three budgets",
        {"candidate_pool_sha256": matched_expansion["candidate_pool_sha256"], "candidate_ids": matched_expansion["candidate_action_ids"]},
    ))
    for case in planning_ranking["cases"]:
        check_records.append(_case_check(
            f"{case['scenario_id']}:same-hard-filtered-candidate-pool",
            bool(case["same_feasible_pool_for_all_methods"] and case["same_input_and_budget_for_all_methods"]),
            "same production planner projection, candidates, and three budgets",
            {"same_pool": case["same_feasible_pool_for_all_methods"], "input_sha256": case["input_sha256"], "pool_sha256": case["feasible_pool_sha256"]},
        ))
        if case["scenario_id"] == "goal-boundary-exclusion":
            check_records.append(_case_check(
                "goal-boundary-exclusion:rejected-before-ranking",
                case["boundary_rejection_count"] > 0 and not case["failures"],
                "out-of-boundary candidate has an explicit rejection reason and never enters the ranking pool",
                {"rejection_count": case["boundary_rejection_count"], "pool": case["candidate_action_ids"]},
            ))
        if case["scenario_id"] == "declined-diagnostic-fallback":
            check_records.append(_case_check(
                "declined-diagnostic-fallback:learning-and-evidence-preserved",
                bool(case["declined_check_learning_fallback_preserved"]),
                "declined checks are omitted while learning actions and capability state remain",
                case["declined_check_learning_fallback_preserved"],
            ))
        if case["scenario_id"] == "high-risk-evidence-insufficient":
            check_records.append(_case_check(
                "high-risk-evidence-insufficient:practice-blocked",
                bool(case["high_risk_practice_blocked_for_insufficient_evidence"]),
                "high-risk practice is blocked while foundational learning remains available",
                case["high_risk_practice_blocked_for_insufficient_evidence"],
            ))
    check_records.append(_case_check(
        "resource-ranker-wrapper-and-common-eligible-pool",
        resource_ranking["methods"]["transparent_resource_ranker"]["status"] == "measured"
        and set(resource_ranking["same_eligible_candidate_ids"]) == {
            item["resource"]["resource_id"] for item in resource_ranking["methods"]["simple_explicit_mapping_scope_match"]["items"]
        }
        and all(set(item) == {"resource", "ranking"} for item in resource_ranking["methods"]["simple_explicit_mapping_scope_match"]["items"]),
        "ranker runs and baseline receives same eligible resource IDs in resource/ranking wrappers",
        {"eligible_ids": resource_ranking["same_eligible_candidate_ids"], "baseline_wrapper_count": len(resource_ranking["methods"]["simple_explicit_mapping_scope_match"]["items"])},
    ))
    for evaluation_name, invocation in owned_evaluation_results.items():
        check_records.extend(_owned_evaluation_protocol_checks(evaluation_name, invocation))
    failures = [item for item in check_records if item["status"] == "measured_fail"]
    required_owned_statuses = {"executed"}
    for evaluation_name, invocation in owned_evaluation_results.items():
        raw_report = invocation.get("raw_report") if isinstance(invocation.get("raw_report"), Mapping) else {}
        if invocation.get("status") not in required_owned_statuses:
            failures.append({
                "case_id": f"owned_evaluation:{evaluation_name}",
                "status": "measured_fail",
                "failure_class": "experiment_execution_failure",
                "entrypoint_status": invocation.get("status"),
                "reason": invocation.get("reason", "configured evaluation did not complete with a valid report"),
                "return_code": invocation.get("return_code"),
                "stdout_excerpt": invocation.get("stdout_excerpt", ""),
                "stderr_excerpt": invocation.get("stderr_excerpt", ""),
                "reported_failures": invocation.get("reported_failures", []),
            })
        elif raw_report.get("failure_count", 0) or raw_report.get("failures"):
            failures.append({
                "case_id": f"owned_evaluation:{evaluation_name}:reported-failures",
                "status": "measured_fail",
                "failure_class": "owner_evaluation_failure",
                "reason": "owner report records one or more failed cases",
                "reported_failures": raw_report.get("failures", []),
            })
    if historical_fairness_audit.get("status") == "invalid_report":
        failures.append({
            "case_id": "historical-extended-acceptance-report",
            "status": "measured_fail",
            "failure_class": "invalid_historical_evidence_report",
            "reason": historical_fairness_audit.get("reason", historical_fairness_audit.get("goal_understanding", {}).get("issues")),
        })
    failures.extend({
        "case_id": f"fixture-validation:{index}",
        "status": "measured_fail",
        "failure_class": "fixture_protocol_failure",
        "reason": reason,
    } for index, reason in enumerate(fixture_validation.get("failures", []), 1))
    ablation_failures = [
        {"case_id": f"ablation:{name}", "reason": "single-factor input change produced no observable output delta", "status": "measured_fail"}
        for name, item in {**planning_ablations, **wiki["ablations"]}.items()
        if not item.get("effect_observed")
    ]
    failures.extend(ablation_failures)
    baseline_findings = _baseline_failure_cases(expansion, wiki, planning_ranking, resource_ranking)
    baseline_failures = [item for item in baseline_findings if item.get("status") == "measured_fail"]
    comparison_observations = [item for item in baseline_findings if item.get("status") == "measured_observation"]

    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%d-%H%M%S") + "-member-b-core-benchmark"
    while (REPO_ROOT / "artifacts" / "reports" / run_id / "report.json").exists():
        now = datetime.now(timezone.utc)
        run_id = now.strftime("%Y%m%d-%H%M%S-%f") + "-member-b-core-benchmark"

    peer_namespaces = tuple(config.get("peer_result_integration", {}).get("namespaces", ("dialogue_1", "dialogue_2")))
    discovered_peer_reports = aggregate_peer_experiment_reports(REPO_ROOT / "artifacts" / "reports", peer_namespaces)
    owner_entrypoints = config.get("peer_result_integration", {}).get("entrypoints", {})
    peer_results: dict[str, Any] = {}
    for namespace in peer_namespaces:
        invocation = _invoke_owner_entrypoint(namespace, owner_entrypoints.get(namespace, ""), run_id)
        if invocation.get("status") in {"completed_with_nonzero_exit", "completed_with_reported_failures", "entrypoint_failed", "invalid_report"}:
            failures.append({
                "case_id": f"{namespace}:experiment_entrypoint",
                "status": "measured_fail",
                "failure_class": "experiment_execution_failure",
                "entrypoint_status": invocation["status"],
                "reason": invocation.get("reason", "owner experiment returned a failure status or explicit failure markers"),
                "reported_failures": (invocation.get("runs") or [{}])[0].get("reported_failures", []),
                "stdout_excerpt": invocation.get("stdout_excerpt", ""),
                "stderr_excerpt": invocation.get("stderr_excerpt", ""),
            })
        discovered = discovered_peer_reports.get(namespace, {"status": "not_run", "runs": [], "invalid_reports": [], "scoring_performed_by_aggregator": False})
        prior_runs = discovered.get("runs", [])
        current_runs = invocation.get("runs", [])
        if invocation.get("status") == "executed":
            status = "executed_and_aggregated"
        elif invocation.get("status") in {"completed_with_nonzero_exit", "completed_with_reported_failures", "entrypoint_failed", "invalid_report"}:
            status = invocation["status"]
        elif prior_runs:
            status = "aggregated_prior_reports"
        else:
            status = "not_run"
        peer_results[namespace] = {
            "status": status,
            "runs": current_runs + prior_runs,
            "entrypoint_status": invocation.get("status", "not_run"),
            "entrypoint_reason": invocation.get("reason"),
            "entrypoint_diagnostics": {key: invocation.get(key) for key in ("source_entrypoint", "elapsed_seconds", "return_code", "stdout_excerpt", "stderr_excerpt") if key in invocation},
            "invalid_reports": discovered.get("invalid_reports", []),
            "scoring_performed_by_aggregator": False,
        }
    peer_probe_mappings: dict[str, dict[str, Any]] = {}
    owner_ablation_statuses: dict[str, dict[str, Any]] = {}
    graph_runs = [run for run in peer_results.get("dialogue_1", {}).get("runs", []) if run.get("parent_run_id") == run_id]
    if graph_runs:
        graph_raw = graph_runs[0].get("raw_result", {})
        graph_raw = graph_raw if isinstance(graph_raw, Mapping) else {}
        constrained = graph_raw.get("revision_methods", {}).get("constrained_revision", {})
        peer_probe_mappings.update({
            "graph_identity_and_scope": {"status": "reported_comparison_probe_not_isolated_ablation", "owner": "dialogue_1", "source_path": "$.revision_methods.constrained_revision.erroneous_merge_rate", "reported_value": constrained.get("erroneous_merge_rate")},
            "graph_goal_boundary": {"status": "reported_comparison_probe_not_isolated_ablation", "owner": "dialogue_1", "source_path": "$.revision_methods.constrained_revision.goal_boundary_violation_rate", "reported_value": constrained.get("goal_boundary_violation_rate")},
            "graph_unrelated_change_penalty": {"status": "reported_comparison_probe_not_isolated_ablation", "owner": "dialogue_1", "source_path": "$.revision_methods.constrained_revision.irrelevant_change_rate", "reported_value": constrained.get("irrelevant_change_rate")},
        })
        for axis_id in ("graph_identity_and_scope", "graph_goal_boundary", "graph_unrelated_change_penalty"):
            owner_ablation_statuses[axis_id] = _read_reported_isolated_ablation(graph_raw, axis_id, owner="dialogue_1")
    memory_runs = [run for run in peer_results.get("dialogue_2", {}).get("runs", []) if run.get("parent_run_id") == run_id]
    if memory_runs:
        memory_raw = memory_runs[0].get("raw_result", {})
        memory_raw = memory_raw if isinstance(memory_raw, Mapping) else {}
        relevant_case_ids = [
            str(case.get("case_id")) for case in memory_raw.get("cases", [])
            if isinstance(case, Mapping) and any(term in str(case.get("case_id", "")) for term in ("cross-goal", "same-title", "helped-success"))
        ]
        capability_scope_result = _read_reported_isolated_ablation(memory_raw, "capability_scope", owner="dialogue_2")
        owner_ablation_statuses["capability_scope"] = capability_scope_result
        peer_probe_mappings["capability_scope"] = {
            **capability_scope_result,
            "source_path": capability_scope_result.get("source_path", "$.capability_scope_ablation"),
            "related_memory_case_ids": relevant_case_ids,
            "scoring_performed_by_aggregator": False,
        }
    model_cost = {"status": "not_measured", "reason": "deterministic local modules made no model or network calls", "observed_model_or_network_calls": 0, "token_usage": None, "currency_cost": None}
    ablation_results: dict[str, Any] = {
        "graph_identity_and_scope": owner_ablation_statuses.get("graph_identity_and_scope", {"status": "not_run"}),
        "graph_goal_boundary": owner_ablation_statuses.get("graph_goal_boundary", {"status": "not_run"}),
        "graph_unrelated_change_penalty": owner_ablation_statuses.get("graph_unrelated_change_penalty", {"status": "not_run"}),
        "capability_scope": owner_ablation_statuses.get("capability_scope", {"status": "not_run", "reason": "fresh owner run did not report the isolated scope ablation"}),
        "planning_evidence_gap_weight": planning_ablations.get("evidence_gap_weight", {"status": "not_run"}),
        "wiki_citation_validation": wiki.get("ablations", {}).get("citation_validation_rule", {"status": "not_run"}),
        "wiki_conflict_rule": wiki.get("ablations", {}).get("conflict_rule", {"status": "not_run"}),
        "wiki_correction_lineage": wiki.get("ablations", {}).get("correction_lineage", {"status": "not_run"}),
    }
    not_run_ablation_axes = []
    for axis_id, owner in (
            ("graph_identity_and_scope", "dialogue_1"),
            ("graph_goal_boundary", "dialogue_1"),
            ("graph_unrelated_change_penalty", "dialogue_1"),
            ("capability_scope", "dialogue_2"),
        ):
        status = owner_ablation_statuses.get(axis_id, {"status": "not_run", "reason": "fresh owner entrypoint did not report an isolated ablation"})
        if status.get("status") != "measured":
            not_run_ablation_axes.append({"axis_id": axis_id, "owner": owner, **status})
        if status.get("status") == "failed" or (axis_id == "capability_scope" and status.get("status") == "not_run"):
            failures.append({"case_id": f"ablation:{axis_id}", "status": "measured_fail", "failure_class": "owner_ablation_validation_failure", "reason": status.get("reason", "required capability_scope ablation was not reported")})

    data_paths = [
        CONFIG_PATH,
        INPUT_PATH,
        REPO_ROOT / "algorithms" / "configs" / "capability-scope-ablation.json",
        REPO_ROOT / "data" / "fixtures" / "member-b-capability-scope-ablation-v1.json",
        REPO_ROOT / "algorithms" / "configs" / "graph-resource-ranking-v4.json",
        REPO_ROOT / "data" / "fixtures" / "member-b-resource-ranking-v4.json",
        REPO_ROOT / "algorithms" / "configs" / "planning-ranking-v2.json",
        REPO_ROOT / "data" / "fixtures" / "member-b-planning-ranking-v2.json",
        *sorted((REPO_ROOT / "data" / "fixtures").glob("member-b-*-cases.json")),
    ]
    if HISTORICAL_EXTENDED_REPORT_PATH.is_file():
        data_paths.append(HISTORICAL_EXTENDED_REPORT_PATH)
    input_hashes = {
        str(path.relative_to(REPO_ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in data_paths if path.is_file()
    }
    code_paths = [
        Path(__file__),
        REPO_ROOT / "algorithms" / "evaluation" / "core.py",
        REPO_ROOT / "algorithms" / "evaluation" / "reporting.py",
        REPO_ROOT / "algorithms" / "evaluation" / "splits.py",
        REPO_ROOT / "algorithms" / "evaluation" / "fairness_audit.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "planning" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "wiki_compilation" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "difficulty_preference.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "eligibility.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "learner_modeling" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "assessment" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "graph_evolution" / "api.py",
        REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "graph_generation" / "api.py",
        REPO_ROOT / "algorithms" / "evaluation" / "run_graph_benchmark.py",
        REPO_ROOT / "algorithms" / "evaluation" / "run_memory_benchmark.py",
        REPO_ROOT / "algorithms" / "evaluation" / "run_resource_benchmark.py",
        REPO_ROOT / "algorithms" / "evaluation" / "run_planning_benchmark.py",
        REPO_ROOT / "algorithms" / "evaluation" / "memory_scope_ablation_worker.py",
        REPO_ROOT / "algorithms" / "baselines" / "planning_fixed_depth.py",
        REPO_ROOT / "algorithms" / "baselines" / "planning_relevance_greedy.py",
        REPO_ROOT / "algorithms" / "baselines" / "resource_match.py",
        REPO_ROOT / "algorithms" / "baselines" / "wiki_plain_summary.py",
        REPO_ROOT / "algorithms" / "baselines" / "wiki_citation_only.py",
    ]
    source_hashes = {
        str(path.relative_to(REPO_ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in code_paths if path.is_file()
    }
    method_signatures = {
        "build_learner_state": str(inspect.signature(build_learner_state)),
        "propose_checks": str(inspect.signature(propose_checks)),
        "plan_next_actions": str(inspect.signature(plan_next_actions)),
        "rank_resources": str(inspect.signature(rank_resources)),
        "compile_wiki": str(inspect.signature(compile_wiki)),
        "goal_relevance_order": str(inspect.signature(goal_relevance_order)),
        "rank_resource_matches": str(inspect.signature(rank_resource_matches)),
        "compile_cited_proposals": str(inspect.signature(compile_cited_proposals)),
    }
    conditional_research = {
        method: {"status": "conditional_research_not_run", "reason": "user requested planning/Wiki baseline comparison first"}
        for method in ("Mamba", "diffusion", "MPC_or_complex_planning")
    }
    not_run_items = []
    if historical_fairness_audit.get("status") == "not_run":
        not_run_items.append("historical_goal_understanding_and_graph_review_audit")
    elif historical_fairness_audit.get("graph_candidate_review", {}).get("body_claim_review", {}).get("status") == "not_run":
        not_run_items.append("independent_graph_body_claim_review")
    not_run_items.extend(f"conditional_research:{method}" for method in conditional_research)
    not_run_items.extend(f"ablation:{item['axis_id']}" for item in not_run_ablation_axes if item.get("status") == "not_run")
    not_run_items.extend(f"ablation_failed:{item['axis_id']}" for item in not_run_ablation_axes if item.get("status") == "failed")
    not_run_items.extend(f"owner_fixture_validation:{name}" for name in fixture_validation["not_run_fixture_names"])
    for evaluation_name, invocation in owned_evaluation_results.items():
        if invocation.get("status") != "executed":
            not_run_items.append(f"owned_evaluation:{evaluation_name}:{invocation.get('status', 'not_run')}")
    for namespace, peer in peer_results.items():
        if peer["entrypoint_status"] == "not_run":
            not_run_items.append(f"{namespace}:experiment_entrypoint")
        for run in peer.get("runs", []):
            if namespace == "dialogue_1" and run.get("metrics", {}).get("whole_graph_regeneration", {}).get("status") == "not_run":
                not_run_items.append("dialogue_1:whole_graph_regeneration")
    total_elapsed = round(perf_counter() - run_started, 8)
    report: dict[str, Any] = {
        "run_id": run_id,
        "run_kind": "core_algorithm_benchmark",
        "experiment_namespace": "member_b",
        "run_status": "measured_with_failures" if failures or fixture_validation["failures"] else (
            "measured_with_baseline_failures_and_not_run" if baseline_failures and not_run_items else (
                "measured_with_baseline_failures" if baseline_failures else ("measured_with_not_run" if not_run_items else "measured")
            )
        ),
        "created_at": utc_now_iso(),
        "config_id": config.get("config_id"),
        "config_version": config.get("config_id"),
        "config_path": str(CONFIG_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "config_data_version": config.get("data_version"),
        "data_version": inputs.get("dataset_id"),
        "data_path": str(INPUT_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "input_sha256": input_hashes,
        "source_sha256": source_hashes,
        "method_signatures": method_signatures,
        "seed": config.get("seed"),
        "code": git_snapshot(REPO_ROOT),
        "environment": {
            "python": sys.version,
            "python_version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "system": platform.system(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "working_directory": str(REPO_ROOT),
        },
        "elapsed_seconds": total_elapsed,
        "elapsed_by_component_seconds": {
            "fixture_validation_and_split": fixture_elapsed,
            "planning_comparison_total": round(sum(item["elapsed_seconds"] for item in expansion["methods"].values()) + expansion["same_constraint_ranking_comparison"]["hard_constraint_projection_elapsed_seconds"] + sum(case["elapsed_seconds"]["shared_hard_constraint_projection"] for case in planning_ranking["cases"]), 8),
            "planning_integration_total": round(sum(integration["elapsed_seconds"].values()), 8),
            "wiki_comparison_total": round(sum(item["elapsed_seconds"] for item in wiki["methods"].values()), 8),
            "resource_comparison_total": round(sum(item.get("elapsed_seconds", 0.0) for item in resource_ranking["methods"].values()), 8),
            "owned_resource_ranking_v4_total": owned_evaluation_results.get("resource_ranking_v4", {}).get("elapsed_seconds"),
            "owned_planning_ranking_v2_total": owned_evaluation_results.get("planning_ranking_v2", {}).get("elapsed_seconds"),
            "peer_entrypoints_total": round(sum(run.get("elapsed_seconds", 0.0) for peer in peer_results.values() for run in peer.get("runs", []) if run.get("parent_run_id") == run_id), 8),
        },
        "budget_policy": {
            "planning_comparison": expansion["budget"],
            "per_candidate_cost": expansion["budget_per_candidate"],
            "same_input_hash_for_all_planning_methods": expansion["all_methods_received_same_comparison_input"],
            "same_hard_constraints_planning_pool_sha256": expansion["same_constraint_ranking_comparison"]["candidate_pool_sha256"],
            "same_constraint_comparison_budgets": expansion["budget"],
            "selection_budget_is_cumulative_and_method_independent": True,
        },
        "fixture_validation": fixture_validation,
        "planning_baseline_comparison": expansion,
        "planning_same_constraints_ranking_comparison": planning_ranking,
        "planning_module_integration_and_constraints": integration,
        "planning_single_factor_ablations": planning_ablations,
        "wiki_comparison_and_ablations": wiki,
        "resource_ranking": resource_ranking,
        "owned_evaluations": owned_evaluation_results,
        "owned_evaluation_protocol_checks": [
            item for item in check_records if str(item.get("case_id", "")).startswith("owned-")
        ],
        "resource_ranking_v4_evaluation": owned_evaluation_results.get("resource_ranking_v4"),
        "planning_ranking_v2_evaluation": owned_evaluation_results.get("planning_ranking_v2"),
        "historical_fairness_audit": historical_fairness_audit,
        "peer_experiment_results": peer_results,
        "invocation_policy": {"peer_entrypoint_attempts": 1, "peer_entrypoint_retries": 0, "current_invocation_status_is_authoritative_over_history": True},
        "not_run_items": not_run_items,
        "conditional_research": conditional_research,
        "not_run_ablation_axes": not_run_ablation_axes,
        "owner_isolated_ablation_results": owner_ablation_statuses,
        "peer_probe_mappings": peer_probe_mappings,
        "ablation_results": ablation_results,
        "failures": failures,
        "baseline_failures": baseline_failures,
        "comparison_observations": comparison_observations,
        "baseline_findings": baseline_findings,
        "pending_review_count": fixture_validation["pending_expert_review_count"],
        "evaluation_evidence_provenance": {
            "repository_authored_synthetic_labels": fixture_validation["pending_expert_review_count"],
            "model_generated_outputs_not_labels": {
                "historical_goal_field_outputs": historical_fairness_audit.get("goal_understanding", {}).get("methods", {}).get("bounded_glm_full_history", {}).get("case_count", 0),
                "historical_graph_candidates": historical_fairness_audit.get("graph_candidate_review", {}).get("candidate_count", 0),
                "source_report": historical_fairness_audit.get("source_report_path"),
            },
            "independent_human_domain_labels": 0,
            "consented_real_learning_participants": 0,
            "model_output_used_as_its_own_ground_truth": False,
            "learning_effect": "not_measured",
        },
        "denominator_policy": "Every ratio includes numerator and denominator. Zero denominator is not_applicable. Synthetic outcomes are not domain correctness or learning-effect evidence.",
        "model_calls_and_cost": model_cost,
        "input_snapshot": inputs,
        "limitations": [
            "All executable benchmark inputs and relevance labels are hand-authored synthetic data pending expert review.",
            "Descriptive memory cases are schema-validated; executable graph cases are recognized from algorithm_input/expected and exercised through dialogue 1's owner entrypoint rather than validated as descriptive input.",
            "Dialogue 1 and dialogue 2 current entrypoints are each invoked once; prior reports remain visible as history but cannot override a current failure.",
            "Local wall-clock time is measured for this environment; no model token cost or user learning time was measured.",
            "Resource relevance and Wiki/planning labels are synthetic and pending review; no live URL access, real resource quality, or learner outcome was measured.",
            "Historical goal-field and graph outputs are imported as evidence references only; authored invariants and model outputs are not independent correctness labels.",
            "The cached graph packages contain pending claim decisions; structural validation is not body-level semantic review.",
        ],
    }
    output = write_run_report(REPO_ROOT / "artifacts" / "reports", run_id, report)
    readme = output.parent / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Member B core benchmark report\n\n"
            "This run preserves owner experiment outputs and contains synthetic software-behavior measurements. "
            "Model, expert-label, and learner-effect claims are bounded by report status fields.\n\n"
            f"Machine report: {output.name}\n",
            encoding="utf-8",
        )
    return report, output


def main() -> int:
    report, output = run_core_benchmark()
    summary = {
        "run_id": report["run_id"],
        "report": str(output),
        "run_status": report["run_status"],
        "failure_count": len(report["failures"]),
        "baseline_failure_count": len(report["baseline_failures"]),
        "comparison_observation_count": len(report["comparison_observations"]),
        "planning_methods": {key: item["metrics"] for key, item in report["planning_baseline_comparison"]["methods"].items()},
        "same_constraint_planning_scenarios": report["planning_same_constraints_ranking_comparison"]["scenario_count"],
        "wiki_methods": {key: item["metrics"] for key, item in report["wiki_comparison_and_ablations"]["methods"].items()},
        "resource_methods": {key: item["metrics"] for key, item in report["resource_ranking"]["methods"].items()},
        "peer_status": {key: item["status"] for key, item in report["peer_experiment_results"].items()},
        "historical_fairness_audit": {
            "status": report["historical_fairness_audit"].get("status"),
            "goal_methods": list(report["historical_fairness_audit"].get("goal_understanding", {}).get("methods", {})),
            "graph_body_claim_review": report["historical_fairness_audit"].get("graph_candidate_review", {}).get("body_claim_review", {}).get("status", "not_run"),
        },
        "capability_scope_ablation": report["ablation_results"].get("capability_scope", {"status": "not_run"}),
        "not_run_ablation_axes": report["not_run_ablation_axes"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if report["failures"] or report["fixture_validation"]["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
