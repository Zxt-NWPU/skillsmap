"""Offline paired resource ranking benchmark with family-disjoint synthetic cases."""

from __future__ import annotations

import argparse
import copy
import hashlib
import inspect
import json
import platform
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from unittest import mock
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[2]
for path in (
    REPO_ROOT / "algorithms",
    REPO_ROOT / "algorithms" / "src",
    REPO_ROOT / "algorithms" / "baselines",
):
    sys.path.insert(0, str(path))

from evaluation.reporting import write_run_report  # noqa: E402
from skillsmap_algorithms.resource_ranking import api as resource_api  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402
from resource_match import METHOD_VERSION as BASELINE_METHOD_VERSION  # noqa: E402
from resource_match import rank_resource_matches  # noqa: E402


FIXTURE_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-resource-ranking-v2.json"
V3_FIXTURE_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-resource-ranking-v3.json"
V3_CONFIG_PATH = REPO_ROOT / "algorithms" / "configs" / "graph-resource-ranking-v3.json"
V4_FIXTURE_PATH = REPO_ROOT / "data" / "fixtures" / "member-b-resource-ranking-v4.json"
V4_CONFIG_PATH = REPO_ROOT / "algorithms" / "configs" / "graph-resource-ranking-v4.json"
HISTORICAL_CORE_REPORT_PATH = (
    REPO_ROOT
    / "artifacts"
    / "reports"
    / "20261011-021225-member-b-core-benchmark"
    / "report.json"
)
RANKER_NAME = "transparent_resource_ranker"
BASELINE_NAME = "simple_explicit_mapping_scope_match"
ABLATION_NAME = "transparent_without_scope_coverage"
DIFFICULTY_ABLATION_NAME = "transparent_without_difficulty_preference"
ABLATION_FACTOR = "scope_coverage_weight"
ABLATION_POLICY = (
    "For the isolated arm only, patch the private scope coverage scorer to return zero. "
    "The public rank_resources signature, candidate validation, access admission, all "
    "other score weights, input, labels, and budgets remain identical."
)
INPUT_COMPARABILITY = {
    "matched": [
        "same original case and resource wrappers",
        "same production validation and access-admitted candidate occurrences",
        "same target node ID and target terms",
        "same relevance labels, top-k, and local call budget",
    ],
    "baseline_interface_limitations": [
        "The existing simple baseline accepts target_node_id and target_terms; it does not consume learner capability_state, resource prerequisite IDs, or user preferences.",
        "The current ranker may receive explicit difficulty and capability evidence that the simple baseline interface cannot consume. Comparisons therefore match raw/admitted candidates, labels, top-k, metric definitions and per-method call budget, but are not feature parity.",
    ],
}


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _resource_of(candidate: Any) -> Mapping[str, Any]:
    if not isinstance(candidate, Mapping):
        return {}
    resource = candidate.get("resource", candidate)
    return resource if isinstance(resource, Mapping) else {}


def _candidate_id(candidate: Any) -> str:
    return str(_resource_of(candidate).get("resource_id", ""))


