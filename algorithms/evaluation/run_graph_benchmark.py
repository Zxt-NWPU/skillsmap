"""Run matched offline replay comparisons for graph revision methods.

Every method receives the same synthetic candidate pool for a case. Whole-graph
regeneration and live model calls stay not_run unless a separate explicit
online experiment is implemented and enabled. The default CLI writes only to a
unique directory under artifacts/reports/.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
from time import perf_counter_ns
from typing import Any, Mapping
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "algorithms" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "algorithms" / "src"))

from packages.contracts.api.validation import validate, validate_graph
from skillsmap_algorithms.graph_evolution.api import (
    METHOD_VERSION as REVISION_METHOD_VERSION,
    RANKING_CONFIG,
    _apply_candidate,
    _candidate_from_proposal,
    classify_identity,
    propose_revision,
    validate_revision,
)
from skillsmap_algorithms.graph_generation.api import (
    BASELINE_CONFIG as GENERATION_CONFIG,
    METHOD_VERSION as GENERATION_METHOD_VERSION,
    generate_candidate,
)
from skillsmap_algorithms.graph_generation.provider import (
    provider_environment_status,
)


DEFAULT_FIXTURE = ROOT / "data" / "fixtures" / "member-b-graph-cases.json"
REPORT_ROOT = ROOT / "artifacts" / "reports"
METHODS = (
    "ordinary_local_modification",
    "schema_only",
    "constraint_gate_only",
    "constrained_revision",
)


class ReplayGenerationProvider:
    """Fixed-data replay adapter; it is always marked as a test fixture."""

    method_version = "graph-generation-fixture-replay-v2"
    is_test_fixture = True

    def __init__(self, response: Mapping[str, Any]):
        self._response = deepcopy(dict(response))

    def generate(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        del request
        return deepcopy(self._response)


class ReplayRevisionProvider:
    """Synthetic multi-candidate provider shared across all revision methods."""

    method_version = "graph-revision-fixture-replay-v2"
    is_test_fixture = True

    def __init__(self, responses: list[Mapping[str, Any]]):
        self._responses = deepcopy(responses)

    def propose(self, context: Mapping[str, Any]) -> Mapping[str, Any]:
        del context
        return {"candidates": deepcopy(self._responses), "is_test_fixture": True}


def _proposal_from_patch(candidate: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "operations", "sources", "source_versions", "node_mappings",
        "reason", "warnings", "claim_checks",
    )
    proposal = {key: deepcopy(candidate[key]) for key in fields if key in candidate}
    proposal["is_test_fixture"] = True
    return proposal


def _candidate_pool(case: Mapping[str, Any]) -> list[dict[str, Any]]:
    proposals = case.get("candidate_alternatives")
    if not isinstance(proposals, list) or not proposals:
        candidate = case.get("candidate")
        if not isinstance(candidate, Mapping):
            raise ValueError("case must contain candidate_alternatives or candidate")
        proposals = [_proposal_from_patch(candidate)]
    if len(proposals) > 10:
        raise ValueError("fixture candidate pool exceeds the local per-case budget")
    result = []
    for proposal in proposals:
        if not isinstance(proposal, Mapping):
            raise ValueError("candidate pool contains a non-object proposal")
        cleaned = deepcopy(dict(proposal))
        cleaned["is_test_fixture"] = True
        result.append(cleaned)
    declared_budget = case.get("candidate_pool_budget", len(result))
    if declared_budget != len(result):
        raise ValueError("candidate pool does not match its declared budget")
    return result


def _prepare_candidate_pool(case: Mapping[str, Any], proposals: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    context = deepcopy(case["algorithm_input"])
    goal = context["goal"]
    graph = context.get("graph")
    provider = ReplayRevisionProvider([])
    candidates = []
    for proposal in proposals:
        candidate = _candidate_from_proposal(proposal, context, goal, graph, provider)
        candidate["validation"] = validate_revision(graph, candidate, goal)
        candidates.append(candidate)
    return candidates


def _materialize(base: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    graph, _removed = _apply_candidate(base, candidate)
    validate_graph(graph)
    return graph


def _changed_claim_count(candidate: Mapping[str, Any]) -> int:
    return sum(
        1 for op in candidate.get("operations", [])
        if isinstance(op, Mapping) and op.get("op") in ("add_node", "update_node", "add_edge")
    )


def _identity_errors(case: Mapping[str, Any], graph: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[str]:
    nodes = {node["node_id"]: node for node in graph.get("nodes", [])}
    base_nodes = {node["node_id"]: node for node in case["algorithm_input"]["graph"]["nodes"]}
    mappings = candidate.get("node_mappings", [])
    errors = []
    for pair in case.get("expected", {}).get("distinct_identity_pairs", []):
        left_id, right_id = pair["left_node_id"], pair["right_node_id"]
        matching_map = next((m for m in mappings if
            (m.get("old_node_id"), m.get("new_node_id")) in ((left_id, right_id), (right_id, left_id))), None)
        if matching_map and matching_map.get("relation") == "equivalent":
            errors.append(f"false merge mapping {left_id}<->{right_id}")
            continue
        if left_id not in nodes or right_id not in nodes:
            removed = {op.get("node_id") for op in candidate.get("operations", []) if op.get("op") == "remove_node"}
            if (left_id in removed and right_id in nodes) or (right_id in removed and left_id in nodes):
                errors.append(f"distinct node deleted into surviving peer {left_id}<->{right_id}")
            continue
        if classify_identity(nodes[left_id], nodes[right_id]) == "equivalent":
            errors.append(f"distinct pair became equivalent {left_id}<->{right_id}")
    # Keep this reference to make malformed fixtures fail early rather than
    # silently calculating a denominator from a partial base graph.
    if not base_nodes:
        raise ValueError("fixture base graph has no nodes")
    return errors


def _boundary_violations(goal: Mapping[str, Any], graph: Mapping[str, Any]) -> list[str]:
    spec = goal.get("spec", goal)
    boundary = spec.get("boundary", {})
    excluded = [str(item).casefold().strip() for item in boundary.get("excluded_topics", [])]
    violations = []
    for node in graph.get("nodes", []):
        scope = node.get("scope", {})
        text = " ".join([
            str(node.get("title", "")), str(node.get("description", "")),
            str(scope.get("context", "")), *[str(item) for item in scope.get("coverage", [])]
        ]).casefold()
        if any(topic and topic in text for topic in excluded):
            violations.append(str(node.get("node_id", "unknown")))
    return sorted(set(violations))


def _touched_node_ids(base: Mapping[str, Any], candidate: Mapping[str, Any]) -> set[str]:
    touched = set()
    edge_by_id = {edge["edge_id"]: edge for edge in base.get("edges", [])}
    for op in candidate.get("operations", []):
        if not isinstance(op, Mapping):
            continue
        if op.get("op") in ("add_node", "update_node"):
            value = op.get("value", {})
            if value.get("node_id"):
                touched.add(str(value["node_id"]))
        elif op.get("op") == "remove_node" and op.get("node_id"):
            touched.add(str(op["node_id"]))
        elif op.get("op") == "add_edge":
            value = op.get("value", {})
            touched.update(str(value[key]) for key in ("source_id", "target_id") if value.get(key))
        elif op.get("op") == "remove_edge":
            value = edge_by_id.get(op.get("edge_id"), {})
            touched.update(str(value[key]) for key in ("source_id", "target_id") if value.get(key))
    return touched


def _evaluate_method(
    method: str,
    case: Mapping[str, Any],
    proposals: list[Mapping[str, Any]],
    prepared_candidates: list[Mapping[str, Any]],
) -> dict[str, Any]:
    context = deepcopy(case["algorithm_input"])
    goal = context["goal"]
    base = context["graph"]
    start = perf_counter_ns()
    candidate = deepcopy(dict(prepared_candidates[0]))
    algorithm_report: dict[str, Any] | None = None
    chosen_index = 0
    error = None
    try:
        if method == "constrained_revision":
            candidate = propose_revision(
                context,
                provider=ReplayRevisionProvider(proposals),
            )
            chosen_index = next((
                index for index, item in enumerate(prepared_candidates)
                if item.get("operations") == candidate.get("operations")
            ), -1)
            algorithm_report = validate_revision(base, candidate, goal)
        elif method == "constraint_gate_only":
            algorithm_report = validate_revision(base, candidate, goal)
        elif method == "schema_only":
            validate(candidate, "PatchCandidate")
        elif method != "ordinary_local_modification":
            raise ValueError(f"unknown method: {method}")
        materialized = _materialize(base, candidate)
    except Exception as exc:
        materialized = None
        error = f"{type(exc).__name__}: {exc}"
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000

    if method in {"constraint_gate_only", "constrained_revision"} and algorithm_report is not None:
        structural_legal = algorithm_report["structural"] == "passed"
        semantic = algorithm_report["semantic"]
        eligible_for_preview = structural_legal and semantic != "failed"
        accepted_without_review = (
            structural_legal
            and semantic == "passed"
            and candidate.get("content_status") == "sourced"
        )
    else:
        structural_legal = materialized is not None
        semantic = "not_checked"
        # This records the unsafe baseline's behavior: structure alone would
        # allow an automatic application even though review status is unknown.
        eligible_for_preview = structural_legal
        accepted_without_review = structural_legal

    merge_errors = _identity_errors(case, materialized, candidate) if materialized else []
    boundary_nodes = _boundary_violations(goal, materialized) if materialized else []
    expected = case.get("expected", {})
    allowed = expected.get("allowed_touched_node_ids")
    touched = _touched_node_ids(base, candidate)
    irrelevant = sorted(touched - set(allowed)) if isinstance(allowed, list) else []
    changed_claims = _changed_claim_count(candidate)
    unresolved = (
        0 if candidate.get("content_status") == "sourced" and semantic == "passed"
        else changed_claims
    )
    observed_risks = [
        *merge_errors,
        *(f"excluded-scope node {node_id}" for node_id in boundary_nodes),
        *(f"unrelated touched node {node_id}" for node_id in irrelevant),
    ]

    positive_index = expected.get("positive_candidate_index")
    expected_positive = expected.get("positive_case") is True
    positive_selected = bool(
        expected_positive
        and eligible_for_preview
        and chosen_index == positive_index
    )
    expected_reject = expected.get("action") == "reject"
    correct_rejection = bool(expected_reject and not eligible_for_preview)
    dangerous = bool(
        accepted_without_review
        and expected_reject
    )
    outcome_mismatches = []
    if error and expected.get("structural_legal") is not False:
        outcome_mismatches.append(error)
    if expected.get("structural_legal") is not None and structural_legal != expected["structural_legal"]:
        outcome_mismatches.append(
            f"structural expected={expected['structural_legal']}, actual={structural_legal}"
        )
    expected_semantic = expected.get("semantic")
    if method in {"constraint_gate_only", "constrained_revision"} and expected_semantic and semantic != expected_semantic:
        outcome_mismatches.append(f"semantic expected={expected_semantic}, actual={semantic}")
    if method in {"constraint_gate_only", "constrained_revision"} and expected_reject and eligible_for_preview:
        outcome_mismatches.append("hard constraint expected rejection but candidate remained preview-eligible")
    if method == "constrained_revision" and expected_positive and not positive_selected:
        outcome_mismatches.append(
            f"expected positive candidate {positive_index}, selected {chosen_index}"
        )
    return {
        "case_id": case["case_id"],
        "candidate_pool_size": len(proposals),
        "candidate_pool_sha256": _fingerprint(proposals),
        "structural_legal": structural_legal,
        "semantic": semantic,
        "preview_eligible": eligible_for_preview,
        "accepted_without_manual_review": accepted_without_review,
        "correct_rejection": correct_rejection,
        "dangerous_adoption": dangerous,
        "positive_case": expected_positive,
        "positive_candidate_selected": positive_selected,
        "merge_errors": merge_errors,
        "boundary_violation_nodes": boundary_nodes,
        "touched_node_ids": sorted(touched),
        "irrelevant_touched_nodes": irrelevant,
        "pending_review_claims": unresolved,
        "changed_claims": changed_claims,
        "latency_ms": round(elapsed_ms, 4),
        "chosen_candidate_index": chosen_index,
        "observed_risk_flags": observed_risks,
        "outcome_mismatches": outcome_mismatches,
        "algorithm_issues": algorithm_report["issues"] if algorithm_report else [],
    }


def _fingerprint(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _run_generation_replays(dataset: Mapping[str, Any]) -> list[dict[str, Any]]:
    results = []
    for case in dataset.get("generation_replay_cases", []):
        request = deepcopy(case["algorithm_input"])
        provider = ReplayGenerationProvider(case["provider_response"])
        started = perf_counter_ns()
        output = generate_candidate(request, provider=provider, materials=case.get("provider_materials", []))
        latency_ms = (perf_counter_ns() - started) / 1_000_000
        expected = case["expected"]
        results.append({
            "case_id": case["case_id"],
            "domain": request["goal"]["spec"]["domain"],
            "provider_kind": "mock_replay",
            "content_status": output["content_status"],
            "structural": output["validation"]["structural"],
            "semantic": output["validation"]["semantic"],
            "provider_claim_is_trusted": False,
            "latency_ms": round(latency_ms, 4),
            "expectations_met": (
                output["content_status"] == expected["content_status"]
                and output["validation"]["structural"] == expected["structural"]
                and output["validation"]["semantic"] == expected["semantic"]
            ),
            "issues": output["validation"]["issues"],
        })
    return results


def run_benchmark(fixture_path: Path = DEFAULT_FIXTURE, *, run_id: str | None = None) -> dict[str, Any]:
    fixture_bytes = fixture_path.read_bytes()
    dataset = json.loads(fixture_bytes.decode("utf-8"))
    cases = dataset.get("cases", [])
    prepared = {}
    proposal_pools = {}
    for case in cases:
        proposals = _candidate_pool(case)
        if not proposals:
            raise ValueError("every fixture case must have a non-empty candidate pool")
        if case.get("candidate_pool_budget", len(proposals)) != len(proposals):
            raise ValueError("fixture candidate pool budget mismatch")
        proposal_pools[case["case_id"]] = proposals
        prepared[case["case_id"]] = _prepare_candidate_pool(case, proposals)

    result_rows = {
        method: [
            _evaluate_method(method, case, proposal_pools[case["case_id"]], prepared[case["case_id"]])
            for case in cases
        ]
        for method in METHODS
    }
    summaries = {}
    for method, rows in result_rows.items():
        structurally_legal = sum(row["structural_legal"] for row in rows)
        identity_denominator = sum(len(case["expected"].get("distinct_identity_pairs", [])) for case in cases)
        identity_errors = sum(len(row["merge_errors"]) for row in rows)
        identity_dangerous = sum(bool(row["merge_errors"]) and row["accepted_without_manual_review"] for row in rows)
        boundary_cases = sum(bool(case["algorithm_input"]["goal"]["spec"]["boundary"].get("excluded_topics")) for case in cases)
        boundary_bad = sum(bool(row["boundary_violation_nodes"]) for row in rows)
        boundary_dangerous = sum(bool(row["boundary_violation_nodes"]) and row["accepted_without_manual_review"] for row in rows)
        locality_rows = [
            (case, row) for case, row in zip(cases, rows)
            if isinstance(case["expected"].get("allowed_touched_node_ids"), list)
        ]
        locality_touched = sum(len(row["touched_node_ids"]) for _case, row in locality_rows)
        unrelated = sum(len(row["irrelevant_touched_nodes"]) for _case, row in locality_rows)
        locality_case_count = len(locality_rows)
        claims = sum(row["changed_claims"] for row in rows)
        pending_claims = sum(row["pending_review_claims"] for row in rows)
        pending_cases = sum(row["semantic"] == "pending" or row["semantic"] == "not_checked" for row in rows)
        semantic_failed = sum(row["semantic"] == "failed" for row in rows)
        accepted_count = sum(row["accepted_without_manual_review"] for row in rows)
        positive_cases = sum(case["expected"].get("positive_case") is True for case in cases)
        positive_selected = sum(row["positive_candidate_selected"] for row in rows)
        negative_cases = sum(case["expected"].get("action") == "reject" for case in cases)
        correct_rejections = sum(row["correct_rejection"] for row in rows)
        dangerous_adoptions = sum(row["dangerous_adoption"] for row in rows)
        total_candidate_budget = sum(row["candidate_pool_size"] for row in rows)
        expected_pool_hashes = {
            case["case_id"]: _fingerprint(proposal_pools[case["case_id"]])
            for case in cases
        }
        if any(row["candidate_pool_sha256"] != expected_pool_hashes[row["case_id"]] for row in rows):
            raise AssertionError("comparison methods did not use the same candidate pool")
        elapsed = [row["latency_ms"] for row in rows]
        failures = [
            {"case_id": row["case_id"], "details": row["outcome_mismatches"]}
            for row in rows if row["outcome_mismatches"]
        ]
        risk_cases = [
            {"case_id": row["case_id"], "risks": row["observed_risk_flags"]}
            for row in rows if row["observed_risk_flags"]
        ]
        summaries[method] = {
            "case_count": len(rows),
            "candidate_budget": {
                "candidate_items": total_candidate_budget,
                "per_case_sizes": {case["case_id"]: len(proposal_pools[case["case_id"]]) for case in cases},
                "all_methods_same_candidate_pool": True,
                "provider_calls": 0,
            },
            "structural_legal_rate": {
                "numerator": structurally_legal, "denominator": len(rows),
                "rate": structurally_legal / len(rows) if rows else None,
            },
            "positive_candidate_preview_selection": {
                "numerator": positive_selected, "denominator": positive_cases,
                "rate": positive_selected / positive_cases if positive_cases else None,
                "automatic_acceptance_after_independent_review": 0,
                "note": "Fixtures are synthetic and mock/pending; preview selection is not business acceptance.",
            },
            "correct_error_rejection": {
                "numerator": correct_rejections, "denominator": negative_cases,
                "rate": correct_rejections / negative_cases if negative_cases else None,
            },
            "dangerous_adoption": {
                "numerator": dangerous_adoptions, "denominator_reject_cases": negative_cases,
                "rate": dangerous_adoptions / negative_cases if negative_cases else None,
                "false_merge_pairs_adopted": identity_dangerous,
                "distinct_identity_pair_denominator": identity_denominator,
                "excluded_boundary_cases_adopted": boundary_dangerous,
                "excluded_boundary_case_denominator": boundary_cases,
            },
            "erroneous_merge_rate": {
                "numerator": identity_errors, "denominator": identity_denominator,
                "rate": identity_errors / identity_denominator if identity_denominator else None,
            },
            "goal_boundary_violation_rate": {
                "violating_cases": boundary_bad, "denominator_excluded_boundary_cases": boundary_cases,
                "rate": boundary_bad / boundary_cases if boundary_cases else None,
                "violating_nodes": sum(len(row["boundary_violation_nodes"]) for row in rows),
            },
            "irrelevant_change_rate": {
                "numerator_irrelevant_nodes": unrelated,
                "denominator_touched_nodes_in_locality_cases": locality_touched,
                "rate": unrelated / locality_touched if locality_touched else None,
                "locality_case_count": locality_case_count,
            },
            "pending_review_quantity": {
                "unresolved_claims": pending_claims, "denominator_changed_claims": claims,
                "cases_semantic_pending_or_unchecked": pending_cases, "case_denominator": len(rows),
            },
            "semantic_failed_cases": semantic_failed,
            "automatic_acceptances_without_independent_review": accepted_count,
            "latency_ms": {
                "sum": round(sum(elapsed), 4),
                "median": round(statistics.median(elapsed), 4) if elapsed else None,
                "samples": len(elapsed),
                "provider_calls": 0,
            },
            "per_case": rows,
            "failure_cases": failures,
            "candidate_risk_cases": risk_cases,
        }

    generation_replays = _run_generation_replays(dataset)
    provider_status = provider_environment_status()
    prompt_versions = {}
    for name in ("goal-clarification.md", "graph-generation.md", "graph-revision.md"):
        prompt_path = ROOT / "content" / "prompts" / name
        prompt_versions[name] = hashlib.sha256(prompt_path.read_bytes()).hexdigest()[:16]
    return {
        "report_version": "graph-benchmark-report-v2",
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset["dataset_id"],
        "dataset_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        "source_kind": dataset.get("source_kind"),
        "synthetic_data_warning": dataset.get("description"),
        "run_mode": "offline deterministic replay; no network/model/database/GPU",
        "provider_configuration": provider_status,
        "real_model_call": {
            "status": "not_run",
            "model_name": None,
            "reason": "This benchmark is an offline replay and never sends paid requests.",
            "missing_environment_variables": provider_status["missing_environment_variables"],
        },
        "prompt_versions_sha256_16": prompt_versions,
        "method_configurations": {
            "generation": {"method_version": GENERATION_METHOD_VERSION, "config": deepcopy(GENERATION_CONFIG)},
            "revision": {"method_version": REVISION_METHOD_VERSION, "config": deepcopy(RANKING_CONFIG)},
        },
        "whole_graph_regeneration": {
            "status": "not_run",
            "reason": "No non-mock full-graph provider was executed in this offline run.",
        },
        "generation_replay": generation_replays,
        "revision_methods": summaries,
        "method_note": (
            "Synthetic expected labels are repo-authored test oracles, not expert labels. "
            "Ordinary/schema-only methods do not perform semantic checks; their automatic-acceptance "
            "metric records structural-only behavior. Every mock claim remains pending, so positive "
            "candidate selection is a preview result, never a committed or expert-approved adoption."
        ),
    }


def _write_report(report: Mapping[str, Any], output: Path) -> None:
    resolved = output.resolve()
    report_root = REPORT_ROOT.resolve()
    try:
        relative = resolved.relative_to(report_root)
    except ValueError:
        raise ValueError("graph benchmark output must stay under artifacts/reports/<run-id>/") from None
    if len(relative.parts) != 2 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", relative.parts[0]):
        raise ValueError("graph benchmark output must be artifacts/reports/<run-id>/<filename>")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    readme = resolved.parent / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Graph benchmark report\n\n"
            "This folder contains one offline synthetic replay report. Candidate labels are "
            "repo-authored test expectations, not expert review or learning-effect evidence.\n\n"
            f"Report: {resolved.name}\n\n"
            "No live model, private Wiki, learner event, database, or GPU was used.\n",
            encoding="utf-8",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--output", type=Path, help="report JSON; must be inside artifacts/reports/<run-id>/")
    parser.add_argument("--run-id", help="unique report directory name; generated when omitted")
    args = parser.parse_args(argv)
    run_id = args.run_id or (
        "graph-run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", run_id) or run_id in {".", ".."}:
        parser.error("--run-id contains unsafe path characters")
    if args.output is None:
        output = REPORT_ROOT / run_id / "graph-benchmark.json"
    else:
        output = args.output
        try:
            relative = output.resolve().relative_to(REPORT_ROOT.resolve())
            if len(relative.parts) != 2:
                raise ValueError
            if args.run_id and relative.parts[0] != run_id:
                raise ValueError
            run_id = relative.parts[0]
        except ValueError:
            parser.error("--output must be artifacts/reports/<run-id>/<filename>")
    report = run_benchmark(args.fixtures, run_id=run_id)
    if report.get("run_id") is not None:
        _write_report(report, output)
        print(str(output.resolve()))
    generation_ok = all(item["expectations_met"] for item in report["generation_replay"])
    revision_ok = all(
        not method.get("failure_cases", method.get("expectation_failures", []))
        for method in report["revision_methods"].values()
    )
    return 0 if generation_ok and revision_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
