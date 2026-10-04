"""Run offline replay comparisons for graph revision methods.

The fixtures are synthetic and do not measure domain correctness or learning
gain. Whole-graph regeneration is omitted unless a runnable non-mock provider
is configured by the caller.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import statistics
import sys
from time import perf_counter_ns
from typing import Any, Mapping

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
    classify_identity,
    propose_revision,
    validate_revision,
)
from skillsmap_algorithms.graph_generation.api import (
    BASELINE_CONFIG as GENERATION_CONFIG,
    METHOD_VERSION as GENERATION_METHOD_VERSION,
    generate_candidate,
)


DEFAULT_FIXTURE = ROOT / "data" / "fixtures" / "member-b-graph-cases.json"


class ReplayGenerationProvider:
    """Fixed-data replay adapter; it is always marked as a test fixture."""

    method_version = "graph-generation-fixture-replay-v1"
    is_test_fixture = True

    def __init__(self, response: Mapping[str, Any]):
        self._response = deepcopy(dict(response))

    def generate(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        return deepcopy(self._response)


class ReplayRevisionProvider:
    """Mock multi-candidate provider used to test constrained selection."""

    method_version = "graph-revision-fixture-replay-v1"
    is_test_fixture = True

    def __init__(self, responses: list[Mapping[str, Any]]):
        self._responses = deepcopy(responses)

    def propose(self, context: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"candidates": deepcopy(self._responses), "is_test_fixture": True}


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


def _evaluate_method(method: str, case: Mapping[str, Any]) -> dict[str, Any]:
    context = deepcopy(case["algorithm_input"])
    original_candidate = deepcopy(case["candidate"])
    goal = context["goal"]
    base = context["graph"]
    start = perf_counter_ns()
    candidate = original_candidate
    algorithm_report: dict[str, Any] | None = None
    chosen_candidate_index = 0
    error = None
    try:
        if method == "constrained_revision":
            alternatives = case.get("candidate_alternatives")
            if isinstance(alternatives, list) and alternatives:
                candidate = propose_revision(
                    context,
                    provider=ReplayRevisionProvider(alternatives),
                )
                chosen_candidate_index = next((
                    index for index, item in enumerate(alternatives)
                    if item.get("operations") == candidate.get("operations")
                ), -1)
            else:
                proposal_context = {**context, "proposal": deepcopy(original_candidate)}
                candidate = propose_revision(proposal_context)
            algorithm_report = validate_revision(base, candidate, goal)
        elif method == "schema_only":
            validate(candidate, "PatchCandidate")
        elif method != "ordinary_local_modification":
            raise ValueError(f"unknown method: {method}")
        materialized = _materialize(base, candidate)
    except Exception as exc:  # record a case failure; keep benchmark moving
        materialized = None
        error = f"{type(exc).__name__}: {exc}"
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000

    if method == "constrained_revision" and algorithm_report is not None:
        structural_legal = algorithm_report["structural"] == "passed"
        semantic = algorithm_report["semantic"]
        accepted = structural_legal and semantic == "passed"
    else:
        structural_legal = materialized is not None
        semantic = "not_checked"
        accepted = structural_legal

    merge_errors = _identity_errors(case, materialized, candidate) if materialized else []
    boundary_nodes = _boundary_violations(goal, materialized) if materialized else []
    expected = case.get("expected", {})
    allowed = expected.get("allowed_touched_node_ids")
    touched = _touched_node_ids(base, candidate)
    irrelevant = sorted(touched - set(allowed)) if isinstance(allowed, list) else []
    changed_claims = _changed_claim_count(candidate)
    unresolved = 0 if candidate.get("content_status") == "sourced" and semantic == "passed" else changed_claims
    checks = [
        *merge_errors,
        *(f"excluded-scope node {node_id}" for node_id in boundary_nodes),
        *(f"unrelated touched node {node_id}" for node_id in irrelevant),
    ]
    if error:
        checks.append(error)
    if expected.get("structural_legal") is not None and structural_legal != expected["structural_legal"]:
        checks.append(f"structural expected={expected['structural_legal']}, actual={structural_legal}")
    expected_semantic = expected.get("semantic")
    if expected_semantic and semantic != "not_checked" and semantic != expected_semantic:
        checks.append(f"semantic expected={expected_semantic}, actual={semantic}")
    return {
        "case_id": case["case_id"], "structural_legal": structural_legal, "semantic": semantic,
        "accepted_without_manual_review": accepted,
        "merge_errors": merge_errors, "boundary_violation_nodes": boundary_nodes,
        "touched_node_ids": sorted(touched), "irrelevant_touched_nodes": irrelevant,
        "pending_review_claims": unresolved,
        "changed_claims": changed_claims, "latency_ms": round(elapsed_ms, 4),
        "chosen_candidate_index": chosen_candidate_index,
        "failure_details": checks, "algorithm_issues": algorithm_report["issues"] if algorithm_report else [],
    }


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
            "case_id": case["case_id"], "provider_kind": "mock_replay", "content_status": output["content_status"],
            "structural": output["validation"]["structural"], "semantic": output["validation"]["semantic"],
            "provider_claim_is_trusted": False, "latency_ms": round(latency_ms, 4),
            "expectations_met": (
                output["content_status"] == expected["content_status"]
                and output["validation"]["structural"] == expected["structural"]
                and output["validation"]["semantic"] == expected["semantic"]
            ),
            "issues": output["validation"]["issues"],
        })
    return results


def run_benchmark(fixture_path: Path = DEFAULT_FIXTURE) -> dict[str, Any]:
    dataset = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = dataset.get("cases", [])
    methods = ("ordinary_local_modification", "schema_only", "constrained_revision")
    result_rows = {method: [_evaluate_method(method, case) for case in cases] for method in methods}
    summaries = {}
    for method, rows in result_rows.items():
        structurally_legal = sum(row["structural_legal"] for row in rows)
        identity_denominator = sum(len(case["expected"].get("distinct_identity_pairs", [])) for case in cases)
        identity_errors = sum(len(row["merge_errors"]) for row in rows)
        boundary_cases = sum(bool(case["algorithm_input"]["goal"]["spec"]["boundary"].get("excluded_topics")) for case in cases)
        boundary_bad = sum(bool(row["boundary_violation_nodes"]) for row in rows)
        locality_ops = sum(
            len(row["touched_node_ids"])
            for case, row in zip(cases, rows)
            if isinstance(case["expected"].get("allowed_touched_node_ids"), list)
        )
        unrelated = sum(len(row["irrelevant_touched_nodes"]) for row in rows)
        locality_case_count = sum(isinstance(case["expected"].get("allowed_touched_node_ids"), list) for case in cases)
        claims = sum(row["changed_claims"] for row in rows)
        pending_claims = sum(row["pending_review_claims"] for row in rows)
        pending_cases = sum(row["semantic"] == "pending" for row in rows)
        semantic_failed = sum(row["semantic"] == "failed" for row in rows)
        accepted_count = sum(row["accepted_without_manual_review"] for row in rows)
        merge_accepted = sum(bool(row["merge_errors"]) and row["accepted_without_manual_review"] for row in rows)
        boundary_accepted = sum(bool(row["boundary_violation_nodes"]) and row["accepted_without_manual_review"] for row in rows)
        unrelated_accepted = sum(bool(row["irrelevant_touched_nodes"]) and row["accepted_without_manual_review"] for row in rows)
        expectation_failures = []
        for row in rows:
            case = next(item for item in cases if item["case_id"] == row["case_id"])
            expected_semantic = case.get("expected", {}).get("semantic")
            mismatch = []
            if case.get("expected", {}).get("structural_legal") is not None and row["structural_legal"] != case["expected"]["structural_legal"]:
                mismatch.append("structural expectation mismatch")
            if expected_semantic is not None and row["semantic"] not in ("not_checked", expected_semantic):
                mismatch.append(f"semantic expected={expected_semantic}, actual={row['semantic']}")
            if mismatch:
                expectation_failures.append({"case_id": row["case_id"], "details": mismatch})
        elapsed = [row["latency_ms"] for row in rows]
        failures = [
            {"case_id": row["case_id"], "details": row["failure_details"]}
            for row in rows if row["failure_details"]
        ]
        summaries[method] = {
            "case_count": len(rows),
            "structural_legal_rate": {"numerator": structurally_legal, "denominator": len(rows), "rate": structurally_legal / len(rows) if rows else None},
            "erroneous_merge_rate": {"numerator": identity_errors, "denominator": identity_denominator, "rate": identity_errors / identity_denominator if identity_denominator else None},
            "erroneous_merge_accepted_rate": {"numerator_accepted_false_merges": merge_accepted, "denominator_distinct_identity_pairs": identity_denominator, "rate": merge_accepted / identity_denominator if identity_denominator else None},
            "goal_boundary_violation_rate": {"violating_cases": boundary_bad, "denominator_excluded_boundary_cases": boundary_cases, "rate": boundary_bad / boundary_cases if boundary_cases else None,
                                               "violating_nodes": sum(len(row["boundary_violation_nodes"]) for row in rows),
                                               "violating_cases_accepted": boundary_accepted, "unsafe_acceptance_rate": boundary_accepted / boundary_cases if boundary_cases else None},
            "irrelevant_change_rate": {"numerator_irrelevant_nodes": unrelated, "denominator_touched_nodes_in_locality_cases": locality_ops, "rate": unrelated / locality_ops if locality_ops else None},
            "irrelevant_change_accepted_rate": {"numerator_accepted_cases_with_irrelevant_edits": unrelated_accepted, "denominator_locality_cases": locality_case_count, "rate": unrelated_accepted / locality_case_count if locality_case_count else None, "accepted_proposals": accepted_count},
            "pending_review_quantity": {"unresolved_claims": pending_claims, "denominator_changed_claims": claims, "cases_semantic_pending": pending_cases, "case_denominator": len(rows)},
            "semantic_failed_cases": semantic_failed if method == "constrained_revision" else None,
            "latency_ms": {"sum": round(sum(elapsed), 4), "median": round(statistics.median(elapsed), 4) if elapsed else None, "samples": len(elapsed), "provider_calls": 0},
            "per_case": rows,
            "failure_cases": failures,
            "expectation_failures": expectation_failures,
        }
    regeneration = next((item for item in dataset.get("comparison_methods", []) if item.get("method_id") == "whole_graph_regeneration"), None)
    if regeneration is None:
        regeneration = {"method_id": "whole_graph_regeneration", "status": "not_run", "reason": "fixture does not configure a runnable non-mock provider"}
    return {
        "report_version": "graph-benchmark-report-v1",
        "dataset_id": dataset["dataset_id"], "source_kind": dataset.get("source_kind"),
        "synthetic_data_warning": dataset.get("description"),
        "run_mode": "offline deterministic replay; no network/model/database/GPU",
        "method_configurations": {
            "generation": {"method_version": GENERATION_METHOD_VERSION, "config": deepcopy(GENERATION_CONFIG)},
            "revision": {"method_version": REVISION_METHOD_VERSION, "config": deepcopy(RANKING_CONFIG)},
        },
        "whole_graph_regeneration": regeneration,
        "generation_replay": _run_generation_replays(dataset),
        "revision_methods": summaries,
        "method_note": "Ordinary/schema-only rows report semantic=not_checked. Pending review counts are unresolved changed claims, not a measure of reviewer quality.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--output", type=Path, help="write JSON report; stdout otherwise")
    args = parser.parse_args(argv)
    report = run_benchmark(args.fixtures)
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")
    generation_ok = all(item["expectations_met"] for item in report["generation_replay"])
    revision_ok = all(not method["expectation_failures"] for method in report["revision_methods"].values())
    return 0 if generation_ok and revision_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
