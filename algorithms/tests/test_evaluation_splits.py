from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms"))

from evaluation.splits import split_case_families, split_longitudinal_records  # noqa: E402


class EvaluationSplitTests(unittest.TestCase):
    def test_case_family_split_keeps_duplicates_together(self) -> None:
        cases = [
            {"case_id": "a1", "case_family": "family-a"},
            {"case_id": "a2", "case_family": "family-a"},
            {"case_id": "b1", "case_family": "family-b"},
        ]
        result = split_case_families(cases, {"family-a": "development", "family-b": "frozen_test"})
        self.assertEqual(["a1", "a2"], [item["case_id"] for item in result["development"]])
        self.assertEqual(["b1"], [item["case_id"] for item in result["frozen_test"]])

    def test_unassigned_or_invalid_family_assignment_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "unassigned case families"):
            split_case_families([{"case_id": "a1", "case_family": "missing"}], {})
        with self.assertRaisesRegex(ValueError, "invalid split"):
            split_case_families([{"case_id": "a1", "case_family": "family-a"}], {"family-a": "test"})

    def test_longitudinal_split_is_user_family_and_time_disjoint(self) -> None:
        records = [
            {"event_id": "e-train", "user_id": "u-train", "task_family": "f-train", "recorded_at": "2025-12-01T00:00:00Z"},
            {"event_id": "e-val", "user_id": "u-val", "task_family": "f-val", "recorded_at": "2026-03-01T00:00:00Z"},
            {"event_id": "e-test", "user_id": "u-test", "task_family": "f-test", "recorded_at": "2026-07-01T00:00:00Z"},
            {"event_id": "e-conflict", "user_id": "u-val", "task_family": "f-test", "recorded_at": "2026-07-01T00:00:00Z"},
            {"event_id": "e-too-late", "user_id": "u-train", "task_family": "f-train", "recorded_at": "2026-01-02T00:00:00Z"},
        ]
        result = split_longitudinal_records(
            records,
            {"u-train": "development", "u-val": "validation", "u-test": "frozen_test"},
            {"f-train": "development", "f-val": "validation", "f-test": "frozen_test"},
            {
                "development": {"start": None, "end": "2026-01-01T00:00:00Z"},
                "validation": {"start": "2026-01-01T00:00:00Z", "end": "2026-06-01T00:00:00Z"},
                "frozen_test": {"start": "2026-06-01T00:00:00Z", "end": None},
            },
        )
        self.assertEqual({"development": 1, "frozen_test": 1, "validation": 1}, result["counts"])
        self.assertEqual({"users": True, "task_families": True, "time_windows_predeclared": True}, result["disjointness"])
        self.assertEqual({"user_and_task_family_assignments_conflict", "outside_predeclared_time_window"}, {item["reason"] for item in result["rejected"]})

    def test_overlapping_time_windows_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "ordered and non-overlapping"):
            split_longitudinal_records(
                [], {}, {},
                {
                    "development": {"start": None, "end": "2026-04-01T00:00:00Z"},
                    "validation": {"start": "2026-03-01T00:00:00Z", "end": "2026-06-01T00:00:00Z"},
                    "frozen_test": {"start": "2026-06-01T00:00:00Z", "end": None},
                },
            )


if __name__ == "__main__":
    unittest.main()