def validate_fixture(fixture: Mapping[str, Any]) -> list[str]:
    failures: list[str] = []
    provenance = fixture.get("label_provenance")
    if not isinstance(provenance, Mapping) or provenance.get("kind") != "author_simulated_expected_relevance":
        failures.append("label_provenance_missing_or_invalid")
    if not isinstance(fixture.get("cases"), list) or not fixture["cases"]:
        return failures + ["cases_missing_or_empty"]
    split_policy = fixture.get("split_policy") if isinstance(fixture.get("split_policy"), Mapping) else {}
    declared_families: dict[str, str] = {}
    split_keys = {
        "development": "development_families",
        "validation": "validation_families",
        "holdout": "holdout_families",
    }
    for split, key in split_keys.items():
        families = split_policy.get(key, [])
        if not isinstance(families, list):
            failures.append(f"{key}_must_be_list")
            continue
        for family in families:
            if not isinstance(family, str) or not family:
                failures.append(f"{key}_contains_invalid_family")
                continue
            previous = declared_families.get(family)
            if previous is not None:
                failures.append(f"family_crosses_splits:{family}:{previous}:{split}")
            declared_families[family] = split

    seen_case_ids: set[str] = set()
    for case in fixture["cases"]:
        if not isinstance(case, Mapping):
            failures.append("case_must_be_object")
            continue
        case_id = str(case.get("case_id", ""))
        family = str(case.get("case_family", ""))
        split = str(case.get("split", ""))
        if not case_id or case_id in seen_case_ids:
            failures.append(f"case_id_missing_or_duplicate:{case_id}")
        seen_case_ids.add(case_id)
        if split not in split_keys:
            failures.append(f"invalid_split:{case_id}:{split}")
        if declared_families.get(family) != split:
            failures.append(f"case_family_split_mismatch:{case_id}:{family}:{split}")
        candidates = case.get("resources")
        if not isinstance(candidates, list):
            failures.append(f"resources_must_be_list:{case_id}")
            continue
        ids = {_candidate_id(item) for item in candidates}
        preferences = case.get("user_preferences", {})
        if not isinstance(preferences, Mapping):
            failures.append(f"user_preferences_must_be_object:{case_id}")
        elif any(preferences.get(key) for key in ("preferred_types", "preferred_platforms")) or (
            fixture.get("dataset_version") not in {"3.0.0", "4.0.0"} and preferences.get("preferred_difficulty")
        ):
            failures.append(f"baseline_does_not_consume_user_preferences:{case_id}")
        case_role = case.get("case_role", "ranking")
        if case_role not in {"ranking", "boundary"}:
            failures.append(f"invalid_case_role:{case_id}:{case_role}")
        top_k = case.get("top_k", 5)
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
            failures.append(f"invalid_top_k:{case_id}")
        if fixture.get("dataset_version") in {"3.0.0", "4.0.0"}:
            if top_k != 5:
                failures.append(f"v{fixture.get('dataset_version')}_top_k_not_frozen_at_5:{case_id}")
            for candidate in candidates:
                resource = _resource_of(candidate)
                host = urlparse(str(resource.get("url", ""))).hostname or ""
                if not host.endswith(".example.invalid"):
                    failures.append(f"versioned_url_not_synthetic:{case_id}:{resource.get('resource_id')}")
            if case_role == "ranking" and len(ids) <= top_k:
                failures.append(f"ranking_case_has_not_more_unique_candidates_than_top_k:{case_id}")
        labels = case.get("relevance")
        if not isinstance(labels, Mapping):
            failures.append(f"relevance_must_be_object:{case_id}")
            continue
        for resource_id, label in labels.items():
            if resource_id not in ids:
                failures.append(f"label_without_candidate:{case_id}:{resource_id}")
            if not isinstance(label, Mapping) or label.get("grade") not in {0, 1, 2, 3}:
                failures.append(f"invalid_relevance_grade:{case_id}:{resource_id}")
            if not isinstance(label, Mapping) or not isinstance(label.get("reason"), str) or not label.get("reason"):
                failures.append(f"label_reason_missing:{case_id}:{resource_id}")
    return failures


def _common_candidates(originals: Sequence[Any], accepted_items: Sequence[Any]) -> list[Any]:
    """Recover each accepted original wrapper once, preserving its adapter metadata."""
    selected: list[Any] = []
    used_indices: set[int] = set()
    for item in accepted_items:
        accepted_resource = _resource_of(item)
        match_index = next(
            (
                index
                for index, original in enumerate(originals)
                if index not in used_indices and dict(_resource_of(original)) == dict(accepted_resource)
            ),
            None,
        )
        if match_index is None:
            raise ValueError("accepted_resource_cannot_be_matched_to_original_input")
        used_indices.add(match_index)
        selected.append(copy.deepcopy(originals[match_index]))
    return selected


def _metric(value: float | None, numerator: float, denominator: float, reason: str | None = None) -> dict[str, Any]:
    if denominator == 0:
        return {"value": None, "status": "not_applicable", "numerator": numerator, "denominator": 0, "reason": reason or "zero_denominator"}
    return {"value": value, "status": "measured", "numerator": numerator, "denominator": denominator}


def _dcg(grades: Sequence[int]) -> float:
    from math import log2

    return sum(((2**grade) - 1) / log2(position + 2) for position, grade in enumerate(grades))


