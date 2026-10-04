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
    route_metrics,
    validate_case_fixture,
    wiki_experiment_metrics,
    wiki_metrics,
)
from evaluation.reporting import (  # noqa: E402
    aggregate_peer_experiment_reports,
    git_snapshot,
    utc_now_iso,
    write_run_report,
)
from evaluation.splits import split_case_families  # noqa: E402
from planning_fixed_depth import METHOD_VERSION as FIXED_DEPTH_METHOD_VERSION  # noqa: E402
from planning_fixed_depth import fixed_depth_nodes  # noqa: E402
from skillsmap_algorithms.assessment.api import propose_checks  # noqa: E402
from skillsmap_algorithms.learner_modeling.api import build_learner_state  # noqa: E402
from skillsmap_algorithms.planning.api import METHOD_VERSION as PLANNING_METHOD_VERSION  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402
from wiki_plain_summary import METHOD_VERSION as PLAIN_SUMMARY_METHOD_VERSION  # noqa: E402
from wiki_plain_summary import plain_summary  # noqa: E402


CONFIG_PATH = REPO_ROOT / "algorithms" / "configs" / "core-benchmark.json"
INPUT_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-core-benchmark-v1.json"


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


def _case_check(case_id: str, passed: bool, expected: Any, observed: Any, denominator: int = 1) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "status": "measured_pass" if passed else "measured_fail",
        "expected": expected,
        "observed": observed,
        "pass_rate": {"value": 1.0 if passed else 0.0, "status": "measured", "numerator": int(passed), "denominator": denominator},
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
    return {
        "status": "measured",
        "scenario": "same_graph_same_candidate_costs_same_cumulative_budget",
        "input_sha256": shared_input_digest,
        "candidate_ids": candidate_ids,
        "required_relevant_candidate_ids": relevant_ids,
        "excluded_candidate_ids": excluded_ids,
        "budget": budgets,
        "budget_per_candidate": dict(configured_costs),
        "all_methods_received_same_comparison_input": len(shared_digests) == 1,
        "methods": methods,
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
    compiled_expected = wiki_experiment_metrics(
        compiled.get("changes", []), expected_citations, expected["conflict_fact_keys"], expected["corrections"],
        expected["missing_source_candidate_ids"], expected["private_owner_id"], expected["authorized_event_ids"],
        expected["unauthorized_private_markers"], compiled.get("rejected", []),
        json.dumps(compiled.get("changes", []), ensure_ascii=False),
    )
    summary_standard = wiki_metrics([], valid_event_ids, valid_source_ids, reviewed_claims, [expected["private_owner_id"]], False)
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
                "known_gaps": ["no claim-level references", "no source validation", "no conflict or correction representation", "event notes are concatenated without owner partitioning"],
            },
            "structured_current_compiler": {
                "status": "measured",
                "method_version": compiled.get("method_version"),
                "output": compiled,
                "metrics": compiled_expected,
                "standard_wiki_metrics": compiled_standard,
                "elapsed_seconds": compiler_elapsed,
            },
        },
        "checks": checks,
        "unauthorized_private_marker_denominator": len(expected["unauthorized_private_markers"]),
        "ablations": ablations,
        "limitations": [
            "Both arms received the same synthetic event and source snapshot; the plain-summary comparator is explicitly private/offline-only and is included to expose missing structure, not as a safe shared-Wiki writer.",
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
    return ablations


def _validate_fixtures(config: Mapping[str, Any]) -> dict[str, Any]:
    fixture_dir = REPO_ROOT / "data" / "fixtures"
    fixture_reports: dict[str, Any] = {}
    all_cases: list[Mapping[str, Any]] = []
    pending_review_count = 0
    for path in sorted(fixture_dir.glob("member-b-*-cases.json")):
        payload = _read_json(path)
        cases = [item for item in payload.get("cases", []) if isinstance(item, Mapping)]
        all_cases.extend(cases)
        pending_review_count += sum(
            1 for case in cases
            if case.get("review_status") not in {"expert_reviewed", "human_reviewed", "approved"}
        )
        if payload.get("source_kind") == "hand_written_simulated":
            fixture_reports[path.name] = validate_case_fixture(payload)
        else:
            fixture_reports[path.name] = {
                "status": "not_run",
                "reason": "owner-specific replay fixture does not use the shared descriptive-case envelope; validate and execute it through its owner experiment entrypoint",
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
    split = split_case_families(all_cases, family_assignments)
    failures = [f"{filename}:{error}" for filename, report in fixture_reports.items() for error in report.get("errors", [])]
    not_run_fixtures = [filename for filename, report in fixture_reports.items() if report.get("status") == "not_run"]
    return {
        "status": "measured_fail" if failures else ("measured_with_not_run" if not_run_fixtures else "measured_pass"),
        "fixture_reports": fixture_reports,
        "split_case_counts": {name: len(cases) for name, cases in split.items()},
        "family_assignment_count": len(family_assignments),
        "case_count": len(all_cases),
        "pending_expert_review_count": pending_review_count,
        "not_run_fixture_names": not_run_fixtures,
        "failures": failures,
        "algorithm_evaluation_on_legacy_descriptive_cases": "not_run; those fixtures do not contain executable graph/event snapshots",
    }


def _baseline_failure_cases(expansion: Mapping[str, Any], wiki: Mapping[str, Any]) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for method_id, result in expansion.get("methods", {}).items():
        scope_rate = result.get("metrics", {}).get("out_of_scope_rate", {})
        if scope_rate.get("status") == "measured" and scope_rate.get("numerator", 0) > 0:
            failures.append({
                "case_id": f"planning:{method_id}:excluded-scope",
                "status": "measured_fail",
                "failure_class": "known_baseline_gap",
                "metric": scope_rate,
                "selected_out_of_scope_ids": result.get("metrics", {}).get("out_of_scope_candidate_ids", []),
            })
    summary_metrics = wiki.get("methods", {}).get("ordinary_summary", {}).get("metrics", {})
    for metric_id in (
        "expected_claim_citation_completeness",
        "expected_conflict_review_coverage",
        "expected_correction_retention",
        "missing_or_invalid_source_rejection_rate",
    ):
        metric = summary_metrics.get(metric_id, {})
        if metric.get("status") == "measured" and metric.get("numerator", 0) < metric.get("denominator", 0):
            failures.append({
                "case_id": f"wiki:ordinary_summary:{metric_id}",
                "status": "measured_fail",
                "failure_class": "known_baseline_gap",
                "metric": metric,
            })
    leaked = summary_metrics.get("unauthorized_private_marker_leaks", [])
    if leaked:
        failures.append({
            "case_id": "wiki:ordinary_summary:private-event-isolation",
            "status": "measured_fail",
            "failure_class": "known_baseline_gap",
            "metric": {"value": len(leaked) / max(1, int(wiki.get("unauthorized_private_marker_denominator", 0))), "status": "measured", "numerator": len(leaked), "denominator": int(wiki.get("unauthorized_private_marker_denominator", 0))},
            "leaked_markers": leaked,
        })
    return failures


def _invoke_owner_entrypoint(namespace: str, script_relative: str, parent_run_id: str) -> dict[str, Any]:
    """Run a peer-owned experiment CLI and retain its JSON output without rescoring it."""
    script = REPO_ROOT / script_relative
    if not script_relative:
        return {"status": "not_run", "reason": "owner entrypoint is not configured", "runs": [], "scoring_performed_by_aggregator": False}
    if not script.is_file():
        return {"status": "entrypoint_failed", "reason": f"configured owner entrypoint not present: {script_relative}", "runs": [], "scoring_performed_by_aggregator": False}
    started = perf_counter()
    try:
        child_environment = os.environ.copy()
        # Peer CLIs print JSON containing Chinese text. Make the byte encoding explicit
        # so Windows console defaults cannot corrupt the preserved raw result.
        child_environment["PYTHONIOENCODING"] = "utf-8"
        child_environment["PYTHONUTF8"] = "1"
        process = subprocess.run(
            [sys.executable, str(script)],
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
    try:
        raw = json.loads(stdout)
        if not isinstance(raw, Mapping):
            raise ValueError("entrypoint stdout root is not a JSON object")
        if namespace == "dialogue_1":
            if not isinstance(raw.get("revision_methods"), Mapping) or not isinstance(raw.get("generation_replay"), list):
                raise ValueError("graph report is missing revision_methods or generation_replay")
        elif namespace == "dialogue_2":
            if not isinstance(raw.get("strategies"), Mapping) or not isinstance(raw.get("ledger_invariants"), Mapping):
                raise ValueError("memory report is missing strategies or ledger_invariants")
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
        methods = raw.get("strategies", {})
        metrics = {"ledger_invariants": raw.get("ledger_invariants", {}), "synthetic_probes": raw.get("synthetic_probes")}
    run_status = "completed" if process.returncode == 0 else "completed_with_nonzero_exit"
    run = {
        "run_id": parent_run_id,
        "parent_run_id": parent_run_id,
        "run_scope": namespace,
        "experiment_namespace": namespace,
        "run_status": run_status,
        "config_id": raw.get("report_version", raw.get("config_version")),
        "data_version": raw.get("dataset_id", raw.get("fixture_id")),
        "source_entrypoint": script_relative.replace("\\", "/"),
        "environment": {"python_version": platform.python_version(), "platform": platform.platform(), "machine": platform.machine()},
        "elapsed_seconds": elapsed,
        "return_code": process.returncode,
        "methods": methods,
        "metrics": metrics,
        "raw_result": raw,
        "stderr_excerpt": stderr[:1000] if stderr else "",
    }
    return {
        "status": "executed" if process.returncode == 0 else "completed_with_nonzero_exit",
        "runs": [run],
        "scoring_performed_by_aggregator": False,
    }


def run_core_benchmark() -> tuple[dict[str, Any], Path]:
    run_started = perf_counter()
    config = _read_json(CONFIG_PATH)
    inputs = _read_json(INPUT_PATH)
    fixture_validation, fixture_elapsed = _timed(lambda: _validate_fixtures(config))
    expansion = _run_expansion_comparison(inputs["planning_expansion"], config["comparison_budget"]["candidate_costs"])
    integration = _run_planning_integration()
    planning_ablations = _run_planning_ablations(integration)
    wiki = _run_wiki_comparison(inputs["wiki"])

    check_records = list(integration["checks"]) + list(wiki["checks"])
    failures = [item for item in check_records if item["status"] == "measured_fail"]
    ablation_failures = [
        {"case_id": f"ablation:{name}", "reason": "single-factor input change produced no observable output delta", "status": "measured_fail"}
        for name, item in {**planning_ablations, **wiki["ablations"]}.items()
        if not item.get("effect_observed")
    ]
    failures.extend(ablation_failures)
    baseline_failures = _baseline_failure_cases(expansion, wiki)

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
        if invocation.get("status") in {"completed_with_nonzero_exit", "entrypoint_failed", "invalid_report"}:
            failures.append({
                "case_id": f"{namespace}:experiment_entrypoint",
                "status": "measured_fail",
                "failure_class": "experiment_execution_failure",
                "entrypoint_status": invocation["status"],
                "reason": invocation.get("reason", "owner experiment returned a nonzero exit code"),
            })
        discovered = discovered_peer_reports.get(namespace, {"status": "not_run", "runs": [], "invalid_reports": [], "scoring_performed_by_aggregator": False})
        prior_runs = discovered.get("runs", [])
        current_runs = invocation.get("runs", [])
        if invocation.get("status") == "executed":
            status = "executed_and_aggregated"
        elif invocation.get("status") in {"completed_with_nonzero_exit", "entrypoint_failed", "invalid_report"}:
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
            "invalid_reports": discovered.get("invalid_reports", []),
            "scoring_performed_by_aggregator": False,
        }
    model_cost = {"status": "not_measured", "reason": "deterministic local modules made no model or network calls", "observed_model_or_network_calls": 0, "token_usage": None, "currency_cost": None}
    not_run_ablation_axes = [
        {"axis_id": axis_id, "status": "not_run", "reason": "configured follow-up ablation not executed in this baseline pass"}
        for axis_id in (
            "identity_and_scope",
            "goal_boundary",
            "unrelated_change_penalty",
            "evidence_gap",
            "wiki_citation_rule",
            "wiki_conflict_rule",
        )
    ]

    input_hashes = {
        str(path.relative_to(REPO_ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (CONFIG_PATH, INPUT_PATH)
    }
    resource_ranking = {
        "status": "not_run",
        "reason": "this benchmark scope has no shared reviewed relevance labels or declared resource-ranking comparator; rank_resources was not executed",
    }
    conditional_research = {
        method: {"status": "conditional_research_not_run", "reason": "user requested planning/Wiki baseline comparison first"}
        for method in ("Mamba", "diffusion", "MPC_or_complex_planning")
    }
    not_run_items = []
    if resource_ranking["status"] == "not_run":
        not_run_items.append("resource_ranking")
    not_run_items.extend(f"conditional_research:{method}" for method in conditional_research)
    not_run_items.extend(f"ablation:{item['axis_id']}" for item in not_run_ablation_axes)
    not_run_items.extend(f"owner_fixture_validation:{name}" for name in fixture_validation["not_run_fixture_names"])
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
            "planning_comparison_total": round(sum(item["elapsed_seconds"] for item in expansion["methods"].values()), 8),
            "planning_integration_total": round(sum(integration["elapsed_seconds"].values()), 8),
            "wiki_comparison_total": round(sum(item["elapsed_seconds"] for item in wiki["methods"].values()), 8),
            "peer_entrypoints_total": round(sum(run.get("elapsed_seconds", 0.0) for peer in peer_results.values() for run in peer.get("runs", []) if run.get("parent_run_id") == run_id), 8),
        },
        "budget_policy": {
            "planning_comparison": expansion["budget"],
            "per_candidate_cost": expansion["budget_per_candidate"],
            "same_input_hash_for_all_planning_methods": expansion["all_methods_received_same_comparison_input"],
            "selection_budget_is_cumulative_and_method_independent": True,
        },
        "fixture_validation": fixture_validation,
        "planning_baseline_comparison": expansion,
        "planning_module_integration_and_constraints": integration,
        "planning_single_factor_ablations": planning_ablations,
        "wiki_comparison_and_ablations": wiki,
        "resource_ranking": resource_ranking,
        "peer_experiment_results": peer_results,
        "not_run_items": not_run_items,
        "conditional_research": conditional_research,
        "not_run_ablation_axes": not_run_ablation_axes,
        "failures": failures,
        "baseline_failures": baseline_failures,
        "pending_review_count": fixture_validation["pending_expert_review_count"],
        "denominator_policy": "Every ratio includes numerator and denominator. Zero denominator is not_applicable. Synthetic outcomes are not domain correctness or learning-effect evidence.",
        "model_calls_and_cost": model_cost,
        "input_snapshot": inputs,
        "limitations": [
            "All executable benchmark inputs and relevance labels are hand-authored synthetic data pending expert review.",
            "The pre-existing descriptive fixture cases were schema-validated and split but were not run through algorithms because they lack executable graph/event inputs.",
            "Dialogue 1 and dialogue 2 results are copied only from reports with the declared namespace and common report envelope; missing peer reports remain not_run.",
            "Local wall-clock time is measured for this environment; no model token cost or user learning time was measured.",
            "The resource ranker and conditional research methods were not run in this baseline-comparison turn.",
        ],
    }
    output = write_run_report(REPO_ROOT / "artifacts" / "reports", run_id, report)
    return report, output


def main() -> int:
    report, output = run_core_benchmark()
    summary = {
        "run_id": report["run_id"],
        "report": str(output),
        "run_status": report["run_status"],
        "failure_count": len(report["failures"]),
        "baseline_failure_count": len(report["baseline_failures"]),
        "planning_methods": {key: item["metrics"] for key, item in report["planning_baseline_comparison"]["methods"].items()},
        "wiki_methods": {key: item["metrics"] for key, item in report["wiki_comparison_and_ablations"]["methods"].items()},
        "peer_status": {key: item["status"] for key, item in report["peer_experiment_results"].items()},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if report["failures"] or report["fixture_validation"]["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
