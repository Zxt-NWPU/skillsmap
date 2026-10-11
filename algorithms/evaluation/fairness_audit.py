"""Audit cached experiment evidence without rerunning or rescoring peer methods.

This module only checks report provenance, paired case coverage, and whether
independent review evidence is present. It never treats a model response as a
reference answer and never recomputes an owner's task metrics.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


REPO_ROOT = Path(__file__).resolve().parents[2]
GOAL_METHODS = (
    "rules_full_history",
    "rules_last_turn_only",
    "bounded_glm_full_history",
)


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _report_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _goal_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    rows = report.get("rows")
    if not isinstance(rows, list):
        return {"status": "invalid_report", "issues": ["rows_not_list"]}

    rows_by_method: dict[str, list[Mapping[str, Any]]] = {method: [] for method in GOAL_METHODS}
    for row in rows:
        if isinstance(row, Mapping) and row.get("method") in rows_by_method:
            rows_by_method[str(row["method"])].append(row)

    case_sets = {
        method: {str(row.get("case_id")) for row in method_rows if row.get("case_id") is not None}
        for method, method_rows in rows_by_method.items()
    }
    issues: list[str] = []
    missing_methods = [method for method, method_rows in rows_by_method.items() if not method_rows]
    if missing_methods:
        issues.append("missing_methods:" + ",".join(missing_methods))
    paired = bool(case_sets[GOAL_METHODS[0]]) and all(
        case_sets[method] == case_sets[GOAL_METHODS[0]] for method in GOAL_METHODS[1:]
    )
    if not paired:
        issues.append("method_case_sets_not_paired")

    reported_metrics = report.get("metrics")
    if not isinstance(reported_metrics, Mapping):
        reported_metrics = {}
        issues.append("metrics_not_object")

    method_summaries: dict[str, Any] = {}
    for method in GOAL_METHODS:
        method_rows = rows_by_method[method]
        has_input_per_row = [isinstance(row.get("input"), Mapping) for row in method_rows]
        summary = {
            "status": "historical_reported_result" if method_rows else "not_run",
            "case_count": len(case_sets[method]),
            "case_ids": sorted(case_sets[method]),
            "reported_aggregate": reported_metrics.get(method),
            "rows_with_persisted_method_input": sum(has_input_per_row),
            "rows_missing_method_input": len(method_rows) - sum(has_input_per_row),
            "model_call_count": len(method_rows) if method == "bounded_glm_full_history" else 0,
        }
        if method == "bounded_glm_full_history":
            provider_flags = [
                row.get("checks", {}).get("real_provider_succeeded")
                for row in method_rows
                if isinstance(row.get("checks"), Mapping)
                and isinstance(row.get("checks", {}).get("real_provider_succeeded"), bool)
            ]
            missing_provider_status = len(method_rows) - len(provider_flags)
            provider_failures = sum(flag is False for flag in provider_flags)
            all_rows_are_provider_successes = bool(method_rows) and (
                len(provider_flags) == len(method_rows)
                and all(flag is True for flag in provider_flags)
            )
            summary.update({
                "provider_success_rows": sum(flag is True for flag in provider_flags),
                "provider_failure_or_fallback_rows": provider_failures,
                "provider_status_missing_rows": missing_provider_status,
                "reported_aggregate_has_only_provider_success_outputs": all_rows_are_provider_successes,
                "provider_success_interpretation": (
                    "verified_success_for_every_row"
                    if all_rows_are_provider_successes
                    else "fallback_or_failed_rows_are_not_model_generation_success"
                    if provider_failures
                    else "not_verifiable_from_row_status"
                ),
            })
        else:
            summary["provider_success_rows"] = "not_applicable"
            summary["provider_failure_or_fallback_rows"] = "not_applicable"
            summary["provider_status_missing_rows"] = "not_applicable"
            summary["reported_aggregate_has_only_provider_success_outputs"] = "not_applicable"
        method_summaries[method] = summary

    call_rows = report.get("calls") if isinstance(report.get("calls"), list) else []
    token_totals = report.get("token_totals") if isinstance(report.get("token_totals"), Mapping) else {}
    aggregate_model_cost = {
        "model": report.get("model"),
        "configured_maximum_live_calls": report.get("maximum_live_calls", "not_reported"),
        "recorded_call_attempts_all_tasks": report.get("actual_model_call_attempts", len(call_rows)),
        "call_records": len(call_rows),
        "successful_call_records": sum(
            isinstance(call, Mapping) and call.get("status") == "success"
            for call in call_rows
        ),
        "maximum_output_token_caps_seen": sorted({
            call.get("maximum_output_tokens")
            for call in call_rows
            if isinstance(call, Mapping) and isinstance(call.get("maximum_output_tokens"), int)
        }),
        "call_purpose_attributed_per_record": all(
            isinstance(call, Mapping) and isinstance(call.get("purpose"), str)
            for call in call_rows
        ) if call_rows else False,
        "input_tokens_all_tasks": token_totals.get("input_tokens", "not_measured"),
        "output_tokens_all_tasks": token_totals.get("output_tokens", "not_measured"),
        "elapsed_seconds_all_tasks": round(sum(
            float(call.get("elapsed_seconds", 0))
            for call in call_rows
            if isinstance(call, Mapping) and isinstance(call.get("elapsed_seconds"), (int, float))
        ), 3) if call_rows else "not_measured",
        "retry_count": "not_reported_per_call",
        "cost_scope": "all recorded field and graph tasks; per-call purpose/case attribution is absent",
        "per_turn_cost_attributed": False,
        "per_turn_input_snapshot_available": bool(rows_by_method["bounded_glm_full_history"]) and all(
            isinstance(row.get("input"), Mapping) for row in rows_by_method["bounded_glm_full_history"]
        ),
        "interpretation": "historical aggregate cache audit only; not a fresh per-turn execution record",
    }

    return {
        "status": "historical_report_audited" if not issues else "incomplete_or_unpaired_report",
        "audit_kind": "historical_cache_only",
        "freshly_rerun": False,
        "label_origin": report.get("label_origin", "not_reported"),
        "independent_domain_labels": "pending_human_review",
        "model_output_is_ground_truth": False,
        "human_expert_label_count": 0,
        "paired_case_count": len(case_sets[GOAL_METHODS[0]]) if paired else 0,
        "paired_case_ids": sorted(case_sets[GOAL_METHODS[0]]) if paired else [],
        "same_case_ids_across_methods": paired,
        "input_and_budget_fairness": {
            "full_history_rules_vs_last_turn_rules": "same case IDs; the last-turn method intentionally drops turns, isolating history availability",
            "controlled_model_vs_full_history_rules": "same case IDs and authored invariants; the report does not persist each rule row input and does not establish matched compute or token budgets",
            "per_method_inputs_persisted": all(
                method_summaries[method]["rows_missing_method_input"] == 0 for method in GOAL_METHODS
            ),
            "output_invariants": ["at most three questions", "explicit evidence offsets resolve", "no automatic confirmation"],
            "family_split_reported": False,
            "interpretation": "paired behavior-invariant comparison only; not semantic accuracy or a generalization estimate",
        },
        "methods": method_summaries,
        "model_cost": aggregate_model_cost,
        "limitations": [
            "The repository-authored checks are not independent domain judgments.",
            "A model proposal is an evaluated output, never its own correctness label.",
            "The historical report does not include case-family split assignments or source/config hashes.",
            "The aggregate token and latency totals combine goal-field and graph tasks.",
        ],
        "issues": issues,
    }


def _graph_review_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    cases = report.get("domain_cases")
    if not isinstance(cases, list):
        return {"status": "not_run", "reason": "cached report contains no graph candidates"}

    rows: list[dict[str, Any]] = []
    structural_passes = 0
    claim_slots = 0
    populated_decisions = 0
    semantic_statuses: dict[str, int] = {}
    for row in cases:
        if not isinstance(row, Mapping):
            continue
        candidate = row.get("candidate") if isinstance(row.get("candidate"), Mapping) else {}
        validation = candidate.get("validation") if isinstance(candidate.get("validation"), Mapping) else {}
        structural = row.get("structural", validation.get("structural", "not_reported"))
        semantic = row.get("semantic", validation.get("semantic", "not_reported"))
        structural_passes += int(structural == "passed")
        semantic_statuses[str(semantic)] = semantic_statuses.get(str(semantic), 0) + 1
        package = row.get("review_package") if isinstance(row.get("review_package"), Mapping) else {}
        slots = package.get("decision_template") if isinstance(package.get("decision_template"), list) else []
        claim_slots += len(slots)
        populated_decisions += sum(
            isinstance(item, Mapping) and item.get("decision") is not None
            for item in slots
        )
        rows.append({
            "case_id": row.get("case_id"),
            "candidate_sha256": _digest(candidate) if candidate else None,
            "structural_validation": structural,
            "candidate_semantic_gate": semantic,
            "claim_decision_slots": len(slots),
            "submitted_claim_decisions": sum(
                isinstance(item, Mapping) and item.get("decision") is not None
                for item in slots
            ),
            "domain_quality": row.get("domain_quality", "not_reported"),
        })

    return {
        "status": "paired_candidates_found_review_not_run" if rows and populated_decisions == 0 else (
            "partial_review_evidence" if rows and populated_decisions < claim_slots else "review_evidence_present"
        ),
        "candidate_count": len(rows),
        "same_candidate_for_structure_and_review_package": True,
        "structural_validation": {
            "numerator": structural_passes,
            "denominator": len(rows),
            "status": "measured_software_validation" if rows else "not_applicable",
            "is_independent_semantic_truth": False,
        },
        "candidate_semantic_gate_statuses": semantic_statuses,
        "body_claim_review": {
            "status": "not_run" if populated_decisions == 0 else "partial_or_complete",
            "claim_decision_slots": claim_slots,
            "submitted_decisions": populated_decisions,
            "decision_coverage": {
                "numerator": populated_decisions,
                "denominator": claim_slots,
                "status": "pending_human_annotation" if populated_decisions == 0 else "measured_process_coverage",
            },
            "semantic_accuracy": "not_applicable" if populated_decisions == 0 else "not_computed_by_aggregator",
            "reason": "No independent reviewer decisions are present in the cached candidate packages." if populated_decisions == 0 else "The aggregator does not rescore reviewer decisions.",
        },
        "candidates": rows,
        "interpretation": "Structural validation and candidate-side semantic gate are not body-level independent review results.",
    }


def audit_extended_acceptance_report(path: Path) -> dict[str, Any]:
    """Summarize the specified cached report, preserving its historical status."""
    path = Path(path)
    if not path.is_file():
        return {"status": "not_run", "reason": "cached extended-acceptance report is absent", "path": _report_path(path)}
    raw = path.read_bytes()
    try:
        report = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {
            "status": "invalid_report",
            "path": _report_path(path),
            "report_sha256": hashlib.sha256(raw).hexdigest(),
            "reason": f"{type(exc).__name__}: {exc}",
        }
    if not isinstance(report, Mapping):
        return {"status": "invalid_report", "path": _report_path(path), "reason": "report_root_not_object"}
    goal = _goal_summary(report)
    graph = _graph_review_summary(report)
    invalid = goal.get("status") in {"invalid_report", "incomplete_or_unpaired_report"}
    return {
        "status": "invalid_report" if invalid else "historical_evidence_audited",
        "audit_kind": "historical_cache_only",
        "freshly_rerun": False,
        "source_report_path": _report_path(path),
        "source_report_sha256": hashlib.sha256(raw).hexdigest(),
        "source_report_model": report.get("model"),
        "source_report_call_count": report.get("actual_model_call_attempts", len(report.get("calls", [])) if isinstance(report.get("calls"), list) else "not_reported"),
        "source_report_search_calls": report.get("search_calls", "not_reported"),
        "goal_understanding": goal,
        "graph_candidate_review": graph,
    }
