"""Private subprocess worker for isolated learner-scope ablations.

This is an evaluation tool, not a supported learner-modeling switch. The
parent sends frozen JSON fixtures through stdin; only this child process
temporarily patches the private matcher functions for one named ablation.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import Any, Mapping
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "algorithms" / "src"))

from skillsmap_algorithms.learner_modeling import api as learner_api  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _ledger(execution: Mapping[str, Any]) -> dict[str, Any]:
    return learner_api.build_learner_state({
        "authorized_events": deepcopy(execution.get("authorized_events", [])),
        "current_graph": deepcopy(execution.get("current_graph", {})),
        "history_cutoff": deepcopy(execution.get("history_cutoff")),
        "trusted_event_ids": deepcopy(execution.get("trusted_event_ids", [])),
        "trusted_event_order": deepcopy(execution.get("trusted_event_order", {})),
        "scope_map": deepcopy(execution.get("scope_map", {})),
    })


def _target_state(ledger: Mapping[str, Any], target_id: str) -> str | None:
    for row in ledger.get("current_graph_targets", []):
        if isinstance(row, Mapping) and row.get("node_id") == target_id:
            return str(row.get("evidence_status"))
    return None


def _scope_transform(axis: str, matcher):
    def transformed(evidence_scope, target_scope, scope_map, evidence_node_id=None, target_node_id=None):
        evidence = deepcopy(dict(evidence_scope))
        target = deepcopy(dict(target_scope))
        if axis == "coverage":
            target["coverage"] = deepcopy(evidence.get("coverage", []))
        elif axis == "depth":
            target["depth"] = evidence.get("depth")
        elif axis == "context":
            target["context"] = evidence.get("context")
        elif axis == "identity":
            identity = learner_api._scope_identity(evidence, evidence_node_id, scope_map)
            target["capability_id"] = identity
        else:
            raise ValueError(f"unsupported isolated axis: {axis}")
        return matcher(evidence, target, scope_map, evidence_node_id, target_node_id)
    return transformed


def _run_isolated_axis(execution: Mapping[str, Any], axis: str) -> dict[str, Any]:
    original_scope = _ledger(execution)
    original_match = learner_api._scope_covers
    original_self = learner_api._self_report_matches_exact_scope
    with (
        patch.object(learner_api, "_scope_covers", side_effect=_scope_transform(axis, original_match)),
        patch.object(learner_api, "_self_report_matches_exact_scope", side_effect=_scope_transform(axis, original_self)),
    ):
        ablated = _ledger(execution)
    return {"baseline": original_scope, "ablated": ablated}


def _scope_case_result(case: Mapping[str, Any]) -> dict[str, Any]:
    execution = case.get("execution")
    if not isinstance(execution, Mapping):
        raise ValueError(f"{case.get('case_id')} has no execution context")
    axis = case.get("axis")
    target_nodes = execution.get("current_graph", {}).get("nodes", [])
    target = next((n for n in target_nodes if isinstance(n, Mapping) and n.get("kind") == "goal"), None)
    if target is None:
        target = next((n for n in target_nodes if isinstance(n, Mapping)), None)
    if not isinstance(target, Mapping) or not isinstance(target.get("node_id"), str):
        raise ValueError(f"{case.get('case_id')} has no identifiable target node")
    target_id = target["node_id"]
    started = perf_counter()
    expected = case.get("expected", {})
    mapping_pair = axis == "explicit_mapping" and "baseline_without_mapping" in expected
    revoked_mapping_control = axis == "explicit_mapping" and not mapping_pair
    mode = "explicit_mapping_pair" if mapping_pair else ("revocation_negative_control" if revoked_mapping_control else "isolated_rule_ablation")
    baseline_input = execution
    only_scope_map_aliases_changed = True
    if mapping_pair:
        without_map = deepcopy(dict(execution))
        scope_map = without_map.get("scope_map") if isinstance(without_map.get("scope_map"), Mapping) else {}
        without_map["scope_map"] = {k: deepcopy(v) for k, v in scope_map.items() if k != "capability_aliases"}
        baseline_input = without_map
        expected_baseline = deepcopy(dict(execution))
        expected_scope_map = expected_baseline.get("scope_map") if isinstance(expected_baseline.get("scope_map"), Mapping) else {}
        expected_baseline["scope_map"] = {k: deepcopy(v) for k, v in expected_scope_map.items() if k != "capability_aliases"}
        only_scope_map_aliases_changed = baseline_input == expected_baseline
        baseline = _ledger(without_map)
        allowed = _ledger(execution)
        observed = {
            "baseline_without_mapping": _target_state(baseline, target_id),
            "with_explicit_mapping": _target_state(allowed, target_id),
        }
        passed = (
            observed["baseline_without_mapping"] == expected.get("baseline_without_mapping")
            and observed["with_explicit_mapping"] == expected.get("with_explicit_mapping")
            and only_scope_map_aliases_changed
        )
        baseline_output, variant_output = baseline, allowed
    elif revoked_mapping_control:
        baseline = _ledger(execution)
        baseline_output = variant_output = baseline
        source_retained = all(
            any(row.get("event_id") == event_id for row in baseline.get("event_ledger", []))
            for event_id in [e.get("event_id") for e in execution.get("authorized_events", []) if isinstance(e, Mapping)]
        )
        observed = {"target_state": _target_state(baseline, target_id), "source_event_retained": source_retained}
        passed = observed["target_state"] == expected.get("target_state") and source_retained == expected.get("source_event_retained")
        baseline_input = execution
    else:
        outputs = _run_isolated_axis(execution, str(axis))
        baseline_output, variant_output = outputs["baseline"], outputs["ablated"]
        expected = case.get("expected", {})
        observed = {
            "baseline_target_state": _target_state(baseline_output, target_id),
            f"{axis}_ablation_target_state": _target_state(variant_output, target_id),
        }
        passed = (
            observed["baseline_target_state"] == expected.get("baseline_target_state")
            and observed[f"{axis}_ablation_target_state"] == expected.get(f"{axis}_ablation_target_state")
        )
    return {
        "case_id": case.get("case_id"),
        "case_family": case.get("case_family"),
        "split": case.get("split"),
        "axis": axis,
        "mode": mode,
        "target_node_id": target_id,
        "input_sha256": _digest(execution),
        "baseline_input_sha256": _digest(baseline_input),
        "variant_input_sha256": _digest(execution),
        "baseline_and_variant_same_input": mode != "explicit_mapping_pair",
        "only_scope_map_aliases_changed": only_scope_map_aliases_changed,
        "event_ids": [e.get("event_id") for e in execution.get("authorized_events", []) if isinstance(e, Mapping)],
        "trusted_event_ids": deepcopy(execution.get("trusted_event_ids", [])),
        "graph_version": execution["current_graph"].get("graph_version", execution["current_graph"].get("version")),
        "history_cutoff": deepcopy(execution.get("history_cutoff")),
        "source_event_retained_after_run": all(
            any(row.get("event_id") == event_id for row in output.get("event_ledger", []))
            for output in (baseline_output, variant_output)
            for event_id in [e.get("event_id") for e in execution.get("authorized_events", []) if isinstance(e, Mapping)]
        ),
        "observed": observed,
        "expected": deepcopy(dict(expected)),
        "target_evidence_status": _target_state(variant_output, target_id),
        "target_event_refs": next((deepcopy(row.get("event_refs", [])) for row in variant_output.get("current_graph_targets", []) if row.get("node_id") == target_id), []),
        "status": "measured_pass" if passed else "measured_fail",
        "elapsed_seconds": round(perf_counter() - started, 8),
        "baseline_ledger_sha256": _digest(baseline_output),
        "variant_ledger_sha256": _digest(variant_output),
        "baseline_target_refs": next((deepcopy(row.get("event_refs", [])) for row in baseline_output.get("current_graph_targets", []) if row.get("node_id") == target_id), []),
        "variant_target_refs": next((deepcopy(row.get("event_refs", [])) for row in variant_output.get("current_graph_targets", []) if row.get("node_id") == target_id), []),
    }


def _graph_for_pipeline(graph: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(graph))
    if result.get("version") is None and result.get("graph_version") is not None:
        result["version"] = result["graph_version"]
    return result


def _pipeline_case(case_id: str, execution: Mapping[str, Any], raw_graph: Mapping[str, Any]) -> dict[str, Any]:
    graph = _graph_for_pipeline(raw_graph)
    graph_version = graph.get("version")
    nodes = graph.get("nodes", [])
    target = next((n for n in nodes if isinstance(n, Mapping) and n.get("kind") == "goal"), None)
    if target is None:
        target = next((n for n in nodes if isinstance(n, Mapping)), None)
    if not isinstance(target, Mapping) or not isinstance(target.get("node_id"), str):
        raise ValueError(f"pipeline case {case_id} has no target node")
    target_id = target["node_id"]
    cutoff = deepcopy(execution.get("history_cutoff"))
    subset = {
        "authorized_events": deepcopy(execution.get("authorized_events", [])),
        "current_graph": graph,
        "history_cutoff": cutoff,
        "trusted_event_ids": deepcopy(execution.get("trusted_event_ids", [])),
        "trusted_event_order": deepcopy(execution.get("trusted_event_order", {})),
        "scope_map": deepcopy(execution.get("scope_map", {})),
    }
    started = perf_counter()
    ledger_started = perf_counter()
    ledger = _ledger(subset)
    ledger_elapsed = round(perf_counter() - ledger_started, 8)
    state_digest = _digest(ledger)
    graph_digest = _digest(graph)
    snapshot = {"graph": graph, "capability_state": ledger, "history_cutoff": cutoff}
    planner_context = {
        **snapshot,
        "goal": {"goal_id": graph.get("goal_id", "synthetic-goal"), "spec": {"boundary": {"excluded_topics": []}}},
        "target_node_ids": [target_id],
        "history_cursor": cutoff,
        "budgets": {"learning_minutes_remaining": 30, "system_call_budget_remaining": 3, "generated_node_budget_remaining": 2},
        "action_catalog": {target_id: {"estimated_minutes": 2}},
    }
    planner_started = perf_counter()
    plan = plan_next_actions(planner_context)
    planner_elapsed = round(perf_counter() - planner_started, 8)
    resource = {
        "resource_id": f"resource-{target_id}",
        "url": "https://example.invalid/synthetic-resource",
        "type": "article",
        "platform": "offline-fixture",
        "title": str(target.get("title", target_id)),
        "difficulty": "unknown",
        "quality_basis": [],
        "verification_status": "unverified",
        "checked_at": None,
    }
    ranking_context = {
        **snapshot,
        "target_node_id": target_id,
        "target_node": target,
        "available_resources": [{
            "resource": resource,
            "match_context": {"node_ids": [target_id], "required_foundation_node_ids": [target_id]},
        }],
    }
    ranking_started = perf_counter()
    ranked = rank_resources(ranking_context)
    ranking_elapsed = round(perf_counter() - ranking_started, 8)
    after = {
        "ledger_sha256": _digest(ledger),
        "graph_sha256": _digest(graph),
    }
    same_version = ledger.get("graph_version") == graph_version
    immutable = state_digest == after["ledger_sha256"] and graph_digest == after["graph_sha256"]
    same_objects = planner_context["capability_state"] is ranking_context["capability_state"] and planner_context["graph"] is ranking_context["graph"]
    ranked_item = ranked.get("items", [{}])[0] if ranked.get("items") else {}
    target_row = next((r for r in ledger.get("current_graph_targets", []) if r.get("node_id") == target_id), {})
    ledger_events = [
        {"event_id": row.get("event_id"), "effective": row.get("effective"), "evidence_status": row.get("evidence_status")}
        for row in ledger.get("event_ledger", []) if isinstance(row, Mapping)
    ]
    return {
        "case_id": case_id,
        "graph_version": graph_version,
        "ledger_graph_version": ledger.get("graph_version"),
        "history_cutoff": cutoff,
        "target_node_id": target_id,
        "target_evidence_status": target_row.get("evidence_status"),
        "target_event_refs": deepcopy(target_row.get("event_refs", [])),
        "input_event_ids": [e.get("event_id") for e in execution.get("authorized_events", []) if isinstance(e, Mapping)],
        "ledger_events": ledger_events,
        "capability_state_sha256_given_to_planner_and_ranker": state_digest,
        "graph_sha256_given_to_planner_and_ranker": graph_digest,
        "same_ledger_graph_version": same_version,
        "same_history_cutoff_snapshot": planner_context.get("history_cursor") == ranking_context.get("history_cutoff"),
        "same_ledger_and_graph_objects_passed_to_consumers": same_objects,
        "state_and_graph_unchanged_by_consumers": immutable,
        "planner": {
            "method_version": plan.get("method_version"),
            "status": plan.get("status"),
            "warnings": plan.get("warnings", []),
            "selected_action": plan.get("selected_action"),
            "action_count": len(plan.get("actions", [])),
        },
        "resource_ranker": {
            "method_version": ranked.get("method_version"),
            "status": ranked.get("status"),
            "warnings": ranked.get("warnings", []),
            "resource_id": ranked_item.get("resource", {}).get("resource_id"),
            "match_score": ranked_item.get("ranking", {}).get("match_score"),
            "signals": ranked_item.get("ranking", {}).get("signals", {}),
        },
        "elapsed_seconds": {"ledger": ledger_elapsed, "planning": planner_elapsed, "resource_ranking": ranking_elapsed, "total": round(perf_counter() - started, 8)},
        "status": "measured_pass" if same_version and immutable and same_objects else "measured_fail",
    }


def _stale_version_pipeline() -> dict[str, Any]:
    old_graph = {
        "version": 1,
        "goal_id": "goal-versioned",
        "nodes": [{"node_id": "versioned-skill", "title": "Scope v1", "kind": "goal", "scope": {"capability_id": "versioned-capability", "coverage": ["old-scope"], "depth": "basic", "context": "versioned-context"}}],
        "edges": [],
    }
    event = {
        "event_id": "evt-versioned-v1", "goal_id": "goal-versioned", "node_id": "versioned-skill", "graph_version": 1,
        "scope": deepcopy(old_graph["nodes"][0]["scope"]), "kind": "assessment", "note": "synthetic independent pass",
        "occurred_at": "2026-10-09T09:00:00Z", "recorded_at": "2026-10-09T10:00:00Z", "supersedes_event_id": None,
        "assessment": {"check_id": "check-v1", "rubric_version": "r1", "result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["old-scope"]},
    }
    cutoff = {"recorded_at": "2026-10-09T12:00:00Z", "server_sequence": 2}
    ledger = _ledger({"authorized_events": [event], "current_graph": old_graph, "history_cutoff": cutoff, "trusted_event_ids": [event["event_id"]], "trusted_event_order": {event["event_id"]: 1}, "scope_map": {}})
    current = deepcopy(old_graph)
    current["version"] = 2
    current["nodes"][0]["title"] = "Scope v2"
    current["nodes"][0]["scope"]["coverage"] = ["new-scope"]
    current_snapshot = {"graph": current, "capability_state": ledger, "history_cutoff": cutoff}
    planner_context = {**current_snapshot, "goal": {"goal_id": "goal-versioned"}, "target_node_ids": ["versioned-skill"], "history_cursor": cutoff, "budgets": {"learning_minutes_remaining": 20}, "practice_actions": [{"action_id": "practice-versioned-skill", "node_id": "versioned-skill", "estimated_minutes": 5}]}
    plan = plan_next_actions(planner_context)
    resource = {"resource_id": "resource-versioned", "url": "https://example.invalid/versioned", "type": "article", "platform": "offline-fixture", "title": "Scope v2", "difficulty": "unknown", "quality_basis": [], "verification_status": "unverified", "checked_at": None}
    rank = rank_resources({**current_snapshot, "target_node_id": "versioned-skill", "target_node": current["nodes"][0], "available_resources": [{"resource": resource, "match_context": {"node_ids": ["versioned-skill"], "required_foundation_node_ids": ["versioned-skill"]}}]})
    item = rank.get("items", [{}])[0] if rank.get("items") else {}
    rejected = (
        "learner_state_graph_version_mismatch" in plan.get("warnings", [])
        and any(action.get("target_node_id") == "versioned-skill" for action in plan.get("actions", []))
        and "ledger_graph_version_mismatch" in rank.get("warnings", [])
        and item.get("ranking", {}).get("signals", {}).get("foundation_fit") == 0.0
    )
    return {
        "scenario": "stale_ledger_after_graph_scope_version_change",
        "ledger_version": ledger.get("graph_version"),
        "current_graph_version": current.get("version"),
        "old_verified_state_retained_in_ledger": _target_state(ledger, "versioned-skill"),
        "planner_warnings": plan.get("warnings", []),
        "planner_has_nonverified_fallback_action": any(action.get("target_node_id") == "versioned-skill" for action in plan.get("actions", [])),
        "resource_warnings": rank.get("warnings", []),
        "resource_foundation_fit": item.get("ranking", {}).get("signals", {}).get("foundation_fit"),
        "status": "measured_pass" if rejected else "measured_fail",
        "interpretation": "Both consumers reject the stale verified projection; the event remains in the old ledger history.",
    }


def run(payload: Mapping[str, Any]) -> dict[str, Any]:
    scope_fixture = payload.get("scope_fixture")
    memory_fixture = payload.get("memory_fixture")
    if not isinstance(scope_fixture, Mapping) or not isinstance(memory_fixture, Mapping):
        raise ValueError("worker input requires scope_fixture and memory_fixture objects")
    cases = scope_fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("scope_fixture.cases must be non-empty")
    results = [_scope_case_result(case) for case in cases]
    by_axis: dict[str, dict[str, Any]] = {}
    for axis in sorted({str(case.get("axis")) for case in cases}):
        axis_rows = [row for row in results if row["axis"] == axis]
        by_axis[axis] = {
            "status": "measured",
            "case_count": len(axis_rows),
            "passed_case_count": sum(row["status"] == "measured_pass" for row in axis_rows),
            "failed_case_count": sum(row["status"] == "measured_fail" for row in axis_rows),
            "cases": axis_rows,
            "one_factor_change_only": all(row["only_scope_map_aliases_changed"] for row in axis_rows) if axis == "explicit_mapping" else True,
            "interpretation": "isolated rule ablation" if axis != "explicit_mapping" else "explicit allowlist pair plus revoked-mapping negative control",
        }
    pipeline_cases: list[dict[str, Any]] = []
    for case in memory_fixture.get("cases", []):
        execution = case.get("execution") if isinstance(case, Mapping) else None
        if not isinstance(execution, Mapping):
            raise ValueError("memory pipeline fixture case has no execution")
        graphs = execution.get("current_graphs")
        if not isinstance(graphs, list) or not graphs:
            graph = execution.get("current_graph")
            graphs = [graph] if isinstance(graph, Mapping) else []
        for graph in graphs:
            if isinstance(graph, Mapping):
                pipeline_cases.append(_pipeline_case(str(case.get("case_id")), execution, graph))
    stale = _stale_version_pipeline()
    requirements = {
        "unmapped": any(row["case_id"] == "memory-same-title-cross-domain" and row["target_evidence_status"] == "unknown" for row in pipeline_cases),
        "unknown": any(row["case_id"] == "memory-conflicting-event-id" and row["target_evidence_status"] == "unknown" for row in pipeline_cases),
        "assisted_and_helped_answer": any(row["case_id"] == "memory-helped-success" and row["target_evidence_status"] == "assisted_performance" for row in pipeline_cases),
        "correction": any(row["case_id"] == "memory-later-correction" and row["target_evidence_status"] == "self_reported" for row in pipeline_cases),
        "correction_keeps_superseded_history": any(row["case_id"] == "memory-later-correction" and {item["event_id"] for item in row["ledger_events"]} >= {"event-old", "event-correction"} and any(item["event_id"] == "event-old" and item["effective"] is False for item in row["ledger_events"]) for row in pipeline_cases),
        "rollback_history": any(row["case_id"] == "memory-graph-rollback-preserves-evidence" and row["target_event_refs"] for row in pipeline_cases),
        "history_cutoff": any(row["case_id"] == "memory-history-cutoff" and not ({"evt-sequence-late", "evt-future", "evt-recorded-late"} & {item["event_id"] for item in row["ledger_events"]}) for row in pipeline_cases),
        "revoked_mapping_keeps_source_history": any(row["case_id"] == "revoked-cross-goal-mapping" and row["target_evidence_status"] == "unknown" and row["target_event_refs"] == [] for row in results),
        "version_change_rejected_by_both_consumers": stale["status"] == "measured_pass",
    }
    all_normal_versions_match = all(row["same_ledger_graph_version"] and row["same_history_cutoff_snapshot"] for row in pipeline_cases)
    all_pipeline_rows_pass = all(row["status"] == "measured_pass" for row in pipeline_cases)
    failures = [row for row in results if row["status"] != "measured_pass"]
    failures.extend({"case_id": row["case_id"], "status": row["status"]} for row in pipeline_cases if row["status"] != "measured_pass")
    failures.extend({"requirement": key, "status": "measured_fail"} for key, passed in requirements.items() if not passed)
    if not all_normal_versions_match:
        failures.append({"requirement": "same_graph_version_and_history_cutoff_for_ledger_planner_resource", "status": "measured_fail"})
    if stale["status"] != "measured_pass":
        failures.append({"case_id": stale["scenario"], "status": stale["status"]})
    return {
        "report_version": "capability-scope-isolated-report-v1",
        "status": "completed" if not failures else "completed_with_failures",
        "isolated_worker_process": True,
        "scope_fixture_id": scope_fixture.get("dataset_id"),
        "scope_cases": results,
        "ablations": by_axis,
        "pipeline": {
            "status": "measured" if all_pipeline_rows_pass and all_normal_versions_match else "measured_fail",
            "case_count": len(pipeline_cases),
            "all_same_graph_version": all_normal_versions_match,
            "all_consumers_received_same_ledger_and_graph_object": all(row["same_ledger_and_graph_objects_passed_to_consumers"] and row["state_and_graph_unchanged_by_consumers"] for row in pipeline_cases),
            "lifecycle_requirements": requirements,
            "cases": pipeline_cases,
            "stale_version_case": stale,
            "interpretation": "The exact same ledger and graph objects are provided to planner and ranker. These are synthetic software integration cases, not learning outcomes.",
        },
        "failures": failures,
        "model_calls": 0,
        "search_calls": 0,
        "database_calls": 0,
        "provider_fallbacks": 0,
    }


if __name__ == "__main__":
    request = json.loads(sys.stdin.read())
    result = run(request)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    raise SystemExit(1 if result["failures"] else 0)
