"""Run paired offline planning ranking and prerequisite-route evaluation."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
for path in (REPO_ROOT / "algorithms", REPO_ROOT / "algorithms" / "src", REPO_ROOT / "algorithms" / "baselines"):
    sys.path.insert(0, str(path))

from evaluation.core import budget_select_candidates, candidate_selection_metrics, safe_rate  # noqa: E402
from evaluation.reporting import write_run_report  # noqa: E402
from planning_relevance_greedy import METHOD_VERSION as GREEDY_METHOD_VERSION  # noqa: E402
from planning_relevance_greedy import action_costs, goal_relevance_order  # noqa: E402
from skillsmap_algorithms.planning import api as planning_api  # noqa: E402
from skillsmap_algorithms.planning.api import METHOD_VERSION, plan_next_actions  # noqa: E402


FIXTURE_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-planning-ranking-v2.json"
CONFIG_PATH = REPO_ROOT / "algorithms" / "configs" / "planning-ranking-v2.json"
HISTORICAL_CORE_REPORT_PATH = REPO_ROOT / "artifacts" / "reports" / "20261011-021225-member-b-core-benchmark" / "report.json"
CURRENT = "transparent_current"
GREEDY = "same_hard_constraints_goal_relevance_greedy"
ABLATION = "transparent_without_evidence_gap"
METHODS = (CURRENT, GREEDY, ABLATION)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def validate_fixture(fixture: Mapping[str, Any]) -> list[str]:
    failures: list[str] = []
    provenance = fixture.get("label_provenance")
    if not isinstance(provenance, Mapping) or provenance.get("kind") != "author_simulated_expected_relevance":
        failures.append("invalid_or_missing_label_provenance")
    cases = fixture.get("scenarios")
    if not isinstance(cases, list) or not cases:
        return failures + ["scenarios_missing_or_empty"]
    policy = fixture.get("split_policy") if isinstance(fixture.get("split_policy"), Mapping) else {}
    family_to_split: dict[str, str] = {}
    for split in ("development", "validation", "holdout"):
        for family in policy.get(f"{split}_families", []):
            if not isinstance(family, str) or not family:
                failures.append(f"invalid_family:{split}")
                continue
            if family in family_to_split:
                failures.append(f"family_crosses_splits:{family}")
            family_to_split[family] = split
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, Mapping):
            failures.append("scenario_must_be_object")
            continue
        case_id = str(case.get("case_id", ""))
        family = str(case.get("case_family", ""))
        split = str(case.get("split", ""))
        if not case_id or case_id in seen:
            failures.append(f"case_id_missing_or_duplicate:{case_id}")
        seen.add(case_id)
        if family_to_split.get(family) != split:
            failures.append(f"case_family_split_mismatch:{case_id}:{family}:{split}")
        if split not in {"development", "validation", "holdout"}:
            failures.append(f"invalid_split:{case_id}:{split}")
        if case.get("case_role") not in {"ranking", "route_resolution", "boundary"}:
            failures.append(f"invalid_case_role:{case_id}")
        if not isinstance(case.get("context"), Mapping):
            failures.append(f"context_missing:{case_id}")
        if case.get("case_role") == "ranking":
            if not isinstance(case.get("relevant_target_node_ids"), list):
                failures.append(f"relevance_labels_missing:{case_id}")
    return failures


def _target_ids_for_actions(action_ids: Sequence[str], actions: Sequence[Mapping[str, Any]], kind: str | None = None) -> list[str]:
    action_by_id = {str(action.get("action_id")): action for action in actions if action.get("action_id")}
    found: list[str] = []
    for action_id in action_ids:
        action = action_by_id.get(str(action_id))
        if not action or (kind and action.get("kind") != kind):
            continue
        target_id = action.get("target_node_id")
        if target_id:
            found.append(str(target_id))
    return list(dict.fromkeys(found))


def _method_result(
    method_id: str,
    order: Sequence[str],
    actions: Sequence[Mapping[str, Any]],
    budgets: Mapping[str, Any],
    case: Mapping[str, Any],
    *,
    pool_hash: str,
    input_hash: str,
    planner_elapsed: float,
    ranking_elapsed: float,
) -> dict[str, Any]:
    costs = action_costs(list(actions))
    selected = budget_select_candidates(order, costs, budgets)
    selected_ids = selected["selected_candidate_ids"]
    all_target_ids = _target_ids_for_actions(selected_ids, actions)
    learn_target_ids = _target_ids_for_actions(selected_ids, actions, "learn")
    check_target_ids = _target_ids_for_actions(selected_ids, actions, "check")
    relevant = [str(item) for item in case.get("relevant_target_node_ids", [])]
    pool_target_ids = list(dict.fromkeys(str(item.get("target_node_id")) for item in actions if item.get("target_node_id")))
    action_coverage = candidate_selection_metrics(all_target_ids, pool_target_ids, relevant, case.get("excluded_target_node_ids", []))
    required = [str(item) for item in case.get("necessary_prerequisite_node_ids", [])]
    learn_hits = sorted(set(required).intersection(learn_target_ids))
    any_action_hits = sorted(set(required).intersection(all_target_ids))
    return {
        "status": "measured",
        "method_version": {
            CURRENT: METHOD_VERSION,
            GREEDY: GREEDY_METHOD_VERSION,
            ABLATION: METHOD_VERSION,
        }[method_id],
        "candidate_order": list(order),
        "candidate_action_ids": [str(item["action_id"]) for item in actions],
        "selected_action_ids": selected_ids,
        "selected_target_node_ids": all_target_ids,
        "selected_learning_node_ids": learn_target_ids,
        "selected_check_node_ids": check_target_ids,
        "budget_selection": selected,
        "metrics": {
            "action_target_coverage": action_coverage["target_relevant_recall"],
            "learning_target_coverage": safe_rate(len(learn_hits), len(required), "no required prerequisite labels"),
            "prerequisite_action_coverage": safe_rate(len(any_action_hits), len(required), "no required prerequisite labels"),
            "relevant_selected_target_ids": action_coverage["relevant_selected_ids"],
            "omitted_required_prerequisite_node_ids": sorted(set(required).difference(any_action_hits)),
            "omitted_required_learning_node_ids": sorted(set(required).difference(learn_hits)),
            "budget_overrun": not selected["compliant"],
            "selected_count": selected["selected_candidate_ids"].__len__(),
            "out_of_scope_candidate_ids": action_coverage["out_of_scope_candidate_ids"],
            "label_status": "author_simulated_pending_independent_review",
        },
        "comparison_input_sha256": input_hash,
        "candidate_pool_sha256": pool_hash,
        "budgets": dict(budgets),
        "elapsed_seconds": {
            "shared_hard_constraint_projection": planner_elapsed,
            "ranking_and_selection": ranking_elapsed,
            "total_attributed": round(planner_elapsed + ranking_elapsed, 8),
        },
        "calls": {"shared_planner_projection": 1, "ranking": 1, "budget_selector": 1, "model": 0, "search": 0, "http": 0, "retry": 0},
        "enumeration_count": 0,
    }


def _run_case(case: Mapping[str, Any]) -> dict[str, Any]:
    context = copy.deepcopy(dict(case["context"]))
    started = time.perf_counter()
    current_plan = plan_next_actions(context)
    planner_elapsed = round(time.perf_counter() - started, 8)
    current_actions = [item for item in current_plan.get("actions", []) if isinstance(item, Mapping) and item.get("action_id")]
    current_by_id = {str(item["action_id"]): item for item in current_actions}
    budgets = context.get("budgets") if isinstance(context.get("budgets"), Mapping) else {}
    current_pool_projection = [
        {key: item.get(key) for key in ("action_id", "kind", "target_node_id", "estimated_minutes", "system_calls", "estimated_new_nodes")}
        for item in sorted(current_actions, key=lambda item: str(item.get("action_id")))
    ]
    pool_hash = _digest(current_pool_projection)
    input_hash = _digest({"context": context, "planner_method_version": current_plan.get("method_version"), "labels": case.get("relevant_target_node_ids", [])})

    started = time.perf_counter()
    current_order = [str(item["action_id"]) for item in current_actions]
    current_order_elapsed = round(time.perf_counter() - started, 8)
    started = time.perf_counter()
    greedy_order = goal_relevance_order(current_actions)
    greedy_elapsed = round(time.perf_counter() - started, 8)

    with mock.patch.dict(planning_api.DEFAULT_WEIGHTS, {"evidence_gap": 0.0}):
        started = time.perf_counter()
        ablated_plan = plan_next_actions(copy.deepcopy(context))
        ablation_elapsed = round(time.perf_counter() - started, 8)
    ablated_actions = [item for item in ablated_plan.get("actions", []) if isinstance(item, Mapping) and item.get("action_id")]
    ablated_projection = [
        {key: item.get(key) for key in ("action_id", "kind", "target_node_id", "estimated_minutes", "system_calls", "estimated_new_nodes")}
        for item in sorted(ablated_actions, key=lambda item: str(item.get("action_id")))
    ]
    same_pool = _digest(ablated_projection) == pool_hash
    if not same_pool:
        raise ValueError(f"ablation_changed_hard_filtered_candidate_pool:{case.get('case_id')}")
    ablated_order = [str(item["action_id"]) for item in ablated_actions]

    orders = {CURRENT: current_order, GREEDY: greedy_order, ABLATION: ablated_order}
    rank_times = {CURRENT: current_order_elapsed, GREEDY: greedy_elapsed, ABLATION: 0.0}
    method_outputs = {
        method_id: _method_result(
            method_id, orders[method_id], current_actions, budgets, case,
            pool_hash=pool_hash, input_hash=input_hash, planner_elapsed=planner_elapsed,
            ranking_elapsed=rank_times[method_id],
        )
        for method_id in METHODS
    }
    relevant = [str(item) for item in case.get("relevant_target_node_ids", [])]
    expected_frontier = [str(item) for item in case.get("expected_feasible_frontier_node_ids", [])]
    actual_frontier = list(dict.fromkeys(
        str(item.get("target_node_id")) for item in current_actions
        if item.get("kind") == "learn" and item.get("target_node_id")
    ))
    role = case.get("case_role")
    failures: list[dict[str, Any]] = []
    if case.get("expected_positive_action") is True and not current_actions:
        failures.append({"failure_class": "unexpected_no_executable_candidate", "expected": "at least one feasible action"})
    if role in {"route_resolution", "boundary"} and actual_frontier != expected_frontier:
        failures.append({"failure_class": "prerequisite_route_mismatch", "expected_frontier": expected_frontier, "actual_frontier": actual_frontier})
    required = [str(item) for item in case.get("necessary_prerequisite_node_ids", [])]
    for method_id, method in method_outputs.items():
        if not method["budget_selection"]["compliant"]:
            failures.append({"failure_class": "budget_overrun", "method": method_id})
        if method["candidate_pool_sha256"] != pool_hash:
            failures.append({"failure_class": "candidate_pool_mismatch", "method": method_id})
    action_target_ids = [str(item.get("target_node_id")) for item in current_actions if item.get("target_node_id")]
    return {
        "case_id": case.get("case_id"),
        "case_family": case.get("case_family"),
        "split": case.get("split"),
        "case_role": role,
        "review_status": case.get("review_status", "pending_independent_domain_review"),
        "rationale": case.get("rationale"),
        "input_sha256": input_hash,
        "candidate_pool_sha256": pool_hash,
        "same_hard_filtered_candidate_pool_for_all_methods": same_pool and all(item["candidate_pool_sha256"] == pool_hash for item in method_outputs.values()),
        "same_input_and_budget_for_all_methods": all(item["comparison_input_sha256"] == input_hash and item["budgets"] == dict(budgets) for item in method_outputs.values()),
        "input_snapshot": context,
        "planner_projection": current_plan,
        "planner_ablation_projection": ablated_plan,
        "candidate_action_ids": [str(item["action_id"]) for item in current_actions],
        "candidate_target_node_ids": list(dict.fromkeys(action_target_ids)),
        "relevant_target_node_ids": relevant,
        "necessary_prerequisite_node_ids": required,
        "expected_feasible_frontier_node_ids": expected_frontier,
        "actual_feasible_frontier_node_ids": actual_frontier,
        "blocked_candidates": current_plan.get("blocked_candidates", []),
        "expected_blocker": case.get("expected_blocker"),
        "dead_end": not bool(current_actions),
        "unexecutable_reason_codes": sorted({
            str(code)
            for item in current_plan.get("blocked_candidates", []) if isinstance(item, Mapping)
            for code in item.get("reason_codes", []) if isinstance(code, str)
        } | {
            str(item.get("reason_code")) for item in current_plan.get("blocked_candidates", [])
            if isinstance(item, Mapping) and item.get("reason_code")
        }),
        "methods": method_outputs,
        "paired_selected_action_differences": {
            method_id: sorted(set(method_outputs[CURRENT]["selected_action_ids"]) ^ set(method_outputs[method_id]["selected_action_ids"]))
            for method_id in (GREEDY, ABLATION)
        },
        "cost": {"planner_projections": 2, "ranking_calls": 3, "budget_selector_calls": 3, "enumerated_routes": 0, "model_calls": 0, "search_calls": 0, "http_requests": 0, "retry_count": 0},
        "elapsed_seconds": {"current_projection": planner_elapsed, "evidence_gap_ablation_projection": ablation_elapsed},
        "failures": failures,
        "label_status": "author_simulated_pending_independent_review" if role == "ranking" else "author_authored_route_expectation_pending_review",
    }


def _aggregate(cases: Sequence[Mapping[str, Any]], selected_splits: Sequence[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for split in selected_splits:
        all_split = [case for case in cases if case["split"] == split]
        ranking = [case for case in all_split if case["case_role"] == "ranking"]
        row: dict[str, Any] = {"ranking_case_count": len(ranking), "route_case_count": sum(case["case_role"] == "route_resolution" for case in all_split), "boundary_case_count": sum(case["case_role"] == "boundary" for case in all_split), "methods": {}}
        for method_id in METHODS:
            method_rows = [case["methods"][method_id] for case in ranking]
            row["methods"][method_id] = {
                metric: safe_rate(
                    sum(item["metrics"][metric]["numerator"] for item in method_rows if item["metrics"][metric]["status"] == "measured"),
                    sum(item["metrics"][metric]["denominator"] for item in method_rows if item["metrics"][metric]["status"] == "measured"),
                    "no labelled planning targets",
                )
                for metric in ("action_target_coverage", "learning_target_coverage", "prerequisite_action_coverage")
            }
            row["methods"][method_id]["budget_overrun_cases"] = {
                "value": sum(item["metrics"]["budget_overrun"] for item in method_rows),
                "status": "measured",
                "numerator": sum(item["metrics"]["budget_overrun"] for item in method_rows),
                "denominator": len(method_rows),
            }
        result[split] = row
    return result


def _paired(cases: Sequence[Mapping[str, Any]], left: str, right: str) -> dict[str, Any]:
    rows = [case for case in cases if case["case_role"] == "ranking"]
    result: dict[str, Any] = {}
    for metric in ("action_target_coverage", "learning_target_coverage", "prerequisite_action_coverage"):
        deltas: list[float] = []
        wins = ties = losses = skipped = 0
        for case in rows:
            a = case["methods"][left]["metrics"][metric]
            b = case["methods"][right]["metrics"][metric]
            if a["status"] != "measured" or b["status"] != "measured":
                skipped += 1
                continue
            delta = float(a["value"]) - float(b["value"])
            deltas.append(delta)
            if delta > 1e-12:
                wins += 1
            elif delta < -1e-12:
                losses += 1
            else:
                ties += 1
        result[metric] = {"left_method": left, "right_method": right, "mean_paired_delta": sum(deltas) / len(deltas) if deltas else None, "positive_cases": wins, "ties": ties, "negative_cases": losses, "not_applicable_pairs": skipped, "paired_case_denominator": len(deltas), "status": "measured" if deltas else "not_applicable"}
    return result


def historical_six_case_diagnostic(path: Path = HISTORICAL_CORE_REPORT_PATH) -> dict[str, Any]:
    if not path.is_file():
        return {"status": "not_run", "reason": "historical_core_report_missing", "cases": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        section = payload["planning_same_constraints_ranking_comparison"]
        result = []
        explanations = {
            "actual-diagnostic-normal": "Three 1-minute checks fit before one 4-minute learning action under an 8-minute budget. The ranking labels count a check's node as covered; learning-only coverage exposes the remaining teaching gap.",
            "goal-boundary-exclusion": "The boundary node is rejected before ranking. Remaining choice differences are ranking/tie-break effects under the same pool, not a boundary-gate difference.",
            "insufficient-three-budget": "Zero time, call, and node budgets leave no feasible action; both methods select none. This is an expected budget block, not a planner runtime failure.",
            "independently-verified-capability": "The verified foundation is removed from required learning. The remaining action choice is constrained by the same cumulative budget; any check-target coverage is distinct from a learn action.",
            "declined-diagnostic-fallback": "The declined check is removed while learning fallbacks remain. The time budget admits only two of three prerequisite targets, producing the same 2/3 target coverage under both rankers.",
            "high-risk-evidence-insufficient": "The high-risk practice action is correctly blocked for missing evidence; the only executable selected action is its required foundation.",
        }
        for case in section.get("cases", []):
            actions = {str(item.get("action_id")): item for item in case.get("planner_projection_output", {}).get("actions", []) if isinstance(item, Mapping) and item.get("action_id")}
            labels = [str(item) for item in case.get("labels", {}).get("relevant_target_node_ids", [])]
            methods = {}
            for method_id, value in case.get("methods", {}).items():
                selected = [str(item) for item in value.get("selected_action_ids", [])]
                learn_nodes = list(dict.fromkeys(str(actions[item].get("target_node_id")) for item in selected if item in actions and actions[item].get("kind") == "learn" and actions[item].get("target_node_id")))
                action_nodes = list(dict.fromkeys(str(actions[item].get("target_node_id")) for item in selected if item in actions and actions[item].get("target_node_id")))
                methods[method_id] = {
                    "selected_action_ids": selected,
                    "selected_target_node_ids": action_nodes,
                    "selected_learning_node_ids": learn_nodes,
                    "missed_relevant_target_ids_by_any_action": sorted(set(labels).difference(action_nodes)),
                    "missed_relevant_target_ids_by_learning_only": sorted(set(labels).difference(learn_nodes)),
                    "target_recall_proxy": value.get("metrics", {}).get("target_relevant_recall"),
                    "rejected_by_common_budget": value.get("budget_selection", {}).get("rejected_candidates", []),
                }
            result.append({
                "scenario_id": case.get("scenario_id"),
                "historical_method_version": case.get("planner_method_version"),
                "candidate_pool_sha256": case.get("feasible_pool_sha256"),
                "budgets": case.get("budgets"),
                "relevant_target_ids": labels,
                "methods": methods,
                "cause_and_proxy_alignment": explanations.get(case.get("scenario_id"), "Budget, hard-filter, or score proxy details are reported from the stored case output."),
                "review_status": "historical_synthetic_pending_expert_review",
            })
        return {
            "status": "historical_case_diagnostic",
            "source_report": str(path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "freshly_rerun": False,
            "case_count": len(result),
            "cases": result,
            "metric_caveat": "Stored target recall is action-target coverage, not proof that a prerequisite was learned; separate learn-only coverage is derived from the stored action records.",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "invalid_historical_report", "reason": f"{type(exc).__name__}: {exc}", "cases": []}


def evaluate_fixture(fixture: Mapping[str, Any], selected_splits: Sequence[str] | None = None) -> dict[str, Any]:
    problems = validate_fixture(fixture)
    if problems:
        raise ValueError("invalid_planning_fixture:" + ",".join(problems))
    allowed = ("development", "validation", "holdout")
    splits = tuple(selected_splits or allowed)
    if not splits or any(item not in allowed for item in splits) or len(set(splits)) != len(splits):
        raise ValueError("selected_splits_must_be_unique_nonempty_subset")
    started = time.perf_counter()
    cases = [_run_case(case) for case in fixture["scenarios"] if case["split"] in splits]
    failures = [{"case_id": case["case_id"], **failure} for case in cases for failure in case["failures"]]
    return {
        "run_status": "measured_with_failures" if failures else "measured",
        "dataset_id": fixture.get("dataset_id"),
        "dataset_version": fixture.get("dataset_version"),
        "selected_splits": list(splits),
        "method_versions": {CURRENT: METHOD_VERSION, GREEDY: GREEDY_METHOD_VERSION, ABLATION: METHOD_VERSION},
        "comparison_policy": fixture.get("comparison_policy"),
        "cases": cases,
        "ranking_case_count": sum(case["case_role"] == "ranking" for case in cases),
        "route_case_count": sum(case["case_role"] == "route_resolution" for case in cases),
        "boundary_case_count": sum(case["case_role"] == "boundary" for case in cases),
        "split_aggregates": _aggregate(cases, splits),
        "paired_comparisons": {
            "transparent_vs_same_constraint_greedy": _paired(cases, CURRENT, GREEDY),
            "transparent_vs_without_evidence_gap": _paired(cases, CURRENT, ABLATION),
        },
        "historical_six_case_diagnostic": historical_six_case_diagnostic(),
        "failure_count": len(failures),
        "failures": failures,
        "elapsed_seconds": round(time.perf_counter() - started, 8),
        "cost": {"planner_projection_calls": len(cases) * 2, "baseline_ranking_calls": len(cases), "ablation_projection_calls": len(cases), "budget_selector_calls": len(cases) * 3, "route_enumerations": 0, "model_calls": 0, "search_calls": 0, "http_requests": 0, "retry_count": 0, "token_cost": {"value": None, "status": "not_measured"}},
        "label_provenance": copy.deepcopy(fixture.get("label_provenance", {})),
        "limitations": ["All labels and route expectations are authored synthetic cases pending independent review.", "Action-target coverage and proxy score are not learning gain, mastery, or user effectiveness.", "No extra lookahead, model call, search, HTTP access, or route enumeration was used."],
    }


def run_benchmark(fixture_path: Path = FIXTURE_PATH, config_path: Path = CONFIG_PATH, selected_splits: Sequence[str] | None = None) -> tuple[dict[str, Any], Path]:
    fixture_path, config_path = Path(fixture_path), Path(config_path)
    fixture_path = fixture_path if fixture_path.is_absolute() else REPO_ROOT / fixture_path
    config_path = config_path if config_path.is_absolute() else REPO_ROOT / config_path
    fixture_path, config_path = fixture_path.resolve(), config_path.resolve()
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("ranking_methods") != list(METHODS):
        raise ValueError("planning_v2_config_methods_do_not_match_runner")
    if not isinstance(config.get("frozen_weights"), Mapping) or dict(config["frozen_weights"]) != dict(planning_api.DEFAULT_WEIGHTS):
        raise ValueError("planning_v2_frozen_weights_do_not_match_current_planner")
    if config.get("ablation_factor") != "evidence_gap_weight" or config.get("ablation_value") != 0.0:
        raise ValueError("planning_v2_ablation_must_change_only_evidence_gap_weight_to_zero")
    limits = config.get("limits") if isinstance(config.get("limits"), Mapping) else {}
    if any(limits.get(key) != 0 for key in ("search_calls", "model_calls", "http_requests", "retry_count")):
        raise ValueError("planning_v2_must_remain_offline_with_zero_external_calls")
    result = evaluate_fixture(fixture, selected_splits)
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S") + "Z-planning-benchmark-" + uuid.uuid4().hex[:8]
    sources = {
        "fixture": fixture_path, "config": config_path, "runner": Path(__file__),
        "planner": REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "planning" / "api.py",
        "greedy_baseline": REPO_ROOT / "algorithms" / "baselines" / "planning_relevance_greedy.py",
        "metric_implementation": REPO_ROOT / "algorithms" / "evaluation" / "core.py",
        "historical_core_report": HISTORICAL_CORE_REPORT_PATH,
    }
    report = {
        "run_id": run_id,
        "experiment_namespace": "member_b_planning_ranking",
        "run_kind": "offline_paired_planning_ranking_and_route_benchmark",
        "created_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "run_status": result["run_status"],
        "failure_count": result["failure_count"],
        "failures": result["failures"],
        "config_id": config.get("config_id"),
        "config_version": config.get("config_version"),
        "config_path": str(config_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "data_id": fixture.get("dataset_id"),
        "data_version": fixture.get("dataset_version"),
        "data_path": str(fixture_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "data_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
        "source_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in sources.items() if path.is_file()},
        "environment": {"python_version": sys.version, "python_executable": sys.executable, "platform": platform.platform()},
        "method_versions": result["method_versions"],
        "comparison_policy": result["comparison_policy"],
        "selected_splits": result["selected_splits"],
        "ranking_case_count": result["ranking_case_count"],
        "route_case_count": result["route_case_count"],
        "boundary_case_count": result["boundary_case_count"],
        "cases": result["cases"],
        "split_aggregates": result["split_aggregates"],
        "paired_comparisons": result["paired_comparisons"],
        "historical_six_case_diagnostic": result["historical_six_case_diagnostic"],
        "elapsed_seconds": result["elapsed_seconds"],
        "cost": result["cost"],
        "label_provenance": result["label_provenance"],
        "limitations": result["limitations"],
    }
    output = write_run_report(REPO_ROOT / "artifacts" / "reports", run_id, report)
    return report, output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE_PATH)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--splits", nargs="+", choices=("development", "validation", "holdout"), default=["development", "validation", "holdout"])
    args = parser.parse_args(argv)
    try:
        report, output = run_benchmark(args.fixture, args.config, args.splits)
    except Exception as exc:
        print(json.dumps({"run_status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    print(json.dumps({"run_id": report["run_id"], "report": str(output), "run_status": report["run_status"], "failure_count": report["failure_count"], "case_count": len(report["cases"]), "paired_comparisons": report["paired_comparisons"], "cost": report["cost"]}, ensure_ascii=False, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
