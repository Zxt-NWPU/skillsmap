"""Regression tests for the memory sub-experiment's owner failure protocol."""

from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from evaluation import run_memory_benchmark as runner


class MemoryFailurePropagationTests(unittest.TestCase):
    @staticmethod
    def _inject_failure(result, policy_name: str) -> dict:
        policy = result["cases"][0]["policies"][policy_name]
        policy["failure_reasons"].append({
            "constraint": "fault_injection_probe",
            "expected": "expected-value",
            "actual": "injected-regression",
        })
        return result

    def _run_patched_main(self, result):
        def fake_write(saved_report):
            saved_report["run_id"] = "fault-injection-run"
            return Path("unused-report")

        with (
            patch.object(runner, "evaluate_fixture", return_value=result),
            patch.object(runner, "write_run", side_effect=fake_write) as write_run,
            patch("builtins.print"),
        ):
            exit_code = runner.main()
        return exit_code, write_run.call_args.args[0]

    def test_current_ledger_fault_makes_cli_return_nonzero_and_is_saved(self):
        injected = self._inject_failure(runner.evaluate_fixture(), "scope_evidence_ledger")

        exit_code, saved_report = self._run_patched_main(injected)

        self.assertEqual(exit_code, 1)
        self.assertEqual(saved_report["status"], "completed_with_failures")
        self.assertEqual(len(saved_report["failures"]), 1)
        self.assertEqual(saved_report["failures"][0]["policy"], "scope_evidence_ledger")
        self.assertEqual(saved_report["failures"][0]["constraint"], "fault_injection_probe")
        self.assertTrue(saved_report["baseline_failures"])

    def test_baseline_only_fault_stays_in_baseline_failures_and_cli_passes(self):
        injected = self._inject_failure(runner.evaluate_fixture(), "shared_checkbox")

        exit_code, saved_report = self._run_patched_main(injected)

        self.assertEqual(exit_code, 0)
        self.assertEqual(saved_report["status"], "completed")
        self.assertEqual(saved_report["failures"], [])
        self.assertTrue(any(
            item["constraint"] == "fault_injection_probe" and item["policy"] == "shared_checkbox"
            for item in saved_report["baseline_failures"]
        ))


if __name__ == "__main__":
    unittest.main()
