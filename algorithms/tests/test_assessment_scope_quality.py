"""Scope, rubric privacy, and injection boundaries for authored rule checks."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re
import unittest

from skillsmap_algorithms.assessment.api import (
    get_practice_checks,
    get_public_checks,
    grade_answer,
    grade_business_answer,
)


SQL_NULL_ID = "check-sql-null-predicate"
SQL_NULL_COVERAGE = ["filter-null-with-is-null"]
ROOT = Path(__file__).resolve().parents[2]


class AssessmentScopeQualityTests(unittest.TestCase):
    def setUp(self):
        self.check = get_public_checks(SQL_NULL_ID)[0]

    def grade(self, answer, *, help_used="none_reported", check=None, observation=None):
        context = {
            "check": deepcopy(check or self.check),
            "answer": {"answer": answer, "help_used": help_used},
        }
        if observation is not None:
            context["trusted_observation"] = observation
        return grade_answer(context)

    def test_new_sql_null_check_accepts_documented_spellings_and_only_local_coverage(self):
        for answer in ("email IS NULL", "email ISNULL"):
            with self.subTest(answer=answer):
                result = self.grade(answer)
                self.assertEqual(result["result"], "passed")
                self.assertEqual(result["coverage"], SQL_NULL_COVERAGE)
                self.assertEqual(result["independence"], "unknown")
                self.assertEqual(result["rubric_version"], "sql-null-predicate-v1")

    def test_support_matrix_audits_each_configured_question_exactly_once(self):
        objective = json.loads((ROOT / "algorithms" / "configs" / "assessment-objective.json").read_text(encoding="utf-8"))
        frontend = json.loads((ROOT / "algorithms" / "configs" / "assessment-frontend.json").read_text(encoding="utf-8"))
        configured = [item["check_id"] for item in [*objective["checks"], *frontend["checks"]]]
        document = (ROOT / "docs" / "算法设计" / "规则练习支持矩阵.md").read_text(encoding="utf-8")
        audited = [item.strip() for item in re.findall(r"^\|\s*(check-[^|]+)\s*\|", document, re.MULTILINE)]
        sources = (ROOT / "docs" / "算法设计" / "规则题目来源与范围核验.md").read_text(encoding="utf-8")
        self.assertEqual(len(configured), 29)
        self.assertEqual(len(audited), len(set(audited)))
        self.assertEqual(set(audited), set(configured))
        self.assertTrue(all(check_id in sources for check_id in configured))

    def test_known_sql_null_errors_fail_but_unlisted_text_is_inconclusive(self):
        for answer in ("email = NULL", "email IS NOT NULL"):
            with self.subTest(answer=answer):
                self.assertEqual(self.grade(answer)["result"], "failed")
        for answer in ("", "email IS NULL because NULL means missing", "__import__('os').system('whoami')"):
            with self.subTest(answer=answer):
                self.assertEqual(self.grade(answer)["result"], "inconclusive")

    def test_wrong_scope_depth_context_or_version_cannot_be_scored_as_this_item(self):
        correct = "email IS NULL"
        for field, value in (
            ("depth", "deep"),
            ("context", "generic SQL without a database dialect"),
            ("coverage", ["all-sql"]),
        ):
            with self.subTest(field=field):
                check = deepcopy(self.check)
                check["scope"][field] = value
                result = self.grade(correct, check=check)
                self.assertEqual(result["result"], "inconclusive")
                self.assertEqual(result["coverage"], SQL_NULL_COVERAGE)

        check = deepcopy(self.check)
        check["rubric_version"] = "sql-null-predicate-v0"
        self.assertEqual(self.grade(correct, check=check)["result"], "inconclusive")

    def test_client_cannot_inject_scoring_identity_observation_or_private_rubric(self):
        outcome = grade_business_answer(
            self.check,
            {
                "answer": "email IS NULL",
                "help_used": "none_reported",
                "result": "passed",
                "independence": "independent",
                "reviewer_id": "trusted-reviewer",
                "check_id": "different-check",
                "trusted_observation": {"help_capture_complete": True, "help_seen": False, "isolated_check": True},
                "private_rubric": {"accepted_answers": ["anything"]},
            },
        )
        self.assertEqual(outcome["result"], "passed")
        self.assertEqual(outcome["independence"], "unknown")
        self.assertEqual(outcome["coverage"], SQL_NULL_COVERAGE)

    def test_server_observation_does_not_override_assisted_answer(self):
        result = grade_business_answer(
            self.check,
            {"answer": "email IS NULL", "help_used": "tutor"},
            server_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        )
        self.assertEqual(result["result"], "passed")
        self.assertEqual(result["independence"], "assisted")

    def test_public_question_projection_does_not_expose_private_key_or_audit_metadata(self):
        public = get_public_checks(SQL_NULL_ID)[0]
        serialized = repr(public)
        for private_key in (
            "criteria", "accepted_answers", "reference_answer", "accepted_variants",
            "prerequisites", "typical_error", "uncertainty_policy",
        ):
            self.assertNotIn(private_key, serialized)
        self.assertEqual(set(public), {"check_id", "scope", "question", "choices", "rubric_version", "status", "grading_mode"})

    def test_no_matching_item_is_unavailable_instead_of_an_invented_question(self):
        self.assertEqual(get_public_checks("unavailable-open-domain-check"), [])
        self.assertNotIn("unavailable-open-domain-check", {item["check_id"] for item in get_practice_checks()})

    def test_one_local_check_does_not_cover_a_broader_goal_node(self):
        from skillsmap_algorithms.learner_modeling.api import build_learner_state

        observation = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
        outcome = self.grade("email IS NULL", observation=observation)
        event = {
            "event_id": "sql-null-local-check",
            "goal_id": "goal-sql",
            "node_id": "sql-query-node",
            "scope": deepcopy(self.check["scope"]),
            "kind": "assessment",
            "note": "one fixed SQL NULL predicate check",
            "occurred_at": "2026-10-09T10:00:00Z",
            "recorded_at": "2026-10-09T10:00:00Z",
            "graph_version": 1,
            "assessment": outcome,
        }
        broader_scope = {
            **deepcopy(self.check["scope"]),
            "coverage": ["filter-null-with-is-null", "distinguish-null-from-empty-text", "combine-null-predicates"],
        }
        state = build_learner_state({
            "authorized_events": [event],
            "trusted_event_ids": [event["event_id"]],
            "current_graph": {
                "version": 1,
                "nodes": [{"node_id": "sql-query-node", "goal_id": "goal-sql", "scope": broader_scope}],
            },
            "history_cutoff": "2026-10-09T11:00:00Z",
        })
        self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")


if __name__ == "__main__":
    unittest.main()
