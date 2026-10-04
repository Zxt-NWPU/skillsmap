"""Experiment failures must reach the top-level report and command exit code."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from algorithms.evaluation import run_core_benchmark as core
from algorithms.evaluation import run_graph_benchmark as graph


class BenchmarkFailureTests(unittest.TestCase):
    def test_configured_missing_entrypoint_fails_but_unconfigured_one_is_not_run(self):
        missing = core._invoke_owner_entrypoint("dialogue_1", "algorithms/evaluation/nonexistent-review-entrypoint.py", "test")
        self.assertEqual(missing["status"], "entrypoint_failed")
        self.assertEqual(core._invoke_owner_entrypoint("dialogue_1", "", "test")["status"], "not_run")

    def test_child_timeout_and_invalid_json_are_reported(self):
        script = "algorithms/evaluation/run_graph_benchmark.py"
        with patch.object(core.subprocess, "run", side_effect=subprocess.TimeoutExpired(script, 300)):
            self.assertEqual(core._invoke_owner_entrypoint("dialogue_1", script, "test")["status"], "entrypoint_failed")
        for stdout in (b"not JSON", b"{}", b"[]"):
            with self.subTest(stdout=stdout):
                process = subprocess.CompletedProcess([], 0, stdout=stdout, stderr=b"")
                with patch.object(core.subprocess, "run", return_value=process):
                    self.assertEqual(core._invoke_owner_entrypoint("dialogue_1", script, "test")["status"], "invalid_report")

    def test_peer_failures_reach_report_and_nonzero_cli_exit(self):
        for status in ("entrypoint_failed", "invalid_report", "completed_with_nonzero_exit"):
            with self.subTest(status=status):
                invocation = {"status": status, "reason": "simulated test failure", "runs": []}
                with patch.object(core, "_invoke_owner_entrypoint", return_value=invocation), patch.object(
                    core, "write_run_report", return_value=Path("not-written-test-report.json")
                ):
                    report, output = core.run_core_benchmark()
                self.assertEqual(report["run_status"], "measured_with_failures")
                execution_failures = [row for row in report["failures"] if row.get("failure_class") == "experiment_execution_failure"]
                self.assertEqual(len(execution_failures), 2)
                with patch.object(core, "run_core_benchmark", return_value=(report, output)), redirect_stdout(StringIO()):
                    self.assertEqual(core.main(), 1)

    def test_explicit_not_run_is_not_an_execution_failure(self):
        with patch.object(core, "_invoke_owner_entrypoint", return_value={"status": "not_run", "runs": []}), patch.object(
            core, "write_run_report", return_value=Path("not-written-test-report.json")
        ):
            report, output = core.run_core_benchmark()
        self.assertFalse(report["failures"])
        with patch.object(core, "run_core_benchmark", return_value=(report, output)), redirect_stdout(StringIO()):
            self.assertEqual(core.main(), 0)

    def test_graph_revision_expectation_failure_causes_nonzero_exit(self):
        report = {"generation_replay": [{"expectations_met": True}], "revision_methods": {"constrained_revision": {"expectation_failures": ["wrong result"]}}}
        with patch.object(graph, "run_benchmark", return_value=report), redirect_stdout(StringIO()):
            self.assertEqual(graph.main([]), 1)
        report["revision_methods"]["constrained_revision"]["expectation_failures"] = []
        with patch.object(graph, "run_benchmark", return_value=report), redirect_stdout(StringIO()):
            self.assertEqual(graph.main([]), 0)


if __name__ == "__main__":
    unittest.main()
