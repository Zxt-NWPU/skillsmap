"""Algorithmic properties and counterexamples, not human learning evidence."""

import copy
import math
import unittest

from skillsmap_algorithms.experimental.common import ResearchInputError
from skillsmap_algorithms.experimental.diagnosis import observation_branches, rank_diagnostic_checks
from skillsmap_algorithms.experimental.rollout import plan_one_step, plan_two_steps
from skillsmap_algorithms.experimental.expansion import rank_expansions
from skillsmap_algorithms.experimental.wiki_policy import compare_wiki_policies
from tests.test_graph_evolution import candidate_shell, context, edge, graph, node


def diagnosis_context():
    return dict(priors={"skill": 0.5}, target_capability_ids=["skill"], minutes_remaining=2,
                checks=[dict(check_id="useful", capability_id="skill", minutes=1, guess=0, slip=0),
                        dict(check_id="noise", capability_id="skill", minutes=1, guess=0.5, slip=0.5)])


def rollout_context():
    def action(key, adds, probability=1, requires=None):
        outcomes = [dict(outcome_id="success", probability=probability, adds=adds)]
        if probability < 1:
            outcomes.append(dict(outcome_id="failure", probability=1 - probability, adds=[]))
        return dict(action_id=key, minutes=1, requires_all=requires or [], outcomes=outcomes)
    return dict(capability_ids=["bridge", "goal"], target_ids=["goal"], supported_ids=[],
                budgets=dict(minutes=2, calls=0, nodes=0), beam_width=12,
                actions=[action("tempting", ["goal"], 0.6), action("prepare", ["bridge"]),
                         action("finish", ["goal"], requires=["bridge"])])


def wiki_context():
    def policy(key, action):
        return dict(policy_id=key, routes={"issue": dict(action_id=action, minutes=1, wiki_item_ids=["wiki-1"])})
    return dict(authorized_wiki_item_ids=["wiki-1"], current_policy=policy("old", "wrong"),
                candidate_policies=[policy("new", "check")],
                validation_cases=[dict(case_id="v1", split="validation", issue_id="issue",
                                       acceptable_action_ids=["check"], minute_budget=1)])


class DiagnosisTests(unittest.TestCase):
    def test_informative_check_wins_and_entropy_is_exact(self):
        result = rank_diagnostic_checks(diagnosis_context())
        self.assertEqual(result["selected_check"]["check_id"], "useful")
        self.assertAlmostEqual(result["checks"][0]["expected_information_gain_bits"], 1)
        self.assertAlmostEqual(result["checks"][1]["expected_information_gain_bits"], 0)
        self.assertFalse(result["feedback_transition_applied"])

    def test_zero_reliability_supplies_no_information(self):
        ctx = diagnosis_context()
        ctx["checks"][0]["reliability"] = 0
        result = rank_diagnostic_checks(ctx)
        self.assertTrue(all(x["expected_information_gain_bits"] == 0 for x in result["checks"]))
        self.assertIsNone(result["selected_check"])

    def test_posterior_preserves_prior_in_expectation(self):
        for prior in (0, 0.2, 0.7, 1):
            branches = observation_branches(prior, guess=0.2, slip=0.1, reliability=0.8)
            self.assertAlmostEqual(sum(x["probability"] * x["posterior"] for x in branches), prior)

    def test_target_and_time_filter(self):
        ctx = diagnosis_context()
        ctx["minutes_remaining"] = 0
        self.assertIsNone(rank_diagnostic_checks(ctx)["selected_check"])
        ctx["minutes_remaining"] = 2
        ctx["target_capability_ids"] = ["another"]
        self.assertIsNone(rank_diagnostic_checks(ctx)["selected_check"])

    def test_malformed_probabilities_and_duplicate_ids(self):
        for bad in (True, float("nan"), float("inf"), -0.1, 1.1):
            ctx = diagnosis_context()
            ctx["priors"]["skill"] = bad
            with self.subTest(bad=bad), self.assertRaises(ResearchInputError):
                rank_diagnostic_checks(ctx)
        ctx = diagnosis_context()
        ctx["checks"].append(copy.deepcopy(ctx["checks"][0]))
        with self.assertRaises(ResearchInputError):
            rank_diagnostic_checks(ctx)

    def test_inputs_unchanged(self):
        ctx = diagnosis_context()
        before = copy.deepcopy(ctx)
        result = rank_diagnostic_checks(ctx)
        self.assertEqual(ctx, before)
        self.assertFalse(result["write_performed"])


