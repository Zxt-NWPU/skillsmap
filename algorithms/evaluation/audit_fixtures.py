"""Audit member-B fixture envelopes and the declared family split configuration."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "algorithms"))
sys.path.insert(0, str(REPO_ROOT / "algorithms" / "src"))

from evaluation.core import validate_case_fixture  # noqa: E402
from evaluation.reporting import git_snapshot, write_run_report  # noqa: E402
from evaluation.splits import split_case_families  # noqa: E402


def main() -> int:
    started = perf_counter()
    fixture_dir = REPO_ROOT / "data" / "fixtures"
    fixture_paths = sorted(fixture_dir.glob("member-b-*-cases.json"))
    reports: dict[str, dict] = {}
    all_cases = []
    not_run_fixtures = []
    for path in fixture_paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        cases = payload.get("cases", [])
        if payload.get("source_kind") == "hand_written_simulated":
            report = validate_case_fixture(payload)
            reports[path.name] = report
        else:
            report = {
                "status": "not_run",
                "reason": "owner-specific replay fixture; use its owner experiment entrypoint",
                "case_count": len(cases) if isinstance(cases, list) else 0,
            }
            reports[path.name] = report
            not_run_fixtures.append(path.name)
        all_cases.extend(cases if isinstance(cases, list) else [])

    config_path = REPO_ROOT / "algorithms" / "configs" / "core-benchmark.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assignments = {}
    for split, families in config["splits"].items():
        for family in families:
            if family in assignments:
                raise ValueError(f"case family assigned to multiple splits: {family}")
            assignments[family] = split
    split_report = split_case_families(all_cases, assignments)
    split_counts = {name: len(items) for name, items in split_report.items()}
    failures = [f"{name}:{error}" for name, report in reports.items() for error in report.get("errors", [])]
    elapsed = perf_counter() - started
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%d-%H%M%S") + "-member-b-fixture-audit"
    fixture_metric_status = "measured_fail" if failures else ("measured_with_not_run" if not_run_fixtures else "measured_pass")
    report = {
        "run_id": run_id,
        "run_kind": "fixture_protocol_audit_only",
        "created_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "code": git_snapshot(REPO_ROOT),
        "config_id": config.get("config_id"),
        "config_path": str(config_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "data_version": config.get("data_version"),
        "seed": config.get("seed"),
        "environment": {"python": sys.version.split()[0], "platform": sys.platform},
        "elapsed_seconds": round(elapsed, 6),
        "methods": {key: {"status": "not_run", "reason": "fixture audit is not an algorithm comparison"} for key in config.get("methods", {})},
        "fixtures": reports,
        "split_case_counts": split_counts,
        "failures": failures,
        "not_run_fixtures": not_run_fixtures,
        "metrics": {
            "fixture_schema_valid": {"value": None if not_run_fixtures and not failures else not failures, "status": fixture_metric_status, "failure_count": len(failures), "not_run_fixture_count": len(not_run_fixtures)},
            "algorithm_quality": {"value": None, "status": "not_applicable", "reason": "no algorithm comparison executed"},
            "model_calls_and_cost": {"value": None, "status": "not_measured", "reason": "no model or network calls made"},
        },
        "limitations": ["This checks fixture envelopes and family assignment only.", "Synthetic case validity does not establish domain correctness or learning benefit."],
    }
    output = write_run_report(REPO_ROOT / "artifacts" / "reports", run_id, report)
    print(json.dumps({"run_id": run_id, "report": str(output), "failures": failures, "split_case_counts": split_counts}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