def resource_metrics(
    ranked: Sequence[Any],
    labels: Mapping[str, Any],
    eligible_ids: set[str],
    top_k: int,
) -> dict[str, Any]:
    grades = {str(resource_id): int(item["grade"]) for resource_id, item in labels.items()}
    raw_label_ids = set(grades)
    selected_ids = [_candidate_id(item) for item in ranked[:top_k]]
    slots = min(top_k, len(eligible_ids))
    relevant_selected = [resource_id for resource_id in selected_ids if grades.get(resource_id, 0) > 0]

    def view(population_ids: set[str]) -> dict[str, Any]:
        positive_ids = {resource_id for resource_id in population_ids if grades.get(resource_id, 0) > 0}
        hits = [resource_id for resource_id in relevant_selected if resource_id in population_ids]
        p = _metric(len(hits) / slots if slots else None, len(hits), slots, "no_admitted_recommendation_slots")
        r = _metric(len(hits) / len(positive_ids) if positive_ids else None, len(hits), len(positive_ids), "no_positive_labels_in_denominator")
        dcg_value = _dcg([grades.get(resource_id, 0) if resource_id in population_ids else 0 for resource_id in selected_ids])
        ideal = sorted((grades[resource_id] for resource_id in positive_ids), reverse=True)[:top_k]
        idcg_value = _dcg(ideal)
        ndcg = _metric(dcg_value / idcg_value if idcg_value else None, round(dcg_value, 10), round(idcg_value, 10), "no_positive_ideal_gain")
        return {
            "precision_at_k": p,
            "recall_at_k": r,
            "ndcg_at_k": ndcg,
            "positive_label_count": len(positive_ids),
        }

    return {
        "raw_candidate": view(raw_label_ids),
        "eligible_pool": view(raw_label_ids.intersection(eligible_ids)),
        "relevant_selected_ids": relevant_selected,
        "selected_ids": selected_ids,
        "top_k": top_k,
        "precision_denominator": slots,
        "raw_positive_label_denominator": sum(grades.get(resource_id, 0) > 0 for resource_id in raw_label_ids),
        "eligible_positive_label_denominator": sum(grades.get(resource_id, 0) > 0 for resource_id in raw_label_ids.intersection(eligible_ids)),
    }


