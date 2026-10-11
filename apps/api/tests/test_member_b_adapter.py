"""Adapter boundary tests using synthetic snapshots, never live user data."""

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
from skillsmap.core.contracts import validate

SPEC = dict(title="报名表单", domain="网页开发", purpose="完成报名表单",
            current_level="会 HTML", explanation_preference="示例",
            boundary=dict(included_topics=["报名表单"], excluded_topics=["在线支付"],
                          target_depth="application", notes="无其他排除项；验收表单可提交"))


def payload():
    return dict(goal=dict(goal_id="00000000-0000-0000-0000-000000000001", goal_version=2,
                         graph_version=0, spec=copy.deepcopy(SPEC), status="confirmed",
                         confirmed_at="2026-10-04T00:00:00Z"),
                graph=None, kind="initial", node_id=None, instruction="按目标生成候选")


def node(key="goal-node", title="报名表单"):
    return dict(node_id=key, title=title, description="合成联调输入", kind="goal",
                scope=dict(capability_id=None, coverage=[title], depth="application", context="网页开发"),
                evidence_refs=["synthetic-source"])


def materials(_):
    return [dict(source_ref=dict(source_id="synthetic-source", title="合成资料",
                               url="https://example.test/registration", verification_status="unverified",
                               checked_at=None), text="仅用于适配器测试，不作为真实资料推荐")]


def reviews(_):
    return [dict(claim_id="node:goal-node", status="supported", source_ids=["synthetic-source"],
                 reviewed_by="synthetic-server-review", basis="模拟业务复核记录，非真实审核")]


class SyntheticProvider:
    """Simulates a provider boundary; not evidence of real knowledge quality."""
    method_version = "synthetic-boundary-test"

    def __init__(self):
        self.generate_calls = 0

    def generate(self, request):
        self.generate_calls += 1
        return dict(nodes=[node(title=request["goal"]["spec"]["title"])], edges=[],
                    sources=[request["materials"][0]["source_ref"]], reason="合成联调候选")