class RolloutTests(unittest.TestCase):
    def test_two_steps_find_bridge_that_one_step_misses(self):
        self.assertEqual(plan_one_step(rollout_context())["selected_action"]["action_id"], "tempting")
        result = plan_two_steps(rollout_context())
        selected = result["selected_action"]
        self.assertEqual(selected["action_id"], "prepare")
        self.assertEqual(selected["branches"][0]["next_action_id"], "finish")
        self.assertGreater(selected["expected_utility_proxy"], 0.9)

    def test_no_overbudget_second_step(self):
        ctx = rollout_context()
        ctx["budgets"]["minutes"] = 1
        result = plan_two_steps(ctx)
        self.assertEqual(result["selected_action"]["action_id"], "tempting")
        self.assertTrue(all(branch["next_action_id"] is None for row in result["candidates"] for branch in row["branches"]))

    def test_or_prerequisites_and_model_calls(self):
        ctx = rollout_context()
        ctx["supported_ids"] = ["bridge"]
        ctx["actions"][2]["requires_all"] = []
        ctx["actions"][2]["requires_any"] = [["bridge", "goal"]]
        ctx["actions"][2]["model_calls"] = 1
        blocked = plan_two_steps(ctx)
        self.assertNotIn("finish", [x["action_id"] for x in blocked["candidates"]])
        ctx["budgets"]["calls"] = 1
        self.assertEqual(plan_two_steps(ctx)["selected_action"]["action_id"], "finish")

    def test_all_prerequisites_are_required(self):
        ctx = rollout_context()
        ctx["actions"] = [ctx["actions"][2]]
        self.assertEqual(plan_two_steps(ctx)["status"], "blocked")

    def test_invalid_transition_rejected(self):
        for bad in (float("nan"), 0.9, True):
            ctx = rollout_context()
            ctx["actions"][1]["outcomes"][0]["probability"] = bad
            with self.subTest(bad=bad), self.assertRaises(ResearchInputError):
                plan_two_steps(ctx)

    def test_unknown_capability_rejected(self):
        ctx = rollout_context()
        ctx["actions"][0]["outcomes"][0]["adds"] = ["invented"]
        with self.assertRaises(ResearchInputError):
            plan_two_steps(ctx)

    def test_risk_limit_is_hard_not_only_a_penalty(self):
        ctx = rollout_context()
        ctx["actions"][0]["risk_proxy"] = 0.9
        ctx["risk_limit"] = 0.1
        result = plan_two_steps(ctx)
        self.assertNotIn("tempting", [x["action_id"] for x in result["candidates"]])

    def test_search_is_bounded_and_reported(self):
        ctx = rollout_context()
        ctx["beam_width"] = 1
        result = plan_two_steps(ctx)
        self.assertTrue(result["search_truncated"])
        self.assertLessEqual(result["evaluated_second_step_actions"], 4)
        self.assertFalse(result["optimality_claim"])

    def test_does_not_change_evidence(self):
        ctx = rollout_context()
        before = copy.deepcopy(ctx)
        result = plan_two_steps(ctx)
        self.assertEqual(ctx, before)
        self.assertTrue(result["hypothetical_states_only"])


class ExpansionTests(unittest.TestCase):
    def make_context(self):
        base = graph()
        operations = [{"op": "add_node", "value": node("new", "字段校验", "detail", ["字段校验"], context="网页表单")},
                      {"op": "add_edge", "value": edge("new-edge", "n-form", "new")}]
        patch = candidate_shell(base, operations)
        return dict(goal=context(base)["goal"], graph=base, new_node_budget=1, minutes_remaining=3,
                    candidates=[dict(candidate_id="expand", patch=patch, estimated_minutes=2,
                                     goal_relevance=1, evidence_gap=1, checkability=1)])

    def test_uses_public_validator_and_preserves_pending(self):
        result = rank_expansions(self.make_context())
        self.assertEqual(result["selected_candidate"]["new_nodes"], 1)
        self.assertEqual(result["selected_candidate"]["validation"]["semantic"], "pending")

    def test_added_node_budget_is_counted_from_patch(self):
        ctx = self.make_context()
        ctx["new_node_budget"] = 0
        result = rank_expansions(ctx)
        self.assertIsNone(result["selected_candidate"])
        self.assertEqual(result["rejected"][0]["reason"], "budget_exceeded")

    def test_stale_version_is_not_ranked(self):
        ctx = self.make_context()
        ctx["candidates"][0]["patch"]["base_graph_version"] = 100
        result = rank_expansions(ctx)
        self.assertIsNone(result["selected_candidate"])
        self.assertEqual(result["rejected"][0]["reason"], "hard_validation_failed")


class WikiPolicyTests(unittest.TestCase):
    def test_improvement_is_a_review_proposal(self):
        result = compare_wiki_policies(wiki_context())
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(result["proposed_policy"]["policy_id"], "new")
        self.assertEqual(result["rollback_policy_id"], "old")
        self.assertFalse(result["write_performed"])

    def test_tie_retains_existing(self):
        ctx = wiki_context()
        ctx["current_policy"]["routes"]["issue"]["action_id"] = "check"
        self.assertEqual(compare_wiki_policies(ctx)["status"], "retain_current")

    def test_unknown_or_revoked_wiki_ref_rejected(self):
        ctx = wiki_context()
        ctx["authorized_wiki_item_ids"] = []
        with self.assertRaises(ResearchInputError):
            compare_wiki_policies(ctx)

    def test_test_split_cannot_select_policy(self):
        ctx = wiki_context()
        ctx["validation_cases"][0]["split"] = "test"
        with self.assertRaises(ResearchInputError):
            compare_wiki_policies(ctx)

    def test_more_burden_blocks_promotion(self):
        ctx = wiki_context()
        ctx["validation_cases"][0]["minute_budget"] = 3
        ctx["candidate_policies"][0]["routes"]["issue"]["minutes"] = 2
        self.assertEqual(compare_wiki_policies(ctx)["status"], "retain_current")

    def test_fingerprint_changes_with_expected_labels(self):
        ctx = wiki_context()
        first = compare_wiki_policies(ctx)
        ctx["validation_cases"][0]["acceptable_action_ids"] = ["wrong"]
        second = compare_wiki_policies(ctx)
        self.assertNotEqual(first["validation_fingerprint"], second["validation_fingerprint"])


if __name__ == "__main__":
    unittest.main()
