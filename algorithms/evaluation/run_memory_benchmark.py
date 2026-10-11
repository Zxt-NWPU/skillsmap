"""Run a per-case behavioral comparison of three learner-memory policies.

The fixture is synthetic rule-audit input. This script measures only whether a
policy obeys the listed scope, provenance, cutoff, and history constraints; it
does not measure prediction quality or learner outcomes.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from typing import Any, Mapping
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "data" / "fixtures" / "member-b-memory-cases.json"
SCOPE_FIXTURE = ROOT / "data" / "fixtures" / "member-b-capability-scope-ablation-v1.json"
SCOPE_CONFIG = ROOT / "algorithms" / "configs" / "capability-scope-ablation.json"
SCOPE_WORKER = ROOT / "algorithms" / "evaluation" / "memory_scope_ablation_worker.py"
COMPARISON_REPORT = ROOT / "docs" / "算法设计" / "能力记忆对照报告.md"
if str(ROOT / "algorithms" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "algorithms" / "src"))

from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business  # noqa: E402


POLICIES = ("per_goal_records", "shared_checkbox", "scope_evidence_ledger")
REPORT_VERSION = "member-b-memory-report-v2"
CURRENT_METHOD = "scope_evidence_ledger"
POSITIVE = {"verified_independent", "self_reported", "assisted_success", "passed_independence_unknown"}
NEGATIVE = {"observed_difficulty", "assisted_difficulty", "failed_independence_unknown"}
DEPTH = {"basic": 0, "application": 1, "deep": 2}


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def _canonical(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_capability_scope_experiment() -> dict[str, Any]:
    """Run scope ablations in a fresh child interpreter, outside the API process."""
    input_started = perf_counter()
    if not SCOPE_FIXTURE.is_file() or not SCOPE_CONFIG.is_file() or not SCOPE_WORKER.is_file():
        missing = [str(path.relative_to(ROOT)) for path in (SCOPE_FIXTURE, SCOPE_CONFIG, SCOPE_WORKER) if not path.is_file()]
        return {
            "report_version": "capability-scope-isolated-report-v1",
            "status": "not_run",
            "reason": "required input, config, or isolated worker is missing",
            "missing_paths": missing,
            "model_calls": 0,
            "search_calls": 0,
            "database_calls": 0,
        }
    try:
        scope_fixture = json.loads(SCOPE_FIXTURE.read_text(encoding="utf-8"))
        memory_fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        config = json.loads(SCOPE_CONFIG.read_text(encoding="utf-8"))
        expected_scope_id = config.get("dataset_id")
        if scope_fixture.get("dataset_id") != expected_scope_id:
            raise ValueError("scope config dataset_id does not match the input fixture")
        cases = scope_fixture.get("cases")
        if not isinstance(cases, list) or not cases:
            raise ValueError("scope fixture has no executable cases")
        case_ids = [case.get("case_id") for case in cases if isinstance(case, Mapping)]
        if len(case_ids) != len(cases) or len(case_ids) != len(set(case_ids)):
            raise ValueError("scope fixture case IDs are missing or duplicated")
        assignments = config.get("splits", {})
        split_ids = [case_id for values in assignments.values() if isinstance(values, list) for case_id in values]
        fixture_families = {case.get("case_family"): case.get("split") for case in cases}
        if set(split_ids) != set(fixture_families) or len(split_ids) != len(set(split_ids)):
            raise ValueError("scope config split families do not match fixture family assignments")
        for case in cases:
            if assignments.get(case.get("split")) is None or case.get("case_family") not in assignments[case["split"]]:
                raise ValueError(f"case family {case.get('case_family')} is not assigned to its declared split")
        payload = json.dumps({"scope_fixture": scope_fixture, "memory_fixture": memory_fixture}, ensure_ascii=False)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return {
            "report_version": "capability-scope-isolated-report-v1",
            "status": "failed",
            "reason": f"{type(exc).__name__}: {exc}",
            "model_calls": 0,
            "search_calls": 0,
            "database_calls": 0,
        }

    started = perf_counter()
    child_environment = dict(os.environ)
    child_environment["PYTHONIOENCODING"] = "utf-8"
    child_environment["PYTHONUTF8"] = "1"
    command = [sys.executable, str(SCOPE_WORKER)]
    process = None
    try:
        process = subprocess.run(
            command,
            cwd=ROOT,
            input=payload,
            text=True,
            encoding="utf-8",
            capture_output=True,
            env=child_environment,
            timeout=300,
            check=False,
        )
        worker_elapsed = round(perf_counter() - started, 8)
        output = json.loads(process.stdout) if process.stdout.strip() else None
        if not isinstance(output, Mapping):
            raise ValueError("isolated worker did not return a JSON object")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError) as exc:
        return {
            "report_version": "capability-scope-isolated-report-v1",
            "status": "failed",
            "reason": f"{type(exc).__name__}: {exc}",
            "worker_command": command,
            "worker_elapsed_seconds": round(perf_counter() - started, 8),
            "worker_retries": 0,
            "worker_return_code": process.returncode if process is not None else None,
            "worker_stdout_excerpt": process.stdout[:1000] if process is not None else "",
            "worker_stderr_excerpt": process.stderr[:2000] if process is not None else "",
            "model_calls": 0,
            "search_calls": 0,
            "database_calls": 0,
        }

    required_axes = {"coverage", "depth", "context", "identity", "explicit_mapping"}
    observed_axes = set(output.get("ablations", {}))
    axis_failure = required_axes - observed_axes
    payload_failures = list(output.get("failures", [])) if isinstance(output.get("failures"), list) else []
    if axis_failure:
        payload_failures.append({"missing_axes": sorted(axis_failure), "status": "not_run"})
    pipeline = output.get("pipeline", {}) if isinstance(output.get("pipeline"), Mapping) else {}
    lifecycle = pipeline.get("lifecycle_requirements", {}) if isinstance(pipeline.get("lifecycle_requirements"), Mapping) else {}
    required_lifecycle = {
        "unmapped", "unknown", "assisted_and_helped_answer", "correction",
        "correction_keeps_superseded_history", "rollback_history", "history_cutoff",
        "revoked_mapping_keeps_source_history", "version_change_rejected_by_both_consumers",
    }
    missing_lifecycle = required_lifecycle - set(lifecycle)
    if missing_lifecycle:
        payload_failures.append({"missing_lifecycle_checks": sorted(missing_lifecycle), "status": "not_run"})
    scope_result = {
        **dict(output),
        "status": "completed" if process.returncode == 0 and not payload_failures and output.get("status") == "completed" else "failed",
        "failure_count": len(payload_failures),
        "failures": payload_failures,
        "input_sources": {
            "scope_fixture": {"path": str(SCOPE_FIXTURE.relative_to(ROOT)).replace("\\", "/"), "sha256": _sha256(SCOPE_FIXTURE)},
            "memory_pipeline_fixture": {"path": str(FIXTURE.relative_to(ROOT)).replace("\\", "/"), "sha256": _sha256(FIXTURE)},
            "config": {"path": str(SCOPE_CONFIG.relative_to(ROOT)).replace("\\", "/"), "sha256": _sha256(SCOPE_CONFIG)},
            "worker_source": {"path": str(SCOPE_WORKER.relative_to(ROOT)).replace("\\", "/"), "sha256": _sha256(SCOPE_WORKER)},
        },
        "worker_execution": {
            "command": command,
            "return_code": process.returncode,
            "attempt_count": 1,
            "retry_count": 0,
            "elapsed_seconds": worker_elapsed,
            "stdout_bytes": len(process.stdout.encode("utf-8")),
            "stderr_excerpt": process.stderr[:1000],
        },
        "model_calls": 0,
        "search_calls": 0,
        "database_calls": 0,
        "provider_fallbacks": 0,
        "worker_processes": 1,
        "worker_retries": 0,
        "experiment_elapsed_seconds": round(perf_counter() - input_started, 8),
    }
    return scope_result


def _input_signature(execution: Mapping[str, Any]) -> str:
    stable = {
        "authorized_events": execution.get("authorized_events", []),
        "current_graph": execution.get("current_graph", {}),
        "current_graphs": execution.get("current_graphs", []),
        "history_cutoff": execution.get("history_cutoff"),
        "trusted_event_ids": execution.get("trusted_event_ids", []),
        "trusted_event_order": execution.get("trusted_event_order", {}),
        "scope_map": execution.get("scope_map", {}),
    }
    return hashlib.sha256(_canonical(stable).encode("utf-8")).hexdigest()


def _eligible_events(execution: Mapping[str, Any]) -> dict[str, Any]:
    raw = execution.get("authorized_events", [])
    raw = raw if isinstance(raw, list) else []
    cutoff_value = execution.get("history_cutoff")
    if isinstance(cutoff_value, Mapping):
        cutoff = _parse_time(cutoff_value.get("recorded_at"))
        cutoff_sequence = cutoff_value.get("server_sequence")
    else:
        cutoff = _parse_time(cutoff_value)
        cutoff_sequence = None
    if cutoff is None:
        raise ValueError("fixture history_cutoff must be timezone-aware ISO-8601")
    order = execution.get("trusted_event_order", {})
    order = order if isinstance(order, Mapping) else {}

    candidates: list[dict[str, Any]] = []
    excluded_ids: set[str] = set()
    for event in raw:
        if not isinstance(event, Mapping):
            continue
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            continue
        recorded = _parse_time(event.get("recorded_at"))
        occurred = _parse_time(event.get("occurred_at"))
        if recorded is None or occurred is None or recorded > cutoff or occurred > cutoff:
            excluded_ids.add(event_id)
            continue
        if cutoff_sequence is not None:
            seq = order.get(event_id)
            if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0 or seq > cutoff_sequence:
                excluded_ids.add(event_id)
                continue
        candidates.append(dict(event))

    time_eligible_raw = list(candidates)
    by_id: dict[str, dict[str, Any]] = {}
    conflict_ids: set[str] = set()
    for event in candidates:
        event_id = event["event_id"]
        previous = by_id.get(event_id)
        if previous is None:
            by_id[event_id] = event
        elif _canonical(previous) != _canonical(event):
            conflict_ids.add(event_id)
    for event_id in conflict_ids:
        by_id.pop(event_id, None)

    def key(event: Mapping[str, Any]) -> tuple[datetime, int, str]:
        event_id = str(event["event_id"])
        seq = order.get(event_id)
        if not isinstance(seq, int) or isinstance(seq, bool):
            seq = 2**63 - 1
        return (_parse_time(event.get("recorded_at")) or cutoff, seq, event_id)

    events = sorted(by_id.values(), key=key)
    time_eligible_raw.sort(key=key)
    ids = {event["event_id"] for event in events}
    superseded_ids = {
        event.get("supersedes_event_id")
        for event in events
        if isinstance(event.get("supersedes_event_id"), str) and event.get("supersedes_event_id") in ids
    }
    effective = [event for event in events if event["event_id"] not in superseded_ids]
    raw_ids = [event.get("event_id") for event in raw if isinstance(event, Mapping) and isinstance(event.get("event_id"), str)]
    all_ids = set(raw_ids)
    excluded_ids.update(all_ids - ids - conflict_ids)
    return {
        "events": events,
        "time_eligible_raw": time_eligible_raw,
        "effective_events": effective,
        "conflict_ids": sorted(conflict_ids),
        "superseded_ids": sorted(superseded_ids),
        "excluded_ids": sorted(excluded_ids),
        "raw_ids": raw_ids,
    }


def _event_status(event: Mapping[str, Any], trusted_ids: set[str]) -> str:
    kind = event.get("kind")
    if kind == "self_report":
        return "self_reported"
    if kind != "assessment":
        return "unclassified"
    assessment = event.get("assessment") if isinstance(event.get("assessment"), Mapping) else {}
    result = assessment.get("result")
    mode = assessment.get("grading_mode")
    independence = assessment.get("independence")
    if mode == "mock":
        return "mock_only"
    if result == "inconclusive" or result not in {"passed", "failed"}:
        return "inconclusive"
    if independence == "assisted":
        return "assisted_success" if result == "passed" else "assisted_difficulty"
    if independence == "independent" and mode in {"deterministic", "model_reviewed"}:
        if event.get("event_id") not in trusted_ids:
            return "assessment_unverified"
        return "verified_independent" if result == "passed" else "observed_difficulty"
    return "passed_independence_unknown" if result == "passed" else "failed_independence_unknown"


def _aggregate(statuses: list[str]) -> str:
    if any(item in POSITIVE for item in statuses) and any(item in NEGATIVE for item in statuses):
        return "conflicted"
    if "verified_independent" in statuses:
        return "verified_independent"
    if "observed_difficulty" in statuses:
        return "observed_difficulty"
    if "assisted_success" in statuses:
        return "assisted_performance"
    if "assisted_difficulty" in statuses:
        return "assisted_performance_with_difficulty"
    if "passed_independence_unknown" in statuses:
        return "assessment_unknown_independence"
    if "failed_independence_unknown" in statuses:
        return "observed_failure_unknown_independence"
    if "self_reported" in statuses:
        return "self_reported"
    if "mock_only" in statuses:
        return "mock_only"
    if "inconclusive" in statuses:
        return "inconclusive"
    return "unknown"


def _resolve(value: Any, aliases: Mapping[str, Any]) -> Any:
    if not isinstance(value, str):
        return value
    current, seen = value, set()
    while current in aliases and isinstance(aliases[current], str):
        if current in seen:
            return None
        seen.add(current)
        current = aliases[current]
    return current


def _canonical_scope(scope: Mapping[str, Any], mapping: Mapping[str, Any]) -> tuple[Any, tuple[Any, ...], Any]:
    cap_aliases = mapping.get("capability_aliases", {})
    cov_aliases = mapping.get("coverage_aliases", {})
    cap_aliases = cap_aliases if isinstance(cap_aliases, Mapping) else {}
    cov_aliases = cov_aliases if isinstance(cov_aliases, Mapping) else {}
    capability = _resolve(scope.get("capability_id"), cap_aliases)
    coverage = scope.get("coverage", [])
    if not isinstance(coverage, list):
        coverage = []
    coverage_ids = tuple(sorted({_resolve(item, cov_aliases) for item in coverage if isinstance(item, str)}))
    return capability, coverage_ids, scope.get("depth")


def _target_nodes(graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    result = []
    default_goal = graph.get("goal_id")
    for node in graph.get("nodes", []) if isinstance(graph.get("nodes"), list) else []:
        if isinstance(node, Mapping) and isinstance(node.get("node_id"), str):
            result.append({**dict(node), "goal_id": node.get("goal_id", default_goal)})
    return result


def _case_graphs(execution: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    graphs = execution.get("current_graphs")
    if isinstance(graphs, list) and graphs and all(isinstance(graph, Mapping) for graph in graphs):
        return list(graphs)
    graph = execution.get("current_graph", {})
    return [graph] if isinstance(graph, Mapping) else []


def _case_targets(execution: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [node for graph in _case_graphs(execution) for node in _target_nodes(graph)]


def _targets_with_reuse(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    locations: dict[str, list[str]] = defaultdict(list)
    for target in targets:
        for event_id in target.get("event_refs", []):
            locations[event_id].append(target["node_id"])
    result = deepcopy(targets)
    for target in result:
        target["reuse_positions"] = {
            event_id: locations[event_id]
            for event_id in target.get("event_refs", [])
            if len(locations[event_id]) > 1
        }
    return result


def _run_per_goal(execution: Mapping[str, Any], selected: Mapping[str, Any]) -> dict[str, Any]:
    mapping = execution.get("scope_map", {})
    mapping = mapping if isinstance(mapping, Mapping) else {}
    trusted_ids = set(execution.get("trusted_event_ids", []))
    nodes = _case_targets(execution)
    event_records = selected["events"]
    active = selected["effective_events"]
    event_states = {event["event_id"]: _event_status(event, trusted_ids) for event in event_records}
    targets: list[dict[str, Any]] = []
    for node in nodes:
        node_scope = node.get("scope") if isinstance(node.get("scope"), Mapping) else {}
        wanted = _canonical_scope(node_scope, mapping)
        matches = []
        for event in active:
            event_scope = event.get("scope") if isinstance(event.get("scope"), Mapping) else {}
            if _canonical_scope(event_scope, mapping) == wanted and wanted[0] is not None and wanted[1]:
                matches.append(event)
        refs = [event["event_id"] for event in matches]
        statuses = [event_states[ref] for ref in refs]
        targets.append({
            "goal_id": node.get("goal_id"), "node_id": node["node_id"],
            "evidence_status": _aggregate(statuses) if statuses else "unknown",
            "event_refs": refs, "matched_event_statuses": statuses,
        })
    targets = _targets_with_reuse(targets)
    per_event_copies = Counter(event_id for target in targets for event_id in target["event_refs"])
    retained_rows = [event_id for target in targets for event_id in target["event_refs"]]
    retained_set = set(retained_rows)
    # Keep superseded/unmatched records in the local history once; active rows
    # matched in multiple target-local stores are intentionally duplicated.
    retained_rows.extend(
        event["event_id"] for event in event_records if event["event_id"] not in retained_set
    )
    return {
        "current_targets": targets,
        "event_status_by_id": event_states,
        "history": {
            "retained_event_ids": retained_rows,
            "superseded_event_ids": selected["superseded_ids"],
            "conflicted_event_ids": selected["conflict_ids"],
            "excluded_event_ids": selected["excluded_ids"],
            "event_history_rows": len(retained_rows),
            "event_history_rows_by_event_id": dict(Counter(retained_rows)),
            "target_record_rows": sum(per_event_copies.values()),
            "target_record_rows_by_event_id": dict(per_event_copies),
        },
    }


def _run_shared_checkbox(execution: Mapping[str, Any], selected: Mapping[str, Any]) -> dict[str, Any]:
    graphs = _case_graphs(execution)
    nodes = _case_targets(execution)
    by_node_id = {node["node_id"]: node for node in nodes}
    auxiliary = execution.get("auxiliary", {})
    auxiliary = auxiliary if isinstance(auxiliary, Mapping) else {}
    old_titles = auxiliary.get("historical_node_titles", {})
    old_titles = old_titles if isinstance(old_titles, Mapping) else {}
    # The deliberately weak baseline globally stores one boolean by display title.
    title_state: dict[str, tuple[bool, str]] = {}
    eligible_raw = selected["time_eligible_raw"]
    excluded = set(selected["excluded_ids"])
    # It applies cutoff filtering but otherwise ignores identity, help and trust.
    for event in eligible_raw:
        event_id = event.get("event_id")
        if event_id in excluded:
            continue
        source = by_node_id.get(event.get("node_id"), {})
        title = source.get("title") if isinstance(source.get("title"), str) else old_titles.get(event.get("node_id"))
        if not isinstance(title, str):
            continue
        checked: bool | None = None
        if event.get("kind") == "self_report":
            checked = True
        elif event.get("kind") == "assessment":
            assessment = event.get("assessment") if isinstance(event.get("assessment"), Mapping) else {}
            if assessment.get("result") == "passed":
                checked = True
            elif assessment.get("result") == "failed":
                checked = False
        if checked is not None:
            title_state[title] = (checked, str(event_id))

    edges = [edge for graph in graphs for edge in graph.get("edges", []) if isinstance(graph.get("edges", []), list)]
    parents: dict[str, list[str]] = defaultdict(list)
    if isinstance(edges, list):
        for edge in edges:
            if isinstance(edge, Mapping) and isinstance(edge.get("source_id"), str) and isinstance(edge.get("target_id"), str):
                parents[edge["target_id"]].append(edge["source_id"])

    def ancestors(node_id: str) -> list[str]:
        found: list[str] = []
        stack = list(parents.get(node_id, []))
        seen: set[str] = set()
        while stack:
            parent = stack.pop()
            if parent in seen:
                continue
            seen.add(parent)
            found.append(parent)
            stack.extend(parents.get(parent, []))
        return found

    targets: list[dict[str, Any]] = []
    for node in nodes:
        title = node.get("title")
        support_ids: list[str] = []
        checked = False
        direct = title_state.get(title) if isinstance(title, str) else None
        if direct and direct[0]:
            checked = True
            support_ids.append(direct[1])
        for parent_id in ancestors(node["node_id"]):
            parent = by_node_id.get(parent_id, {})
            parent_title = parent.get("title")
            inherited = title_state.get(parent_title) if isinstance(parent_title, str) else None
            if inherited and inherited[0]:
                checked = True
                support_ids.append(inherited[1])
        targets.append({
            "goal_id": node.get("goal_id"), "node_id": node["node_id"],
            "evidence_status": "checked" if checked else "unchecked",
            "event_refs": [], "ephemeral_support_event_ids": sorted(set(support_ids)),
        })
    return {
        "current_targets": _targets_with_reuse(targets),
        "event_status_by_id": {},
        "history": {
            "retained_event_ids": [], "superseded_event_ids": [],
            "conflicted_event_ids": [], "excluded_event_ids": selected["excluded_ids"],
            "event_history_rows": 0, "event_history_rows_by_event_id": {}, "target_record_rows": 0,
            "target_record_rows_by_event_id": {},
        },
    }


def _run_scope_ledger(execution: Mapping[str, Any]) -> dict[str, Any]:
    states = [build_learner_state_from_business(
        deepcopy(execution.get("authorized_events", [])),
        deepcopy(graph),
        deepcopy(execution.get("history_cutoff")),
        server_trusted_event_ids=deepcopy(execution.get("trusted_event_ids", [])),
        server_trusted_event_order=deepcopy(execution.get("trusted_event_order", {})),
        server_scope_map=deepcopy(execution.get("scope_map", {})),
    ) for graph in _case_graphs(execution)]
    targets = [
        {key: deepcopy(target.get(key)) for key in ("goal_id", "node_id", "evidence_status", "event_refs")}
        for state in states for target in state.get("current_graph_targets", [])
    ]
    targets = _targets_with_reuse(targets)
    event_rows: dict[str, Mapping[str, Any]] = {}
    for state in states:
        for row in state.get("event_ledger", []):
            event_rows.setdefault(row["event_id"], row)
    status_by_id = {event_id: row["evidence_status"] for event_id, row in event_rows.items()}
    history_ids = list(event_rows)
    conflict_ids = sorted({row["event_id"] for state in states for row in state.get("event_id_conflicts", [])})
    all_raw_ids = set(event["event_id"] for event in execution.get("authorized_events", []) if isinstance(event, Mapping) and isinstance(event.get("event_id"), str))
    history_id_set = set(history_ids)
    excluded = sorted(all_raw_ids - history_id_set - set(conflict_ids))
    superseded = sorted({
        row["event_id"] for row in state.get("event_ledger", []) if row.get("effective") is False
    })
    return {
        "current_targets": targets,
        "event_status_by_id": status_by_id,
        "history": {
            "retained_event_ids": history_ids,
            "superseded_event_ids": superseded,
            "conflicted_event_ids": conflict_ids,
            "excluded_event_ids": excluded,
            "event_history_rows": len(event_rows),
            "event_history_rows_by_event_id": dict(Counter(history_ids)),
            "target_record_rows": sum(len(target.get("event_refs", [])) for target in targets),
            "target_record_rows_by_event_id": dict(Counter(ref for target in targets for ref in target.get("event_refs", []))),
        },
    }


def _check_expectations(case: Mapping[str, Any], result: Mapping[str, Any]) -> list[dict[str, Any]]:
    expected = case.get("expectations", {})
    expected = expected if isinstance(expected, Mapping) else {}
    targets = {target["node_id"]: target for target in result.get("current_targets", [])}
    history = result.get("history", {})
    history = history if isinstance(history, Mapping) else {}
    failures: list[dict[str, Any]] = []

    def fail(code: str, expected_value: Any, actual_value: Any, node_id: str | None = None) -> None:
        item = {"constraint": code, "expected": expected_value, "actual": actual_value}
        if node_id is not None:
            item["node_id"] = node_id
        failures.append(item)

    for node_id, wanted in (expected.get("target_states", {}) or {}).items():
        actual = targets.get(node_id, {}).get("evidence_status")
        if actual != wanted:
            fail("target_state", wanted, actual, node_id)
    for node_id, forbidden in (expected.get("must_not_states", {}) or {}).items():
        actual = targets.get(node_id, {}).get("evidence_status")
        if actual in forbidden:
            fail("forbidden_target_state", f"not in {forbidden}", actual, node_id)
    for node_id in expected.get("must_have_no_refs", []):
        actual = targets.get(node_id, {}).get("event_refs", [])
        if actual:
            fail("no_event_refs", [], actual, node_id)
    for node_id in expected.get("must_not_reference_event_ids", []):
        actual_nodes = [target["node_id"] for target in targets.values() if node_id in target.get("event_refs", [])]
        if actual_nodes:
            fail("event_not_referenced", [], actual_nodes)
    retained = set(history.get("retained_event_ids", []))
    for event_id in expected.get("must_retain_event_ids", []):
        if event_id not in retained:
            fail("event_history_retained", event_id, sorted(retained))
    for event_id in expected.get("must_exclude_event_ids", []):
        if event_id not in set(history.get("excluded_event_ids", [])):
            fail("event_excluded_by_cutoff", event_id, history.get("excluded_event_ids", []))
    for event_id in expected.get("must_supersede_event_ids", []):
        if event_id not in set(history.get("superseded_event_ids", [])):
            fail("event_superseded", event_id, history.get("superseded_event_ids", []))
    for event_id in expected.get("must_conflict_event_ids", []):
        if event_id not in set(history.get("conflicted_event_ids", [])):
            fail("event_id_conflict_quarantined", event_id, history.get("conflicted_event_ids", []))
    for event_id in expected.get("must_include_refs", []):
        actual_nodes = [target["node_id"] for target in targets.values() if event_id in target.get("event_refs", [])]
        if not actual_nodes:
            fail("event_reference_visible", event_id, [])
    for event_id, wanted in (expected.get("must_event_statuses", {}) or {}).items():
        actual = result.get("event_status_by_id", {}).get(event_id)
        if actual != wanted:
            fail("event_status", wanted, actual)
    for node_id in expected.get("must_reuse_same_event_id", []):
        target = targets.get(node_id, {})
        refs = target.get("event_refs", [])
        if not target.get("reuse_positions"):
            fail("same_source_reference_reused_without_copy", "reuse position visible", refs, node_id)
    row_limit = expected.get("max_ledger_rows_per_event_id")
    if isinstance(row_limit, int):
        rows_by_id = history.get("event_history_rows_by_event_id", {})
        excess = {event_id: count for event_id, count in rows_by_id.items() if count > row_limit}
        if excess:
            fail("no_duplicate_target_rows", row_limit, excess)
    if expected.get("must_conflict_positive_negative") is True:
        actual = [target["evidence_status"] for target in targets.values()]
        if "conflicted" not in actual:
            fail("preserve_positive_negative_conflict", "conflicted", actual)
    return failures


def evaluate_fixture(fixture_path: Path = FIXTURE) -> dict[str, Any]:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("memory fixture must contain non-empty cases")
    evaluated: list[dict[str, Any]] = []
    summary: dict[str, dict[str, int]] = {
        name: {"case_count": 0, "cases_with_failures": 0, "constraint_failures": 0,
               "retained_event_rows": 0, "target_record_rows": 0, "visible_event_refs": 0}
        for name in POLICIES
    }
    for case in cases:
        if not isinstance(case, Mapping) or not isinstance(case.get("execution"), Mapping):
            raise ValueError(f"case {case.get('case_id') if isinstance(case, Mapping) else '?'} has no executable inputs")
        execution = case["execution"]
        for required in ("authorized_events", "current_graph", "history_cutoff", "trusted_event_ids", "trusted_event_order", "scope_map"):
            if required not in execution:
                raise ValueError(f"case {case.get('case_id')} execution missing {required}")
        selected = _eligible_events(execution)
        signature = _input_signature(execution)
        outputs = {
            "per_goal_records": _run_per_goal(execution, selected),
            "shared_checkbox": _run_shared_checkbox(execution, selected),
            "scope_evidence_ledger": _run_scope_ledger(execution),
        }
        policies: dict[str, Any] = {}
        for name, output in outputs.items():
            failures = _check_expectations(case, output)
            policies[name] = {
                **output,
                "raw_event_id_refs": list(selected["raw_ids"]),
                "input_signature": signature,
                "failure_reasons": failures,
            }
            counts = summary[name]
            counts["case_count"] += 1
            counts["cases_with_failures"] += bool(failures)
            counts["constraint_failures"] += len(failures)
            counts["retained_event_rows"] += int(output["history"]["event_history_rows"])
            counts["target_record_rows"] += int(output["history"]["target_record_rows"])
            counts["visible_event_refs"] += sum(len(target.get("event_refs", [])) for target in output["current_targets"])
        evaluated.append({
            "case_id": case["case_id"],
            "case_family": case.get("case_family"),
            "raw_event_id_refs": list(selected["raw_ids"]),
            "target_node_ids": [node["node_id"] for node in _case_targets(execution)],
            "history_cutoff": execution["history_cutoff"],
            "input_signature": signature,
            "policies": policies,
        })
    signatures_per_case = [set(item["policies"][name]["input_signature"] for name in POLICIES) for item in evaluated]
    if any(len(signatures) != 1 for signatures in signatures_per_case):
        raise AssertionError("policies did not consume the same per-case input")
    result = {
        "fixture_id": fixture.get("dataset_id"),
        "fixture_source_kind": fixture.get("source_kind"),
        "case_count": len(evaluated),
        "policy_names": list(POLICIES),
        "same_input_per_policy_verified": True,
        "summary": summary,
        "cases": evaluated,
        "interpretation": "synthetic behavior-constraint audit only; not predictive accuracy, calibration, mastery or user-effect evidence",
        "bkt": {"enabled": False, "calibration": "uncalibrated baseline; excluded from this comparison"},
    }
    return _attach_failure_protocol(result)


def _attach_failure_protocol(result: dict[str, Any]) -> dict[str, Any]:
    """Separate current-method failures from expected weak-baseline defects.

    This is intentionally derived from the actual per-case failure lists. The
    weak baselines are comparative references and must not change the current
    method's CLI exit status.
    """
    current_failures: list[dict[str, Any]] = []
    baseline_failures: list[dict[str, Any]] = []
    for case in result.get("cases", []):
        if not isinstance(case, Mapping):
            continue
        case_id = case.get("case_id")
        policies = case.get("policies", {})
        if not isinstance(policies, Mapping):
            continue
        for policy_name, policy in policies.items():
            if not isinstance(policy, Mapping):
                continue
            reasons = policy.get("failure_reasons", [])
            if not isinstance(reasons, list):
                continue
            for reason in reasons:
                if not isinstance(reason, Mapping):
                    continue
                item = {
                    "case_id": case_id,
                    "policy": policy_name,
                    "constraint": reason.get("constraint"),
                    "expected": deepcopy(reason.get("expected")),
                    "actual": deepcopy(reason.get("actual")),
                }
                if "node_id" in reason:
                    item["node_id"] = reason["node_id"]
                if policy_name == CURRENT_METHOD:
                    current_failures.append(item)
                else:
                    baseline_failures.append(item)
    result.update({
        "report_version": REPORT_VERSION,
        "current_method": CURRENT_METHOD,
        "status": "completed_with_failures" if current_failures else "completed",
        "failures": current_failures,
        "baseline_failures": baseline_failures,
    })
    return result


def render_report(result: Mapping[str, Any], run_id: str) -> str:
    summary = result["summary"]
    lines = [
        "# 能力记忆策略对照报告",
        "",
        f"- 本次运行：`{run_id}`；完整逐例结果：`../../artifacts/reports/{run_id}/report.json`。",
        f"- 夹具：`{result['fixture_id']}`（{result['fixture_source_kind']}），{result['case_count']} 个可执行模拟案例。",
        f"- 报告协议：`{result.get('report_version', 'legacy')}`；当前方法 `{result.get('current_method', CURRENT_METHOD)}` 状态 `{result.get('status', 'unknown')}`；当前失败 {len(result.get('failures', []))}，弱基线缺陷 {len(result.get('baseline_failures', []))}。",
        f"- 三个策略每例消费同一事件、当前图、映射和历史截点：{result['same_input_per_policy_verified']}。",
        "- 行为约束验证使用模拟授权事件及模拟信任 sidecar；它测试业务适配与账本代码，不等于已接入真实服务端授权流水。",
        "- 本报告仅检查规则行为约束；合成案例不提供能力预测准确率、校准或用户效果证据。BKT 默认关闭、未校准，未参与比较。",
        "",
        "## 聚合结果（由各策略实际输出计算）",
        "",
        "| 策略 | 案例数 | 有约束失败的案例 | 约束失败数 | 保留事件行 | 目标记录/引用行 | 可见事件引用 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    display = {
        "per_goal_records": "每目标独立记录（参照基线）",
        "shared_checkbox": "简单共享勾选（参照基线）",
        "scope_evidence_ledger": "当前范围证据账本",
    }
    for name in POLICIES:
        item = summary[name]
        lines.append(
            f"| {display[name]} | {item['case_count']} | {item['cases_with_failures']} | {item['constraint_failures']} | "
            f"{item['retained_event_rows']} | {item['target_record_rows']} | {item['visible_event_refs']} |"
        )
    scope = result.get("capability_scope_ablation") if isinstance(result.get("capability_scope_ablation"), Mapping) else None
    if scope is not None:
        pipeline = scope.get("pipeline", {}) if isinstance(scope.get("pipeline"), Mapping) else {}
        lines.extend([
            "",
            "## 能力范围隔离消融与下游接线",
            "",
            f"- 状态 `{scope.get('status')}`；隔离子进程 {scope.get('worker_processes', 0)} 个；失败 {scope.get('failure_count', 0)}。",
            f"- scope 输入版本 `{scope.get('scope_fixture_id')}`；模型调用 {scope.get('model_calls', 0)}、搜索 {scope.get('search_calls', 0)}、数据库 {scope.get('database_calls', 0)}、重试 {scope.get('worker_retries', 0)}。",
            f"- ledger→planning→ranking: {pipeline.get('case_count', 0)} 个图案例；同图版本 {pipeline.get('all_same_graph_version')}；同一账本/图对象及消费后未变更 `{pipeline.get('all_consumers_received_same_ledger_and_graph_object')}`。",
            "| 单因素轴 | 案例 | 预期通过 | 失败 |",
            "|---|---:|---:|---:|",
        ])
        for axis, item in (scope.get("ablations", {}) or {}).items():
            if isinstance(item, Mapping):
                lines.append(f"| {axis} | {item.get('case_count', 0)} | {item.get('passed_case_count', 0)} | {item.get('failed_case_count', 0)} |")
        lines.extend([
            "",
            "该组为合成约束行为实验；隔离消融通过只表示相应保护规则确实影响候选匹配，不代表学习收益。",
        ])
    lines.extend([
        "",
        "## 逐例结果",
        "",
        "下表列出原始事件 ID、当前目标状态、复用位置、历史保留和该案例的约束失败原因。完整结构化输出在本次运行目录。",
        "",
    ])
    for case in result["cases"]:
        lines.extend([f"### {case['case_id']}", "", f"- 原始 event_id：`{case['raw_event_id_refs']}`", f"- 历史截点：`{case['history_cutoff']}`", ""])
        lines.append("| 策略 | 当前状态 | event_id 复用位置 | 保留/更正/冲突/截点排除 | 失败原因 |")
        lines.append("|---|---|---|---|---|")
        for name in POLICIES:
            policy = case["policies"][name]
            states = ", ".join(f"{target['node_id']}={target['evidence_status']}" for target in policy["current_targets"])
            reuse = {
                target["node_id"]: target["reuse_positions"]
                for target in policy["current_targets"] if target.get("reuse_positions")
            }
            history = policy["history"]
            history_text = (
                f"留存 {history['retained_event_ids']}；更正 {history['superseded_event_ids']}；"
                f"冲突 {history['conflicted_event_ids']}；截点排除 {history['excluded_event_ids']}"
            )
            failure_text = "；".join(item["constraint"] for item in policy["failure_reasons"]) or "无"
            lines.append(f"| {display[name]} | {states} | `{reuse}` | {history_text} | {failure_text} |")
        lines.append("")
    lines.extend([
        "## 基线和边界",
        "",
        "- **每目标独立记录**：参照算法按能力身份、覆盖、深度完全相等匹配；每个匹配目标保存自己的事件记录行，因此一个事件可在多个目标副本中重复出现。它不代表外部产品实现。",
        "- **简单共享勾选**：参照算法按显示标题保存一个布尔勾选，可沿当前图的父子边扩散；不持久化 event_id、范围、帮助条件、冲突或历史。它不代表外部产品实现。",
        "- **范围证据账本**：调用真实 `build_learner_state_from_business` 适配器和账本；信任只通过显式服务端 sidecar 传入，同一原始事件可以被多个目标引用，但 event ledger 只保留一条来源行。",
        "- 失败数来自每个案例的 `expectations` 对实际策略输出逐项比较，不预置对照数字。行为约束失败不等于模型预测误差。",
        "- 当前模拟输入不能证明预测有效。能力预测需要真实授权事件、帮助/反馈时点、任务家族隔离以及未来独立后测标签；相关条件见《帮助感知能力模型研究条件》。",
        "",
    ])
    return "\n".join(lines)


def write_run(result: dict[str, Any]) -> Path:
    run_id = f"member-b-memory-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    output_dir = ROOT / "artifacts" / "reports" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    markdown = render_report(result, run_id)
    result["run_id"] = run_id
    result["report_markdown"] = f"../../artifacts/reports/{run_id}/report.md"
    (output_dir / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "report.md").write_text(markdown, encoding="utf-8")
    (output_dir / "README.md").write_text(
        "# Member B memory benchmark report\n\n"
        "This report contains synthetic ledger behavior checks and isolated scope ablations. "
        "It contains no learner database data or model/search outputs.\n\n"
        f"Report: {run_id}/report.md\n\n"
        "Metrics are software-behavior results only; learning effect is not measured.\n",
        encoding="utf-8",
    )
    COMPARISON_REPORT.write_text(markdown, encoding="utf-8")
    return output_dir


def main() -> int:
    result = evaluate_fixture()
    _attach_failure_protocol(result)
    scope_result = run_capability_scope_experiment()
    result["capability_scope_ablation"] = scope_result
    if scope_result.get("status") != "completed":
        scope_failures = scope_result.get("failures", [])
        if not isinstance(scope_failures, list) or not scope_failures:
            scope_failures = [{"status": scope_result.get("status"), "reason": scope_result.get("reason", "scope ablation did not complete") }]
        result["failures"] = [*result.get("failures", []), *[
            {
                "case_id": str(item.get("case_id", item.get("requirement", "capability-scope-ablation"))),
                "policy": "capability_scope_ablation",
                "constraint": str(item.get("status", "scope_ablation_failed")),
                "expected": deepcopy(item.get("expected")),
                "actual": deepcopy(item),
            }
            for item in scope_failures if isinstance(item, Mapping)
        ]]
        result["status"] = "completed_with_failures"
    output_dir = write_run(result)
    print(json.dumps({
        "run_id": result["run_id"],
        "output_dir": str(output_dir),
        "fixture_id": result["fixture_id"],
        "case_count": result["case_count"],
        "status": result["status"],
        "failure_count": len(result["failures"]),
        "baseline_failure_count": len(result["baseline_failures"]),
        "summary": result["summary"],
        "same_input_per_policy_verified": result["same_input_per_policy_verified"],
        "bkt": result["bkt"],
        "capability_scope_ablation": {
            "status": scope_result.get("status"),
            "scope_fixture_id": scope_result.get("scope_fixture_id"),
            "axes": {key: {"case_count": value.get("case_count"), "passed": value.get("passed_case_count"), "failed": value.get("failed_case_count")} for key, value in scope_result.get("ablations", {}).items()},
            "pipeline_case_count": (scope_result.get("pipeline") or {}).get("case_count"),
            "pipeline_lifecycle_requirements": (scope_result.get("pipeline") or {}).get("lifecycle_requirements"),
            "model_calls": scope_result.get("model_calls", 0),
            "worker_elapsed_seconds": (scope_result.get("worker_execution") or {}).get("elapsed_seconds"),
        },
    }, ensure_ascii=False, indent=2))
    return 1 if result["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
