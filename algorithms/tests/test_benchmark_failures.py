"""Experiment failures must reach the top-level report and command exit code."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import unittest
import json
from tempfile import TemporaryDirectory
from unittest.mock import patch

from algorithms.evaluation import run_core_benchmark as core
from algorithms.evaluation import run_graph_benchmark as graph


class BenchmarkFailureTests(unittest.TestCase):
    @staticmethod
    def _synthetic_scope_ablation():
        axes = ("coverage", "depth", "context", "identity", "explicit_mapping")
        return {
            "status": "completed",
            "isolated_worker_process": True,
            "worker_execution": {"return_code": 0, "retry_count": 0},
            "ablations": {
                axis: {
                    "status": "measured", "case_count": 1, "passed_case_count": 1,
                    "failed_case_count": 0, "one_factor_change_only": True,
                }
                for axis in axes
            },
            "pipeline": {
                "status": "measured",
                "all_same_graph_version": True,
                "all_consumers_received_same_ledger_and_graph_object": True,
                "lifecycle_requirements": {"synthetic_protocol_probe": True},
            },
        }

    @classmethod
    def _with_scope_ablation(cls, invocation):
        invocation["runs"][0]["raw_result"]["capability_scope_ablation"] = cls._synthetic_scope_ablation()
        return invocation

    @staticmethod
    def _owner_entrypoint_sequence(graph_invocation, memory_invocation):
        def invoke(namespace, _script_relative, parent_run_id):
            result = graph_invocation if namespace == "dialogue_1" else memory_invocation
            for run in result.get("runs", []):
                run["run_id"] = parent_run_id
                run["parent_run_id"] = parent_run_id
            return result
        return invoke

    @staticmethod
    def _memory_v2_report(*, failures=None, baseline_failures=None, status=None):
        current_failures = list(failures or [])
        return {
            "fixture_id": "synthetic-memory-protocol-fixture",
            "fixture_source_kind": "hand_written_simulated",
            "case_count": 1,
            "policy_names": ["per_goal_records", "shared_checkbox", "scope_evidence_ledger"],
            "same_input_per_policy_verified": True,
            "summary": {"scope_evidence_ledger": {"case_count": 1}},
            "cases": [{"case_id": "case-1", "policies": {}}],
            "interpretation": "fault-injection protocol test only",
            "bkt": {"enabled": False},
            "run_id": "memory-protocol-injection",
            "report_markdown": "synthetic",
            "report_version": "member-b-memory-report-v2",
            "current_method": "scope_evidence_ledger",
            "status": status or ("completed_with_failures" if current_failures else "completed"),
            "failures": current_failures,
            "baseline_failures": list(baseline_failures or []),
        }

    def _invoke_memory_report(self, report, *, return_code=0):
        script = "algorithms/evaluation/run_memory_benchmark.py"
        with TemporaryDirectory() as temporary:
            repo = Path(temporary)
            entrypoint = repo / script
            entrypoint.parent.mkdir(parents=True)
            entrypoint.touch()
            output_dir = repo / "artifacts" / "reports" / "memory-protocol-injection"
            output_dir.mkdir(parents=True)
            (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
            process = subprocess.CompletedProcess(
                [], return_code,
                stdout=json.dumps({"output_dir": str(output_dir)}, ensure_ascii=False).encode("utf-8"),
                stderr=b"injected diagnostic",
            )
            with patch.object(core, "REPO_ROOT", repo), patch.object(core.subprocess, "run", return_value=process):
                return core._invoke_owner_entrypoint("dialogue_2", script, "test-parent")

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

    def test_explicit_peer_failure_marker_is_not_hidden_by_zero_exit(self):
        script = "algorithms/evaluation/run_memory_benchmark.py"
        payload = {"strategies": {}, "ledger_invariants": {}, "failures": ["declared probe failure"]}
        process = subprocess.CompletedProcess([], 0, stdout=json.dumps(payload).encode("utf-8"), stderr=b"")
        with patch.object(core.subprocess, "run", return_value=process):
            result = core._invoke_owner_entrypoint("dialogue_2", script, "test-parent")
        self.assertEqual("completed_with_reported_failures", result["status"])
        self.assertTrue(result["runs"][0]["reported_failures"])

    def test_memory_v2_current_method_failure_propagates_and_preserves_owner_report(self):
        failure = {
            "case_id": "case-1",
            "policy": "scope_evidence_ledger",
            "constraint": "current_target_evidence_state",
            "expected": "verified_independent",
            "actual": "unknown",
        }
        report = self._memory_v2_report(failures=[failure], baseline_failures=[{
            "case_id": "case-1", "policy": "shared_checkbox", "constraint": "weak_baseline_probe",
            "expected": "evidence_scoped", "actual": "shared", "status": "measured_fail",
        }])

        invocation = self._invoke_memory_report(report, return_code=0)

        self.assertEqual("completed_with_reported_failures", invocation["status"])
        run = invocation["runs"][0]
        self.assertEqual(report, run["raw_result"])
        self.assertEqual(str(Path(run["stdout_summary"]["output_dir"]) / "report.json"), run["source_report_path"])
        self.assertEqual(("artifacts", "reports", "memory-protocol-injection", "report.json"), Path(run["source_report_path"]).parts[-4:])
        self.assertEqual([failure], [item["reported_failure"] for item in run["reported_failures"]])
        self.assertEqual(report["baseline_failures"], run["metrics"]["memory_failure_protocol"]["baseline_failures"])
        self.assertEqual("injected diagnostic", run["stderr_excerpt"])

    def test_memory_v2_baseline_only_defect_does_not_fail_aggregator(self):
        baseline_failure = {
            "case_id": "case-1", "policy": "shared_checkbox", "constraint": "known_weak_baseline",
            "expected": "scoped", "actual": "shared", "failure_reasons": ["baseline-only"], "status": "measured_fail",
        }
        invocation = self._invoke_memory_report(
            self._memory_v2_report(baseline_failures=[baseline_failure]), return_code=0,
        )

        self.assertEqual("executed", invocation["status"])
        run = invocation["runs"][0]
        self.assertEqual([], run["reported_failures"])
        self.assertEqual([baseline_failure], run["raw_result"]["baseline_failures"])
        self.assertEqual("completed", run["metrics"]["memory_failure_protocol"]["status"])

    def test_memory_v2_malformed_protocol_is_invalid_report(self):
        malformed = self._memory_v2_report()
        malformed.pop("baseline_failures")

        invocation = self._invoke_memory_report(malformed)

        self.assertEqual("invalid_report", invocation["status"])
        self.assertIn("failure protocol fields", invocation["reason"])

    def test_memory_owner_rejects_outside_missing_and_invalid_json_reports(self):
        script = "algorithms/evaluation/run_memory_benchmark.py"
        with TemporaryDirectory() as temporary:
            repo = Path(temporary) / "repo"
            entrypoint = repo / script
            entrypoint.parent.mkdir(parents=True)
            entrypoint.touch()
            outside = Path(temporary) / "outside"
            outside.mkdir()
            (outside / "report.json").write_text(json.dumps(self._memory_v2_report()), encoding="utf-8")
            invalid = repo / "artifacts" / "reports" / "invalid-json"
            invalid.mkdir(parents=True)
            (invalid / "report.json").write_text("{invalid JSON", encoding="utf-8")
            missing = repo / "artifacts" / "reports" / "missing-report"
            for output_dir, reason in (
                (outside, "outside artifacts/reports"),
                (missing, "missing report.json"),
                (invalid, "JSONDecodeError"),
            ):
                with self.subTest(output_dir=output_dir.name):
                    process = subprocess.CompletedProcess(
                        [], 0, stdout=json.dumps({"output_dir": str(output_dir)}).encode("utf-8"), stderr=b"",
                    )
                    with patch.object(core, "REPO_ROOT", repo), patch.object(core.subprocess, "run", return_value=process):
                        result = core._invoke_owner_entrypoint("dialogue_2", script, "test-parent")
                    self.assertEqual("invalid_report", result["status"])
                    self.assertIn(reason, result["reason"])

    def test_memory_v2_nonzero_cli_exit_remains_failure_with_raw_current_failures(self):
        failure = {"case_id": "case-1", "policy": "scope_evidence_ledger", "constraint": "injected", "expected": "x", "actual": "y"}

        invocation = self._invoke_memory_report(self._memory_v2_report(failures=[failure]), return_code=1)

        self.assertEqual("completed_with_nonzero_exit", invocation["status"])
        self.assertEqual(failure, invocation["runs"][0]["reported_failures"][0]["reported_failure"])
        self.assertEqual(1, invocation["runs"][0]["return_code"])

    def test_memory_v2_failure_reaches_core_report_and_cli_but_baseline_does_not(self):
        current_failure = {"case_id": "case-1", "policy": "scope_evidence_ledger", "constraint": "injected", "expected": "x", "actual": "y"}
        graph_not_run = {"status": "not_run", "runs": []}
        invocation = self._with_scope_ablation(self._invoke_memory_report(self._memory_v2_report(failures=[current_failure])))
        peer_run = invocation["runs"][0]
        with patch.object(core, "_invoke_owner_entrypoint", side_effect=self._owner_entrypoint_sequence(graph_not_run, invocation)), patch.object(
            core, "aggregate_peer_experiment_reports", return_value={}
        ), patch.object(core, "write_run_report", return_value=Path("not-written-test-report.json")):
            report, output = core.run_core_benchmark()
        top_failure = next(item for item in report["failures"] if item.get("case_id") == "dialogue_2:experiment_entrypoint")
        self.assertEqual(peer_run["reported_failures"], top_failure["reported_failures"])
        self.assertEqual("completed_with_reported_failures", report["peer_experiment_results"]["dialogue_2"]["entrypoint_status"])
        with patch.object(core, "run_core_benchmark", return_value=(report, output)), redirect_stdout(StringIO()):
            self.assertEqual(core.main(), 1)

        baseline_only = self._with_scope_ablation(self._invoke_memory_report(self._memory_v2_report(baseline_failures=[{
            "case_id": "case-1", "policy": "shared_checkbox", "constraint": "known", "expected": "x", "actual": "y",
        }])))
        with patch.object(core, "_invoke_owner_entrypoint", side_effect=self._owner_entrypoint_sequence(graph_not_run, baseline_only)), patch.object(
            core, "aggregate_peer_experiment_reports", return_value={}
        ), patch.object(core, "write_run_report", return_value=Path("not-written-test-report.json")):
            baseline_report, baseline_output = core.run_core_benchmark()
        self.assertFalse(any(
            item.get("case_id") == "dialogue_2:experiment_entrypoint"
            for item in baseline_report["failures"]
        ))
        with patch.object(core, "run_core_benchmark", return_value=(baseline_report, baseline_output)), redirect_stdout(StringIO()):
            self.assertEqual(core.main(), 0)

    def test_prior_success_does_not_mask_current_peer_failure(self):
        invocation = {"status": "entrypoint_failed", "reason": "current timeout", "runs": []}
        prior = {
            "dialogue_1": {"status": "aggregated", "runs": [{"run_id": "old-success"}], "invalid_reports": []},
            "dialogue_2": {"status": "not_run", "runs": [], "invalid_reports": []},
        }
        with patch.object(core, "_invoke_owner_entrypoint", return_value=invocation), patch.object(
            core, "aggregate_peer_experiment_reports", return_value=prior
        ), patch.object(core, "write_run_report", return_value=Path("not-written-test-report.json")):
            report, _output = core.run_core_benchmark()
        peer = report["peer_experiment_results"]["dialogue_1"]
        self.assertEqual("entrypoint_failed", peer["entrypoint_status"])
        self.assertEqual("entrypoint_failed", peer["status"])
        self.assertIn("old-success", [item.get("run_id") for item in peer["runs"]])
        self.assertTrue(any(item.get("failure_class") == "experiment_execution_failure" for item in report["failures"]))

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

    def test_explicit_graph_not_run_is_not_failure_when_required_scope_ablation_ran(self):
        memory_completed = self._with_scope_ablation(self._invoke_memory_report(self._memory_v2_report()))
        with patch.object(core, "_invoke_owner_entrypoint", side_effect=self._owner_entrypoint_sequence(
            {"status": "not_run", "runs": []}, memory_completed,
        )), patch.object(
            core, "write_run_report", return_value=Path("not-written-test-report.json")
        ):
            report, output = core.run_core_benchmark()
        self.assertFalse(report["failures"])
        self.assertTrue(all(item["status"] == "not_run" for item in report["not_run_ablation_axes"]))
        with patch.object(core, "run_core_benchmark", return_value=(report, output)), redirect_stdout(StringIO()):
            self.assertEqual(core.main(), 0)

    def test_missing_required_scope_ablation_is_a_failure(self):
        invocation = self._invoke_memory_report(self._memory_v2_report())
        with patch.object(core, "_invoke_owner_entrypoint", side_effect=self._owner_entrypoint_sequence(
            {"status": "not_run", "runs": []}, invocation,
        )), patch.object(
            core, "write_run_report", return_value=Path("not-written-test-report.json")
        ):
            report, _output = core.run_core_benchmark()
        self.assertTrue(any(item.get("case_id") == "ablation:capability_scope" for item in report["failures"]))

    def test_graph_revision_expectation_failure_causes_nonzero_exit(self):
        report = {"generation_replay": [{"expectations_met": True}], "revision_methods": {"constrained_revision": {"expectation_failures": ["wrong result"]}}}
        with patch.object(graph, "run_benchmark", return_value=report), redirect_stdout(StringIO()):
            self.assertEqual(graph.main([]), 1)
        report["revision_methods"]["constrained_revision"]["expectation_failures"] = []
        report["single_factor_ablations"] = {"status": "measured_pass"}
        with patch.object(graph, "run_benchmark", return_value=report), redirect_stdout(StringIO()):
            self.assertEqual(graph.main([]), 0)


if __name__ == "__main__":
    unittest.main()
