from __future__ import annotations

import json
from pathlib import Path
import subprocess
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from algorithms.evaluation import run_core_benchmark as core
from algorithms.evaluation.run_planning_benchmark import evaluate_fixture as evaluate_planning_fixture
from algorithms.evaluation.run_resource_benchmark import evaluate_fixture as evaluate_resource_fixture


class CoreOwnedEvaluationTests(unittest.TestCase):
    def _invoke(self, *, stdout: bytes, return_code: int = 0, report: dict | None = None):
        with TemporaryDirectory() as temporary:
            repo = Path(temporary)
            script = repo / "algorithms/evaluation/fake_owner.py"
            script.parent.mkdir(parents=True)
            script.touch()
            report_path = repo / "artifacts/reports/owner-run/report.json"
            report_path.parent.mkdir(parents=True)
            report_path.write_text(json.dumps(report or {"cases": [], "methods": {}}), encoding="utf-8")
            process = subprocess.CompletedProcess([], return_code, stdout=stdout, stderr=b"owner diagnostic")
            entry = {"script": "algorithms/evaluation/fake_owner.py", "fixture": "fixtures/input.json", "config": "configs/owner.json", "timeout_seconds": 1}
            with patch.object(core, "REPO_ROOT", repo), patch.object(core.subprocess, "run", return_value=process):
                return core._invoke_configured_evaluation("synthetic_owner", entry)

    def test_missing_and_timed_out_required_evaluation_do_not_look_not_run_or_passed(self):
        missing = core._invoke_configured_evaluation("resource_ranking_v3", {"script": "missing.py"})
        self.assertEqual("entrypoint_failed", missing["status"])

        with patch.object(core.subprocess, "run", side_effect=subprocess.TimeoutExpired("owner.py", 1)):
            timed_out = core._invoke_configured_evaluation("resource_ranking_v3", {
                "script": "algorithms/evaluation/run_resource_benchmark.py",
                "fixture": "fixtures/input.json", "config": "configs/owner.json", "timeout_seconds": 1,
            })
        self.assertEqual("timed_out", timed_out["status"])

    def test_invalid_stdout_missing_report_and_nonzero_exit_are_explicit(self):
        invalid = self._invoke(stdout=b"not json")
        self.assertEqual("invalid_report", invalid["status"])
        missing_report = self._invoke(stdout=json.dumps({"report": "artifacts/reports/missing/report.json"}).encode())
        self.assertEqual("invalid_report", missing_report["status"])

        valid_report = {"run_status": "measured", "failure_count": 0, "cases": [], "methods": {}}
        with TemporaryDirectory() as temporary:
            repo = Path(temporary)
            script = repo / "algorithms/evaluation/fake_owner.py"
            script.parent.mkdir(parents=True)
            script.touch()
            report_path = repo / "artifacts/reports/owner-run/report.json"
            report_path.parent.mkdir(parents=True)
            report_path.write_text(json.dumps(valid_report), encoding="utf-8")
            process = subprocess.CompletedProcess([], 3, stdout=json.dumps({"report": str(report_path)}).encode(), stderr=b"exit error")
            entry = {"script": "algorithms/evaluation/fake_owner.py", "fixture": "f.json", "config": "c.json", "timeout_seconds": 1}
            with patch.object(core, "REPO_ROOT", repo), patch.object(core.subprocess, "run", return_value=process):
                nonzero = core._invoke_configured_evaluation("synthetic_owner", entry)
        self.assertEqual("completed_with_nonzero_exit", nonzero["status"])
        self.assertEqual(valid_report, nonzero["raw_report"])

    def test_owner_report_is_consumed_verbatim_without_aggregator_scoring(self):
        raw = {"run_status": "measured", "failure_count": 0, "cases": [{"case_id": "case-1"}], "methods": {"owner-method": {"version": "v1"}}}
        with TemporaryDirectory() as temporary:
            repo = Path(temporary)
            script = repo / "algorithms/evaluation/fake_owner.py"
            script.parent.mkdir(parents=True)
            script.touch()
            report_path = repo / "artifacts/reports/owner-run/report.json"
            report_path.parent.mkdir(parents=True)
            report_path.write_text(json.dumps(raw), encoding="utf-8")
            process = subprocess.CompletedProcess([], 0, stdout=json.dumps({"report": str(report_path)}).encode(), stderr=b"")
            entry = {"script": "algorithms/evaluation/fake_owner.py", "fixture": "f.json", "config": "c.json", "timeout_seconds": 1}
            with patch.object(core, "REPO_ROOT", repo), patch.object(core.subprocess, "run", return_value=process):
                result = core._invoke_configured_evaluation("synthetic_owner", entry)
        self.assertEqual("executed", result["status"])
        self.assertEqual(raw, result["raw_report"])
        self.assertFalse(result["scoring_performed_by_aggregator"])

    def test_owner_specific_protocol_checks_accept_complete_paired_reports_and_reject_empty_ones(self):
        root = Path(__file__).resolve().parents[2]
        resource_fixture = json.loads((root / "data/fixtures/member-b-resource-ranking-v4.json").read_text(encoding="utf-8"))
        planning_fixture = json.loads((root / "data/fixtures/member-b-planning-ranking-v2.json").read_text(encoding="utf-8"))
        resource_report = evaluate_resource_fixture(resource_fixture)
        planning_report = evaluate_planning_fixture(planning_fixture)
        resource_checks = core._owned_evaluation_protocol_checks("resource_ranking_v4", {"status": "executed", "raw_report": resource_report})
        planning_checks = core._owned_evaluation_protocol_checks("planning_ranking_v2", {"status": "executed", "raw_report": planning_report})
        self.assertTrue(resource_checks)
        self.assertTrue(planning_checks)
        self.assertTrue(all(check["status"] == "measured_pass" for check in [*resource_checks, *planning_checks]))
        for check in [*resource_checks, *planning_checks]:
            rate = check["pass_rate"]
            self.assertEqual(rate["value"], rate["numerator"] / rate["denominator"])
            self.assertEqual(rate["denominator"], 1, "This is one aggregate protocol assertion, not per-case scoring")

        malformed = {"status": "executed", "raw_report": {"cases": [], "cost": {"model_calls": 0, "search_calls": 0, "http_requests": 0}}}
        failed = core._owned_evaluation_protocol_checks("resource_ranking_v4", malformed)
        self.assertEqual("measured_fail", failed[0]["status"])
        self.assertEqual(failed[0]["pass_rate"], {"value": 0.0, "status": "measured", "numerator": 0, "denominator": 1})


if __name__ == "__main__":
    unittest.main()
