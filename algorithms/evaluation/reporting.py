"""Minimal run metadata and atomic JSON report writing."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def git_snapshot(repository_root: Path) -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(["git", *args], cwd=repository_root, check=True, capture_output=True, text=True, timeout=5)
            return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    return {
        "commit": git("rev-parse", "HEAD"),
        "working_tree_status": git("status", "--short"),
    }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_run_report(output_root: Path, run_id: str, report: Mapping[str, Any]) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", run_id):
        raise ValueError("run_id must be a safe path segment")
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "report.json"
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    fd, temp_name = tempfile.mkstemp(prefix="report-", suffix=".tmp", dir=run_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.remove(temp_name)
    return target


def aggregate_peer_experiment_reports(
    reports_root: Path,
    namespaces: tuple[str, ...] = ("dialogue_1", "dialogue_2"),
) -> dict[str, Any]:
    """Discover peer-owned reports and copy their reported results without rescoring them.

    A peer report opts in with an exact ``experiment_namespace``. The evaluator preserves
    its methods and metrics as opaque output, adding only discovery and contract status.
    """
    expected = tuple(dict.fromkeys(str(name) for name in namespaces))
    collected: dict[str, list[dict[str, Any]]] = {name: [] for name in expected}
    invalid: dict[str, list[dict[str, str]]] = {name: [] for name in expected}
    if reports_root.exists():
        for path in sorted(reports_root.glob("*/report.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                continue
            if not isinstance(payload, Mapping):
                continue
            namespace = payload.get("experiment_namespace")
            if namespace not in collected:
                continue
            missing = [key for key in ("run_id", "environment", "methods", "metrics") if key not in payload]
            if missing:
                invalid[str(namespace)].append({"path": str(path), "reason": "missing_required_fields:" + ",".join(missing)})
                continue
            collected[str(namespace)].append({
                "run_id": payload.get("run_id"),
                "run_status": payload.get("run_status", payload.get("status", "reported")),
                "config_id": payload.get("config_id"),
                "data_version": payload.get("data_version"),
                "code": payload.get("code"),
                "environment": payload.get("environment"),
                "elapsed_seconds": payload.get("elapsed_seconds"),
                "methods": payload.get("methods"),
                "metrics": payload.get("metrics"),
                "failures": payload.get("failures", []),
                "report_path": str(path),
            })
    return {
        namespace: {
            "status": "aggregated" if collected[namespace] else ("invalid_report" if invalid[namespace] else "not_run"),
            "runs": collected[namespace],
            "invalid_reports": invalid[namespace],
            "scoring_performed_by_aggregator": False,
        }
        for namespace in expected
    }