def _run_case(case: Mapping[str, Any], *, require_more_than_top_k: bool) -> dict[str, Any]:
    context = {
        "target_node_id": case.get("target_node_id"),
        "target_node": copy.deepcopy(case.get("target_node", {})),
        "available_resources": copy.deepcopy(case.get("resources", [])),
        "capability_state": copy.deepcopy(case.get("capability_state", {})),
        "user_preferences": copy.deepcopy(case.get("user_preferences", {})),
    }
    input_hash = _sha256({"context": context, "target_terms": case.get("target_terms", []), "relevance": case.get("relevance", {}), "top_k": case.get("top_k", 5)})

    started = time.perf_counter()
    current = rank_resources(context)
    current_elapsed = time.perf_counter() - started
    accepted = _common_candidates(context["available_resources"], current.get("items", []))
    eligible_ids = {_candidate_id(item) for item in current.get("items", [])}
    target_terms = [str(value) for value in case.get("target_terms", [])]

    started = time.perf_counter()
    baseline = rank_resource_matches(accepted, str(case.get("target_node_id", "")), target_terms)
    baseline_elapsed = time.perf_counter() - started

    with mock.patch.dict(resource_api._RANKING_WEIGHTS, {"scope_coverage": 0.0}):
        started = time.perf_counter()
        ablated = rank_resources(copy.deepcopy(context))
        ablation_elapsed = time.perf_counter() - started

    original_difficulty_adjuster = resource_api.adjust_difficulty_score

    def no_difficulty_preference(base_score: float, resource_difficulty: str, _preference: str | None) -> dict[str, Any]:
        return original_difficulty_adjuster(base_score, resource_difficulty, None)

    with mock.patch.object(resource_api, "adjust_difficulty_score", side_effect=no_difficulty_preference):
        started = time.perf_counter()
        difficulty_ablated = rank_resources(copy.deepcopy(context))
        difficulty_ablation_elapsed = time.perf_counter() - started

    baseline_ids = {_candidate_id(item) for item in baseline}
    ablation_ids = {_candidate_id(item) for item in ablated.get("items", [])}
    difficulty_ablation_ids = {_candidate_id(item) for item in difficulty_ablated.get("items", [])}
    same_pool = eligible_ids == baseline_ids == ablation_ids == difficulty_ablation_ids
    if not same_pool or len(baseline) != len(accepted) or len(ablated.get("items", [])) != len(accepted) or len(difficulty_ablated.get("items", [])) != len(accepted):
        raise ValueError(f"candidate_pool_mismatch:{case.get('case_id')}")

    top_k = int(case.get("top_k", 5))
    labels = case.get("relevance", {})
    pool_hash = _sha256([_candidate_id(item) for item in accepted])
    metrics = {
        RANKER_NAME: resource_metrics(current.get("items", []), labels, eligible_ids, top_k),
        BASELINE_NAME: resource_metrics(baseline, labels, eligible_ids, top_k),
        ABLATION_NAME: resource_metrics(ablated.get("items", []), labels, eligible_ids, top_k),
        DIFFICULTY_ABLATION_NAME: resource_metrics(difficulty_ablated.get("items", []), labels, eligible_ids, top_k),
    }
    outputs = {
        RANKER_NAME: {
            "status": current.get("status"),
            "method_version": current.get("method_version"),
            "items": current.get("items", []),
            "rejected": current.get("rejected", []),
            "warnings": current.get("warnings", []),
            "input_sha256": input_hash,
            "candidate_pool_sha256": pool_hash,
            "elapsed_seconds": round(current_elapsed, 8),
            "calls": 1,
        },
        BASELINE_NAME: {
            "status": "measured" if baseline or not accepted else "failed",
            "method_version": BASELINE_METHOD_VERSION,
            "items": baseline,
            "rejected": [],
            "input_sha256": input_hash,
            "candidate_pool_sha256": pool_hash,
            "elapsed_seconds": round(baseline_elapsed, 8),
            "calls": 1,
        },
        ABLATION_NAME: {
            "status": ablated.get("status"),
            "method_version": ablated.get("method_version"),
            "intervention": {"factor": ABLATION_FACTOR, "policy": ABLATION_POLICY},
            "items": ablated.get("items", []),
            "rejected": ablated.get("rejected", []),
            "warnings": ablated.get("warnings", []),
            "input_sha256": input_hash,
            "candidate_pool_sha256": pool_hash,
            "elapsed_seconds": round(ablation_elapsed, 8),
            "calls": 1,
        },
        DIFFICULTY_ABLATION_NAME: {
            "status": difficulty_ablated.get("status"),
            "method_version": difficulty_ablated.get("method_version"),
            "intervention": {
                "factor": "difficulty_preference_adjustment",
                "policy": "test-only call adapter preserves base score and suppresses only explicit preference adjustment",
            },
            "items": difficulty_ablated.get("items", []),
            "rejected": difficulty_ablated.get("rejected", []),
            "warnings": difficulty_ablated.get("warnings", []),
            "input_sha256": input_hash,
            "candidate_pool_sha256": pool_hash,
            "elapsed_seconds": round(difficulty_ablation_elapsed, 8),
            "calls": 1,
        },
    }
    case_role = case.get("case_role", "ranking")
    failures = []
    if require_more_than_top_k and case_role == "ranking" and len(accepted) <= top_k:
        failures.append("eligible_candidate_count_not_above_top_k")
    return {
        "case_id": case.get("case_id"),
        "case_family": case.get("case_family"),
        "split": case.get("split"),
        "case_role": case_role,
        "review_status": case.get("review_status", "pending_independent_domain_review"),
        "input_sha256": input_hash,
        "input_snapshot": copy.deepcopy(dict(case)),
        "raw_candidate_count": len(context["available_resources"]),
        "eligible_candidate_count": len(accepted),
        "eligible_candidate_ids": [_candidate_id(item) for item in accepted],
        "common_candidate_pool_sha256": pool_hash,
        "same_candidate_pool_for_all_methods": same_pool,
        "rejected": current.get("rejected", []),
        "warnings": current.get("warnings", []),
        "methods": outputs,
        "metrics": metrics,
        "execution_status": "measured_fail" if failures else "measured",
        "failure_reasons": failures,
    }


