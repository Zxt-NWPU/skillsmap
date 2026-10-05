"""Executable owner fixtures share format checks across both audit entrypoints."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from algorithms.evaluation import audit_fixtures as audit
from algorithms.evaluation import run_core_benchmark as core
from algorithms.evaluation.core import classify_fixture_format, validate_owner_fixture


class FixtureAuditTests(unittest.TestCase):
    @staticmethod
    def _memory_fixture():
        return {
            "source_kind": "hand_written_simulated",
            "cases": [{
                "case_id": "memory-shape-test", "case_family": "scope-test",
                "execution": {
                    "authorized_events": [],
                    "current_graph": {"nodes": [], "edges": []},
                    "history_cutoff": "2026-10-04T12:00:00Z",
                    "trusted_event_ids": [], "trusted_event_order": {}, "scope_map": {},
                },
                # Intentionally counterfactual: the audit may validate its shape,
                # but only the memory owner can execute and score this expectation.
                "expectations": {"target_states": {"not-in-graph": "verified_independent"}},
            }],
        }

    @staticmethod
    def _graph_fixture():
        return {
            "source_kind": "hand_written_simulated",
            "cases": [{
                "case_id": "graph-shape-test", "case_family": "scope-test",
                "algorithm_input": {}, "expected": {},
            }],
            "generation_replay_cases": [{
                "case_id": "generation-shape-test", "algorithm_input": {}, "expected": {},
            }],
        }

    def _audit_both(self, payload, *, raw_text=None):
        config = {"splits": {"development": ["scope-test"], "validation": [], "frozen_test": []}}
        with TemporaryDirectory() as temporary:
            repo = Path(temporary)
            fixture = repo / "data" / "fixtures" / "member-b-owner-cases.json"
            fixture.parent.mkdir(parents=True)
            fixture.write_text(raw_text if raw_text is not None else json.dumps(payload), encoding="utf-8")
            config_path = repo / "algorithms" / "configs" / "core-benchmark.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with patch.object(core, "REPO_ROOT", repo):
                core_result = core._validate_fixtures(config)
            with patch.object(audit, "REPO_ROOT", repo), patch.object(audit, "git_snapshot", return_value={}), patch.object(
                audit, "write_run_report", return_value=repo / "not-written-report.json",
            ) as write_report, redirect_stdout(StringIO()):
                exit_code = audit.main()
            audit_result = write_report.call_args.args[2]
            return core_result, audit_result, exit_code

    def test_repository_owner_fixtures_are_recognized_without_rescoring(self):
        repo = Path(__file__).resolve().parents[2]
        for name in ("member-b-graph-cases.json", "member-b-memory-cases.json"):
            with self.subTest(name=name):
                payload = json.loads((repo / "data" / "fixtures" / name).read_text(encoding="utf-8"))
                result = validate_owner_fixture(payload)
                self.assertTrue(result["valid"], result["errors"])
                self.assertEqual("owner_executable_format_recognized", result["status"])
                self.assertEqual(len(payload["cases"]), result["executable_case_count"])

    def test_valid_memory_shape_and_counterfactual_expectations_pass_both_audits(self):
        core_result, audit_result, exit_code = self._audit_both(self._memory_fixture())
        self.assertEqual(0, exit_code)
        self.assertEqual([], core_result["failures"])
        self.assertEqual([], audit_result["failures"])
        self.assertEqual([], audit_result["not_run_fixtures"])
        self.assertEqual("memory_owner_executable_replay", audit_result["fixtures"]["member-b-owner-cases.json"]["detected_format"])
        self.assertEqual("not_applicable", audit_result["metrics"]["algorithm_quality"]["status"])

    def test_malformed_memory_fields_stay_in_owner_format_and_fail_both_audits(self):
        for field, bad_value in (
            ("authorized_events", {}), ("authorized_events", ["not-an-event"]),
            ("current_graph", []), ("current_graph", {"nodes": {}, "edges": []}),
            ("history_cutoff", None), ("history_cutoff", "2026-10-04T12:00:00"),
            ("history_cutoff", {"recorded_at": "2026-10-04T12:00:00Z", "server_sequence": True}),
            ("history_cutoff", {"recorded_at": "2026-10-04T12:00:00Z", "server_sequence": -1}),
            ("trusted_event_ids", {}), ("trusted_event_order", {"event": True}),
            ("scope_map", []), ("current_graphs", [{}]),
        ):
            with self.subTest(field=field, value=bad_value):
                payload = self._memory_fixture()
                payload["cases"][0]["execution"][field] = bad_value
                self.assertEqual("memory_owner_executable_replay", classify_fixture_format(payload))
                core_result, audit_result, exit_code = self._audit_both(payload)
                self.assertEqual(1, exit_code)
                self.assertEqual("measured_fail", core_result["status"])
                self.assertEqual(core_result["failures"], audit_result["failures"])
                self.assertTrue(core_result["failures"])

    def test_missing_memory_execution_cutoff_or_expectations_are_failures(self):
        for field in ("execution", "expectations", "history_cutoff"):
            with self.subTest(field=field):
                payload = self._memory_fixture()
                if field == "history_cutoff":
                    payload["cases"][0]["execution"].pop(field)
                else:
                    payload["cases"][0].pop(field)
                core_result, audit_result, exit_code = self._audit_both(payload)
                self.assertEqual(1, exit_code)
                self.assertEqual(core_result["failures"], audit_result["failures"])
                self.assertTrue(core_result["failures"])

    def test_structured_history_cutoff_and_optional_graph_array_are_preserved(self):
        for sequence in (1, None):
            with self.subTest(sequence=sequence):
                payload = self._memory_fixture()
                execution = payload["cases"][0]["execution"]
                execution["history_cutoff"] = {"recorded_at": "2026-10-04T12:00:00Z", "server_sequence": sequence}
                execution["current_graphs"] = [deepcopy(execution["current_graph"])]
                before = deepcopy(payload)
                self.assertTrue(validate_owner_fixture(payload)["valid"])
                self.assertEqual(before, payload)

    def test_malformed_graph_and_generation_replay_fail_both_audits(self):
        for section, field in (("cases", "algorithm_input"), ("cases", "expected"), ("generation_replay_cases", "expected"), ("generation_replay_cases", "case_id")):
            with self.subTest(section=section, field=field):
                payload = self._graph_fixture()
                payload[section][0][field] = []
                self.assertEqual("owner_executable_replay", classify_fixture_format(payload))
                core_result, audit_result, exit_code = self._audit_both(payload)
                self.assertEqual(1, exit_code)
                self.assertEqual(core_result["failures"], audit_result["failures"])
                self.assertTrue(core_result["failures"])
                self.assertTrue(audit_result["fixtures"]["member-b-owner-cases.json"]["malformed_executable_case_ids"])

    def test_generation_only_owner_format_is_not_misclassified_as_descriptive(self):
        for keep_empty_cases in (True, False):
            with self.subTest(keep_empty_cases=keep_empty_cases):
                payload = self._graph_fixture()
                payload["cases"] = []
                if not keep_empty_cases:
                    payload.pop("cases")
                core_result, audit_result, exit_code = self._audit_both(payload)
                self.assertEqual(0, exit_code)
                self.assertEqual([], core_result["failures"])
                result = audit_result["fixtures"]["member-b-owner-cases.json"]
                self.assertEqual("owner_executable_replay", result["detected_format"])
                self.assertEqual(1, result["generation_replay_case_count"])

    def test_unknown_fixture_remains_not_run_in_both_audits(self):
        core_result, audit_result, exit_code = self._audit_both({"cases": [None]})
        self.assertEqual(0, exit_code)
        self.assertEqual("measured_with_not_run", core_result["status"])
        self.assertEqual("not_run", audit_result["fixtures"]["member-b-owner-cases.json"]["status"])
        self.assertEqual(["member-b-owner-cases.json"], audit_result["not_run_fixtures"])

    def test_invalid_json_and_root_are_recorded_as_failures_by_both_audits(self):
        for payload, text in (([], None), ({}, "{malformed JSON")):
            with self.subTest(payload=payload, text=text):
                core_result, audit_result, exit_code = self._audit_both(payload, raw_text=text)
                self.assertEqual(1, exit_code)
                self.assertEqual(core_result["failures"], audit_result["failures"])
                self.assertTrue(core_result["failures"])

    def test_owner_fixture_failures_reach_core_report_and_cli_exit(self):
        payload = self._memory_fixture()
        payload["cases"][0]["execution"]["history_cutoff"] = None
        validation, _audit_result, _exit_code = self._audit_both(payload)
        with patch.object(core, "_validate_fixtures", return_value=validation), patch.object(
            core, "_invoke_owner_entrypoint", return_value={"status": "not_run", "runs": []},
        ), patch.object(core, "aggregate_peer_experiment_reports", return_value={}), patch.object(
            core, "write_run_report", return_value=Path("not-written-test-report.json"),
        ):
            report, output = core.run_core_benchmark()
        self.assertEqual("measured_with_failures", report["run_status"])
        self.assertTrue(report["fixture_validation"]["failures"])
        with patch.object(core, "run_core_benchmark", return_value=(report, output)), redirect_stdout(StringIO()):
            self.assertEqual(1, core.main())


if __name__ == "__main__":
    unittest.main()