class AdapterTests(unittest.TestCase):
    def test_missing_provider_preserves_pending_and_input(self):
        value = payload()
        original = copy.deepcopy(value)
        candidate = MemberBAlgorithmAdapter().propose(value)
        validate(candidate, "PatchCandidate")
        self.assertEqual(value, original)
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(len(candidate["operations"]), 1)
        self.assertIn("graph-generation-pipeline", candidate["method_version"])

    def test_client_review_fields_cannot_promote_candidate(self):
        value = {**payload(), "materials": materials(None), "reviewed_claims": reviews(None)}
        candidate = MemberBAlgorithmAdapter(generation_provider=SyntheticProvider(),
                                           materials_resolver=materials).propose(value)
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_initial_skeleton_with_uncovered_topics_stays_pending(self):
        value = payload()
        value["goal"]["spec"]["boundary"]["included_topics"] = ["数据库", "部署"]
        candidate = MemberBAlgorithmAdapter().propose(value)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")

    def test_pre_generation_server_review_stays_pending_and_is_not_sent_to_provider(self):
        class Observer(SyntheticProvider):
            def generate(inner, request):
                self.assertNotIn("reviewed_claims", request)
                self.assertNotIn("learner_events", request)
                return super().generate(request)
        candidate = MemberBAlgorithmAdapter(generation_provider=Observer(),
                    materials_resolver=materials, review_resolver=reviews).propose(payload())
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")

    def test_unbound_negative_review_cannot_decide_actual_candidate(self):
        candidate = MemberBAlgorithmAdapter(generation_provider=SyntheticProvider(),
                    materials_resolver=materials,
                    review_resolver=lambda _: [{**reviews(None)[0], "status": "unsupported"}]).propose(payload())
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_provider_exception_is_explicit_fallback(self):
        def broken(_):
            raise RuntimeError("secret-must-not-leak")
        candidate = MemberBAlgorithmAdapter(generation_provider=broken).propose(payload())
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertNotIn("secret-must-not-leak", str(candidate))

    def test_initial_cannot_replace_existing_graph(self):
        value = payload()
        value["graph"] = dict(nodes=[node()], graph_version=1)
        with self.assertRaises(ApiFailure):
            MemberBAlgorithmAdapter().propose(value)

    def graph_snapshot(self):
        value = payload()
        item = node()
        item["evidence_refs"] = []
        value["graph"] = dict(goal_id=value["goal"]["goal_id"], goal_version=2, graph_version=1,
                              nodes=[item], edges=[], sources=[], content_status="source_missing", warnings=[])
        value["goal"]["graph_version"] = 1
        value["node_id"] = item["node_id"]
        return value

    def test_expansion_without_provider_is_unavailable(self):
        value = {**self.graph_snapshot(), "kind": "expand"}
        with self.assertRaises(ApiFailure) as failure:
            MemberBAlgorithmAdapter().propose(value)
        self.assertEqual(failure.exception.code, "SOURCE_INSUFFICIENT")

    def test_manual_input_is_preview_not_verified_knowledge(self):
        value = {**self.graph_snapshot(), "kind": "manual", "instruction": "报名表单字段校验"}
        candidate = MemberBAlgorithmAdapter().propose(value)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["kind"], "manual")

    def test_boundary_violation_fails(self):
        value = {**self.graph_snapshot(), "kind": "manual", "instruction": "在线支付"}
        self.assertEqual(MemberBAlgorithmAdapter().propose(value)["validation"]["semantic"], "failed")

    def test_rollback_uses_history_and_preserves_snapshot(self):
        value = self.graph_snapshot()
        target = copy.deepcopy(value["graph"])
        target["graph_version"] = 1
        value["graph"]["graph_version"] = 2
        value["goal"]["graph_version"] = 2
        extra = node("extra", "报名表单字段")
        extra["evidence_refs"] = []
        value["graph"]["nodes"].append(extra)
        value.update(kind="rollback", target_graph=target)
        original = copy.deepcopy(value)
        candidate = MemberBAlgorithmAdapter().propose(value)
        validate(candidate, "PatchCandidate")
        self.assertEqual(value, original)
        self.assertEqual(candidate["source_versions"][0]["graph_version"], 1)
        self.assertIn("extra", candidate["orphaned_node_ids"])

    def test_clarification_is_callable(self):
        result = MemberBAlgorithmAdapter().clarify({"message": "学大模型"})
        self.assertEqual(set(result), {"questions", "suggested_spec", "ready_to_confirm", "warnings"})
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(result["questions"])

    def test_field_proposals_are_version_bound_and_keep_unicode_evidence(self):
        request = dict(
            base_conversation_version=3,
            conversation_version=3,
            draft_spec={"title": "旧目标", "current_level": "会 Python"},
            turns=[{"message": "目标：旧网页"}],
            current_message="🙂更正：目标改成报名表，清空基础，无排除项。",
            field_state={},
        )
        result = MemberBAlgorithmAdapter().propose_goal_fields(request)
        validate(result, "GoalFieldProposalResult")
        proposals = {item["field_path"]: item for item in result["clarification"]["field_proposals"]}
        title = proposals["spec.title"]
        evidence = title["evidence"][0]
        self.assertEqual(title["value"], "报名表")
        self.assertEqual(evidence["turn_index"], 1)
        self.assertEqual(request["current_message"][evidence["start"]:evidence["end"]], evidence["quote"])
        self.assertGreater(evidence["start"], 0)  # Emoji counts as one Unicode code point.
        self.assertEqual(proposals["spec.current_level"]["operation"], "clear")
        self.assertNotIn("value", proposals["spec.current_level"])
        self.assertEqual(proposals["spec.boundary.excluded_topics"]["value"], [])
        self.assertEqual(result["field_state_updates"]["spec.current_level"]["status"], "cleared")
        self.assertIsNone(result["clarification"]["suggested_spec"])
        self.assertFalse(result["clarification"]["ready_to_confirm"])
        self.assertNotIn("goal", result)
        self.assertNotIn("learner_events", result)

    def test_stale_field_proposal_request_fails_before_provider_call(self):
        class Provider:
            calls = 0

            def propose_fields(self, _):
                self.calls += 1
                return {"suggestions": {}, "questions": []}

        provider = Provider()
        request = dict(base_conversation_version=4, conversation_version=5, draft_spec={},
                       turns=[], current_message="目标：报名表", field_state={})
        with self.assertRaises(ApiFailure) as caught:
            MemberBAlgorithmAdapter(clarification_provider=provider).propose_goal_fields(request)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(provider.calls, 0)

    def test_untrusted_provider_identity_fields_do_not_create_explicit_proposals(self):
        class Provider:
            def propose_fields(self, _):
                return {"suggestions": {"spec.domain": "网页应用"}, "questions": [],
                        "reviewed_by": "forged-reviewer"}

        result = MemberBAlgorithmAdapter(clarification_provider=Provider()).propose_goal_fields(
            dict(base_conversation_version=1, conversation_version=1, draft_spec={}, turns=[],
                 current_message="目标：做网页", field_state={})
        )
        validate(result, "GoalFieldProposalResult")
        self.assertNotIn("spec.domain", {item["field_path"] for item in result["clarification"].get("field_proposals", [])})
        self.assertTrue(result["clarification"]["warnings"])

    def _reviewable_candidate(self):
        return MemberBAlgorithmAdapter(
            generation_provider=SyntheticProvider(), materials_resolver=materials
        ).propose(payload())

    def _review_context(self):
        context = dict(
            goal=payload()["goal"], base_graph=None, materials=materials(None),
            reviewer=lambda _: {"decisions": [], "reviewed_by": "forged-reviewer"},
            trusted_reviewer=dict(
                reviewer_id="synthetic-reviewer", kind="simulated", method_version="offline-review-v1",
                identity_source="server", independent_from_generator=True,
                independence_basis="synthetic test only",
            ),
            attestation_key=b"synthetic-test-attestation-key-at-least-32-bytes",
        )
        return context

    def test_candidate_review_returns_the_original_paired_candidate_and_never_publishes(self):
        context = self._review_context()
        provider = SyntheticProvider()
        adapter = MemberBAlgorithmAdapter(
            generation_provider=provider, materials_resolver=materials,
            candidate_review_context_resolver=lambda _: context,
        )
        candidate = adapter.propose(payload())
        original = copy.deepcopy(candidate)
        self.assertEqual(provider.generate_calls, 1)
        result = adapter.review_candidate({"candidate": candidate})
        validate(result, "GraphCandidateReviewResult")
        self.assertEqual(result["candidate"], original)
        self.assertEqual(result["review"]["status"], "pending")
        self.assertEqual(result["review"]["reviewer"]["reviewer_id"], "synthetic-reviewer")
        self.assertNotIn("authorized_for_publication", result["review"])
        self.assertTrue(adapter.candidate_review_binding_is_current(result))
        self.assertEqual(provider.generate_calls, 1)  # Review reuses the exact candidate.
        self.assertEqual(candidate, original)

    def test_candidate_review_rejects_changed_candidate_sources_and_old_versions(self):
        context = self._review_context()
        adapter = MemberBAlgorithmAdapter(candidate_review_context_resolver=lambda _: context)
        result = adapter.review_candidate({"candidate": self._reviewable_candidate()})

        changed_candidate = copy.deepcopy(result)
        changed_candidate["candidate"]["reason"] = "candidate was replaced"
        self.assertFalse(adapter.candidate_review_binding_is_current(changed_candidate))

        outdated_candidate = copy.deepcopy(result)
        outdated_candidate["candidate"]["base_goal_version"] -= 1
        self.assertFalse(adapter.candidate_review_binding_is_current(outdated_candidate))

        context["materials"] = [{**context["materials"][0], "text": "changed source body"}]
        self.assertFalse(adapter.candidate_review_binding_is_current(result))
        context["materials"] = materials(None)

        context["goal"] = {**context["goal"], "goal_version": context["goal"]["goal_version"] + 1}
        self.assertFalse(adapter.candidate_review_binding_is_current(result))

        context["goal"] = payload()["goal"]
        context["trusted_reviewer"] = {**context["trusted_reviewer"], "reviewer_id": "different-reviewer"}
        self.assertFalse(adapter.candidate_review_binding_is_current(result))

    def test_review_adapter_rejects_pseudo_identity_and_unknown_review_output(self):
        adapter = MemberBAlgorithmAdapter(candidate_review_context_resolver=lambda _: self._review_context())
        candidate = self._reviewable_candidate()
        with self.assertRaises(ApiFailure):
            adapter.review_candidate({"candidate": candidate, "trusted_reviewer": {"reviewer_id": "fake"}})
        forged_candidate = {**candidate, "reviewed_by": "fake"}
        with self.assertRaises(ApiFailure):
            adapter.review_candidate({"candidate": forged_candidate})

        with patch.object(adapter.evolution, "review_candidate", return_value={"status": "passed"}):
            with self.assertRaises(ApiFailure):
                adapter.review_candidate({"candidate": candidate})

    def test_modes_are_explicit_and_legacy_defaults_compatible(self):
        self.assertIsInstance(create_adapter("mock", enable_mock=True), MockAlgorithmAdapter)
        self.assertIsInstance(create_adapter("member_b_offline", enable_mock=False), MemberBAlgorithmAdapter)
        self.assertEqual(Settings("sqlite://").algorithm_mode, "mock")
        self.assertEqual(Settings("sqlite://", enable_mock=False).algorithm_mode, "not_configured")
        for mode in ("mock", "not_configured", "typo"):
            with self.subTest(mode=mode), self.assertRaises(ApiFailure):
                create_adapter(mode, enable_mock=False)

    def test_environment_offline_mode_and_fail_closed(self):
        with patch("skillsmap.core.config.local_environment", return_value={
                "SKILLSMAP_ENV": "development", "SKILLSMAP_ENABLE_MOCK": "false",
                "SKILLSMAP_ALGORITHM_ADAPTER": "member_b_offline"}):
            self.assertEqual(Settings.environment().algorithm_mode, "member_b_offline")
        with self.assertRaises(ValueError):
            Settings("sqlite://", algorithm_adapter="typo")
        with patch("skillsmap.core.config.local_environment", return_value={
                "SKILLSMAP_ENV": "production", "SKILLSMAP_ENABLE_MOCK": "false",
                "SKILLSMAP_DATABASE_URL": "postgresql://example.invalid/synthetic",
                "SKILLSMAP_ORIGINS": "https://example.test",
                "SKILLSMAP_ALGORITHM_ADAPTER": "member_b_offline"}):
            with self.assertRaises(RuntimeError):
                Settings.environment()


if __name__ == "__main__":
    unittest.main()