def _aggregate(case_results: Sequence[Mapping[str, Any]], splits: Sequence[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for split in splits:
        all_split_cases = [case for case in case_results if case["split"] == split]
        split_cases = [case for case in all_split_cases if case.get("case_role", "ranking") == "ranking"]
        per_method: dict[str, Any] = {}
        for method in (RANKER_NAME, BASELINE_NAME, ABLATION_NAME, DIFFICULTY_ABLATION_NAME):
            per_method[method] = {}
            for view in ("raw_candidate", "eligible_pool"):
                per_method[method][view] = {}
                for metric_name in ("precision_at_k", "recall_at_k", "ndcg_at_k"):
                    all_metric_rows = [
                        case["metrics"][method][view][metric_name]["value"]
                        for case in split_cases
                    ]
                    rows = [value for value in all_metric_rows if value is not None]
                    per_method[method][view][metric_name] = {
                        "macro_mean": round(sum(rows) / len(rows), 8) if rows else None,
                        "case_numerator": len(rows),
                        "case_denominator": len(split_cases),
                        "measured_case_denominator": len(rows),
                        "not_applicable_case_denominator": len(split_cases) - len(rows),
                        "status": "measured" if rows else "not_applicable",
                    }
        result[split] = {
            "case_count": len(split_cases),
            "boundary_case_count": sum(case.get("case_role") == "boundary" for case in all_split_cases),
            "methods": per_method,
        }
    return result


def _paired_comparison(case_results: Sequence[Mapping[str, Any]], left: str, right: str) -> dict[str, Any]:
    comparisons: dict[str, Any] = {}
    for view in ("raw_candidate", "eligible_pool"):
        comparisons[view] = {}
        for metric_name in ("precision_at_k", "recall_at_k", "ndcg_at_k"):
            deltas: list[float] = []
            wins = ties = losses = 0
            skipped = 0
            for case in case_results:
                if case.get("case_role", "ranking") != "ranking":
                    continue
                a = case["metrics"][left][view][metric_name]
                b = case["metrics"][right][view][metric_name]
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
            comparisons[view][metric_name] = {
                "left_method": left,
                "right_method": right,
                "mean_paired_delta": round(sum(deltas) / len(deltas), 8) if deltas else None,
                "positive_cases": wins,
                "ties": ties,
                "negative_cases": losses,
                "not_applicable_pairs": skipped,
                "paired_case_denominator": len(deltas),
                "status": "measured" if deltas else "not_applicable",
            }
    return comparisons


def evaluate_fixture(fixture: Mapping[str, Any], selected_splits: Sequence[str] | None = None) -> dict[str, Any]:
    fixture_failures = validate_fixture(fixture)
    if fixture_failures:
        raise ValueError("invalid_resource_fixture:" + ",".join(fixture_failures))
    allowed = ("development", "validation", "holdout")
    chosen = tuple(selected_splits or allowed)
    if not chosen or any(split not in allowed for split in chosen):
        raise ValueError("selected_splits_must_be_nonempty_subset_of_development_validation_holdout")
    if len(set(chosen)) != len(chosen):
        raise ValueError("selected_splits_must_be_unique")
    started = time.perf_counter()
    require_more_than_top_k = fixture.get("dataset_version") in {"3.0.0", "4.0.0"}
    case_results = [
        _run_case(case, require_more_than_top_k=require_more_than_top_k)
        for case in fixture["cases"] if case["split"] in chosen
    ]
    comparisons = {
        "transparent_vs_simple_baseline": _paired_comparison(case_results, RANKER_NAME, BASELINE_NAME),
        "transparent_vs_scope_coverage_ablation": _paired_comparison(case_results, RANKER_NAME, ABLATION_NAME),
        "transparent_vs_difficulty_preference_ablation": _paired_comparison(case_results, RANKER_NAME, DIFFICULTY_ABLATION_NAME),
    }
    weights = dict(resource_api._RANKING_WEIGHTS)
    config = {
        "data_version": fixture.get("dataset_version"),
        "selected_splits": list(chosen),
        "split_policy": fixture.get("split_policy"),
        "metric_policy": fixture.get("metric_policy"),
        "ranking_method_version": resource_api.METHOD_VERSION,
        "ranking_weights": weights,
        "baseline_method_version": BASELINE_METHOD_VERSION,
        "input_comparability": INPUT_COMPARABILITY,
        "ablations": {
            ABLATION_NAME: {"factor": ABLATION_FACTOR, "policy": ABLATION_POLICY},
            DIFFICULTY_ABLATION_NAME: {
                "factor": "difficulty_preference_adjustment",
                "policy": "test-only call adapter preserves base score and suppresses only explicit preference adjustment",
            },
        },
    }
    elapsed = time.perf_counter() - started
    ranking_cases = [case for case in case_results if case.get("case_role", "ranking") == "ranking"]
    fully_in_top_k = sum(case["eligible_candidate_count"] <= int(case["input_snapshot"].get("top_k", 5)) for case in ranking_cases)
    failure_count = sum(case.get("execution_status") != "measured" for case in case_results)
    return {
        "run_status": "measured_with_failures" if failure_count else "measured",
        "selected_splits": list(chosen),
        "config": config,
        "config_sha256": _sha256(config),
        "cases": case_results,
        "cutoff_diagnostic": {
            "eligible_pool_fully_selected_cases": fully_in_top_k,
            "case_denominator": len(ranking_cases),
            "ranking_case_denominator": len(ranking_cases),
            "boundary_case_count": len(case_results) - len(ranking_cases),
            "ranking_order_can_change_precision_or_recall_cases": len(ranking_cases) - fully_in_top_k,
            "reason": "When top_k covers the full admitted pool, precision and recall do not distinguish ordering; graded NDCG still does.",
        },
        "split_aggregates": _aggregate(case_results, chosen),
        "paired_comparisons": comparisons,
        "failure_count": failure_count,
        "elapsed_seconds": round(elapsed, 8),
        "cost": {
            "ranker_calls": len(case_results) * 3,
            "baseline_calls": len(case_results),
            "ablation_calls": len(case_results) * 2,
            "model_calls": 0,
            "search_calls": 0,
            "http_requests": 0,
            "retry_count": 0,
            "token_cost": {"value": None, "status": "not_measured"},
            "monetary_cost": {"value": None, "status": "not_measured"},
        },
        "label_status": copy.deepcopy(fixture.get("label_provenance", {})),
    }


def _source_hashes(fixture_path: Path = FIXTURE_PATH, config_path: Path | None = None) -> dict[str, str]:
    paths = {
        "fixture": fixture_path,
        "runner": Path(__file__),
        "ranker": REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "api.py",
        "difficulty_preference": REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "difficulty_preference.py",
        "eligibility": REPO_ROOT / "algorithms" / "src" / "skillsmap_algorithms" / "resource_ranking" / "eligibility.py",
        "baseline": REPO_ROOT / "algorithms" / "baselines" / "resource_match.py",
    }
    if config_path is not None:
        paths["config"] = config_path
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}


def _git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _historical_frozen_reference() -> dict[str, Any]:
    if not HISTORICAL_CORE_REPORT_PATH.is_file():
        return {"status": "not_run", "reason": "historical_core_report_missing"}
    try:
        payload = json.loads(HISTORICAL_CORE_REPORT_PATH.read_text(encoding="utf-8"))
        resource_case = payload["resource_ranking"]
        methods = resource_case["methods"]
        return {
            "status": "historical_reference_not_rerun",
            "report_path": str(HISTORICAL_CORE_REPORT_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
            "report_sha256": hashlib.sha256(HISTORICAL_CORE_REPORT_PATH.read_bytes()).hexdigest(),
            "case_id": resource_case.get("scenario_id"),
            "method_versions": {
                name: methods[name].get("method_version")
                for name in (RANKER_NAME, BASELINE_NAME)
                if name in methods
            },
            "ndcg_at_k": {
                name: methods[name].get("metrics", {}).get("ndcg_at_k")
                for name in (RANKER_NAME, BASELINE_NAME)
                if name in methods
            },
            "same_eligible_candidate_ids": resource_case.get("same_eligible_candidate_ids"),
            "denominator_policy": resource_case.get("eligibility_policy", {}).get("metric_denominator"),
        }
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        return {"status": "invalid_historical_reference", "reason": f"{type(exc).__name__}: {exc}"}


def run_benchmark(
    selected_splits: Sequence[str] | None = None,
    fixture_path: Path = FIXTURE_PATH,
    config_path: Path | None = None,
) -> tuple[dict[str, Any], Path]:
    fixture_path = Path(fixture_path)
    fixture_path = fixture_path if fixture_path.is_absolute() else REPO_ROOT / fixture_path
    if config_path is None:
        if fixture_path.resolve() == V3_FIXTURE_PATH.resolve():
            config_path = V3_CONFIG_PATH
        elif fixture_path.resolve() == V4_FIXTURE_PATH.resolve():
            config_path = V4_CONFIG_PATH
    config_path = Path(config_path) if config_path is not None else None
    if config_path is not None and not config_path.is_absolute():
        config_path = REPO_ROOT / config_path
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    benchmark_config = json.loads(config_path.read_text(encoding="utf-8")) if config_path and config_path.is_file() else {
        "config_id": fixture.get("dataset_id", "resource-ranking-benchmark"),
        "config_version": "generated-from-fixture",
        "dataset_version": fixture.get("dataset_version"),
    }
    if fixture.get("dataset_version") in {"3.0.0", "4.0.0"}:
        expected_methods = [RANKER_NAME, BASELINE_NAME, ABLATION_NAME, DIFFICULTY_ABLATION_NAME]
        configured_methods = benchmark_config.get("method_ids")
        if benchmark_config.get("top_k") != 5:
            raise ValueError("resource_config_top_k_must_be_frozen_at_5")
        if configured_methods != expected_methods:
            raise ValueError("resource_config_method_ids_do_not_match_runner")
        configured_weights = benchmark_config.get("frozen_weights")
        if not isinstance(configured_weights, Mapping) or dict(configured_weights) != dict(resource_api._RANKING_WEIGHTS):
            raise ValueError("resource_frozen_weights_do_not_match_current_ranker")
        configured_splits = benchmark_config.get("split_policy", {})
        fixture_splits = fixture.get("split_policy", {})
        if any(
            configured_splits.get(key) != fixture_splits.get(key)
            for key in ("development_families", "validation_families", "holdout_families")
        ):
            raise ValueError("resource_config_split_policy_differs_from_fixture")
        fixture_boundary_policy = fixture_splits.get("case_role_policy", "")
        if benchmark_config.get("boundary_policy") and "separately" not in str(fixture_boundary_policy).casefold():
            raise ValueError("resource_config_boundary_policy_differs_from_fixture")
    evaluated = evaluate_fixture(fixture, selected_splits)
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S") + "Z-resource-benchmark-" + uuid.uuid4().hex[:8]
    report = {
        "run_id": run_id,
        "experiment_namespace": "member_b_resource_ranking",
        "run_kind": "offline_paired_resource_ranking_benchmark",
        "created_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "run_status": evaluated["run_status"],
        "failure_count": evaluated["failure_count"],
        "data_version": fixture.get("dataset_version"),
        "data_id": fixture.get("dataset_id"),
        "data_path": str(fixture_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "data_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
        "seed": fixture.get("seed"),
        "config_id": benchmark_config.get("config_id"),
        "config_version": benchmark_config.get("config_version"),
        "config_path": str(config_path.relative_to(REPO_ROOT)).replace("\\", "/") if config_path and config_path.is_file() else None,
        "config_file_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest() if config_path and config_path.is_file() else None,
        "config_sha256": evaluated["config_sha256"],
        "selected_splits": evaluated["selected_splits"],
        "code": {"git_commit": _git_commit(), "source_sha256": _source_hashes(fixture_path, config_path if config_path and config_path.is_file() else None)},
        "environment": {
            "python_version": sys.version,
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "implementation": platform.python_implementation(),
        },
        "method_signatures": {
            "rank_resources": str(inspect.signature(rank_resources)),
            "rank_resource_matches": str(inspect.signature(rank_resource_matches)),
        },
        "split_policy": fixture.get("split_policy"),
        "input_comparability": INPUT_COMPARABILITY,
        "evaluation_sequence": ({
            "holdout_status": "visible_authored_holdout_not_independent",
            "holdout_was_blinded": False,
            "holdout_used_for_parameter_selection": False,
            "reason": f"V{fixture.get('dataset_version')} cases, labels, fixed top-k, and existing weights were frozen before the first execution; authors saw every case, so this is not a blinded or independent holdout.",
            "weight_selection": "Existing implementation weights were frozen; v3 metrics were not used for tuning.",
        } if fixture.get("dataset_version") in {"3.0.0", "4.0.0"} else {
            "holdout_status": "exploratory_not_untouched",
            "holdout_was_blinded": False,
            "holdout_used_for_parameter_selection": False,
            "reason": "The v2 dataset and all labels were visible to its author and have already been inspected by tests; v2 remains exploratory.",
            "weight_selection": "No new weights were selected from this v2 run.",
        }),
        "historical_frozen_core_reference": _historical_frozen_reference(),
        "metric_policy": fixture.get("metric_policy"),
        "label_provenance": evaluated["label_status"],
        "methods": {
            RANKER_NAME: {"method_version": resource_api.METHOD_VERSION, "signature": str(inspect.signature(rank_resources))},
            BASELINE_NAME: {"method_version": BASELINE_METHOD_VERSION, "signature": str(inspect.signature(rank_resource_matches))},
            ABLATION_NAME: {
                "method_version": resource_api.METHOD_VERSION,
                "signature": str(inspect.signature(rank_resources)),
                "factor": ABLATION_FACTOR,
                "isolation": "test-only monkeypatch of a private signal scorer; no production option",
            },
            DIFFICULTY_ABLATION_NAME: {
                "method_version": resource_api.METHOD_VERSION,
                "signature": str(inspect.signature(rank_resources)),
                "factor": "difficulty_preference_adjustment",
                "isolation": "test-only adapter suppresses the adjustment; no production option",
            },
        },
        "cases": evaluated["cases"],
        "cutoff_diagnostic": evaluated["cutoff_diagnostic"],
        "split_aggregates": evaluated["split_aggregates"],
        "paired_comparisons": evaluated["paired_comparisons"],
        "cost": evaluated["cost"],
        "elapsed_seconds": evaluated["elapsed_seconds"],
        "failures": [
            {"case_id": case["case_id"], "failure_class": "benchmark_case_requirement", "reasons": case["failure_reasons"]}
            for case in evaluated["cases"] if case["failure_reasons"]
        ],
        "limitations": [
            "All relevance labels are author-created synthetic expectations and remain pending independent domain review.",
            "The family-disjoint holdout was visible to its author and is not blinded or independent; no generalization claim is supported.",
            "No independent resource quality, actual link reachability, or learner outcome was measured.",
            "All fixture URLs use reserved example.invalid synthetic domains; no HTTP probe was made.",
            "Ranking match scores are not quality scores. Missing quality_basis and unverified access remain unknown.",
            "Current ranker and baseline use the same candidates admitted by the production ranker, including shared access and input validation exclusions.",
            "In v3 the simple baseline cannot consume difficulty preference or capability evidence; comparisons measure the declared policies on the same common pool, not feature parity.",
            "Boundary cases are reported separately and excluded from ranking-quality aggregates.",
        ],
    }
    report_path = write_run_report(REPO_ROOT / "artifacts" / "reports", run_id, report)
    return report, report_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", nargs="+", choices=("development", "validation", "holdout"), default=["development", "validation", "holdout"])
    parser.add_argument("--fixture", type=Path, default=FIXTURE_PATH)
    parser.add_argument("--config", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        report, report_path = run_benchmark(args.splits, args.fixture, args.config)
    except Exception as exc:
        print(json.dumps({"run_status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    summary = {
        "run_id": report["run_id"],
        "report": str(report_path),
        "run_status": report["run_status"],
        "failure_count": report["failure_count"],
        "selected_splits": report["selected_splits"],
        "case_count": len(report["cases"]),
        "paired_comparisons": report["paired_comparisons"],
        "cost": report["cost"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
