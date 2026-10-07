import copy
import io
import json
import unittest

from packages.contracts.api.validation import validate
from skillsmap_algorithms.graph_generation.api import (
    BASELINE_CONFIG,
    CandidateUnavailable,
    METHOD_VERSION,
    generate_candidate,
)
from skillsmap_algorithms.graph_generation.provider import (
    ModelProviderConfig,
    OpenAICompatibleJSONProvider,
)


def goal_spec():
    return {
        "title": "做一个社团报名网页",
        "domain": "网页应用",
        "purpose": "让成员提交报名信息",
        "current_level": "会使用基础 HTML",
        "boundary": {
            "included_topics": ["成员信息", "提交校验"],
            "excluded_topics": [],
            "target_depth": "application",
            "notes": "验收条件：测试报名可成功提交；无排除项。",
        },
        "explanation_preference": "分步示例",
    }


def materials():
    source = {
        "source_id": "fixture-source",
        "url": "https://example.test/registration-guide",
        "title": "固定测试资料",
        "verification_status": "unverified",
        "checked_at": None,
    }
    return [{"source_ref": source, "text": "测试夹具：只用于离线结构回放，不支持任何真实关系。"}]


def request():
    return {
        "contract_version": "0.1.0",
        "request_id": "request-1",
        "task": "generate",
        "goal": {
            "goal_id": "goal-1",
            "goal_version": 1,
            "spec": goal_spec(),
            "status": "draft",
            "confirmed_at": None,
            "graph_version": 0,
        },
        "graph": None,
        "learner_events": [],
        "focus_node_id": None,
        "instruction": "生成可复核的候选图",
        "check": None,
        "answer": None,
    }


class FixtureProvider:
    method_version = "offline-fixture-v1"
    is_test_fixture = True

    def generate(self, request):
        source = {
            "source_id": "fixture-source",
            "url": "https://example.test/registration-guide",
            "title": "固定测试资料",
            "verification_status": "unverified",
            "checked_at": None,
        }
        nodes = [
            node("n-foundation", "成员信息", "foundation", ["成员信息"]),
            node("n-goal", request["goal"]["spec"]["title"], "goal", ["做一个社团报名网页"]),
            node("n-check", "提交校验", "detail", ["提交校验"]),
            node("n-app", "上线试运行", "application", ["上线试运行"]),
        ]
        edges = [
            edge("e-prereq", "n-foundation", "n-goal", "prerequisite", "required"),
            edge("e-composition", "n-goal", "n-check", "composition", "required"),
            edge("e-application", "n-goal", "n-app", "application", "optional"),
        ]
        checks = [
            {"claim_id": "node:" + item["node_id"], "status": "supported", "source_ids": ["fixture-source"], "basis": "测试夹具专用，不作为真实证据"}
            for item in nodes
        ] + [
            {"claim_id": "edge:" + item["edge_id"], "status": "supported", "source_ids": ["fixture-source"], "basis": "测试夹具专用，不作为真实证据"}
            for item in edges
        ]
        return {
            "nodes": nodes,
            "edges": edges,
            "sources": [source],
            "claim_checks": checks,
            "is_test_fixture": True,
            "reason": "固定离线夹具，仅检查 schema 和校验路径。",
        }


def node(node_id, title, kind, coverage):
    return {
        "node_id": node_id,
        "title": title,
        "description": "离线测试夹具节点",
        "kind": kind,
        "scope": {"capability_id": None, "coverage": coverage, "depth": "application", "context": "仅供测试"},
        "evidence_refs": ["fixture-source"],
    }


def edge(edge_id, source_id, target_id, relation, requirement):
    return {
        "edge_id": edge_id,
        "source_id": source_id,
        "target_id": target_id,
        "relation": relation,
        "requirement": requirement,
        "prerequisite_group": None,
        "evidence_refs": ["fixture-source"],
    }


class GraphGenerationTests(unittest.TestCase):
    def test_normal_fixture_builds_all_three_relations_and_stays_mock(self):
        candidate = generate_candidate(request(), provider=FixtureProvider(), materials=materials())
        validate(candidate, "PatchCandidate")
        self.assertEqual(candidate["content_status"], "mock")
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        edges = [op["value"] for op in candidate["operations"] if op["op"] == "add_edge"]
        self.assertEqual({edge["relation"] for edge in edges}, {"prerequisite", "composition", "application"})
        self.assertTrue(all(edge["requirement"] == "optional" for edge in edges if edge["relation"] == "application"))

    def test_no_provider_returns_deterministic_target_only_degradation(self):
        original = request()
        before = copy.deepcopy(original)
        first = generate_candidate(original)
        second = generate_candidate(original)
        validate(first, "PatchCandidate")
        self.assertEqual(first, second)
        self.assertEqual(original, before)
        self.assertEqual(first["content_status"], "source_missing")
        self.assertEqual(first["validation"]["semantic"], "pending")
        self.assertEqual([op["op"] for op in first["operations"]], ["add_node"])
        self.assertTrue(first["method_version"].startswith(METHOD_VERSION + "+"))

    def test_invalid_request_is_rejected_instead_of_inventing_goal(self):
        with self.assertRaises(CandidateUnavailable):
            generate_candidate({"task": "generate", "goal": {"goal_id": "goal-1"}})

    def test_existing_graph_cannot_be_overwritten_by_initial_generation(self):
        value = request()
        value["graph"] = {"nodes": [{"node_id": "already-there"}]}
        with self.assertRaises(CandidateUnavailable):
            generate_candidate(value)

    def test_reachable_test_source_does_not_promote_fixture_to_sourced(self):
        candidate = generate_candidate(request(), provider=FixtureProvider(), materials=materials())
        self.assertEqual(candidate["sources"][0]["verification_status"], "unverified")
        self.assertEqual(candidate["content_status"], "mock")
        self.assertNotEqual(candidate["validation"]["semantic"], "passed")

    def test_provider_self_asserted_support_does_not_verify_claim(self):
        provider = FixtureProvider()
        candidate = generate_candidate(request(), provider=provider, materials=materials())
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "mock")

    def test_separate_review_does_not_promote_a_mock_fixture(self):
        provider = FixtureProvider()
        req = request()
        raw = provider.generate({"goal": req["goal"]})
        reviewed = [
            {"claim_id": f"node:{item['node_id']}", "status": "supported", "source_ids": ["fixture-source"],
             "basis": "人工复核了明确给出的材料", "reviewed_by": "reviewer-1"}
            for item in raw["nodes"]
        ] + [
            {"claim_id": f"edge:{item['edge_id']}", "status": "supported", "source_ids": ["fixture-source"],
             "basis": "人工复核了明确给出的材料", "reviewed_by": "reviewer-1"}
            for item in raw["edges"]
        ]

        candidate = generate_candidate(req, provider=provider, materials=materials(), reviewed_claims=reviewed)
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "mock")

    def test_review_marked_simulated_cannot_promote_a_non_mock_candidate(self):
        class LiveLikeProvider(FixtureProvider):
            is_test_fixture = False

            def generate(self, request):
                result = super().generate(request)
                result["is_test_fixture"] = False
                return result

        raw = LiveLikeProvider().generate({"goal": request()["goal"]})
        reviewed = [
            {
                "claim_id": "node:" + item["node_id"], "status": "supported",
                "source_ids": ["fixture-source"], "basis": "synthetic review only",
                "reviewed_by": "test-reviewer", "review_kind": "simulated",
            }
            for item in raw["nodes"]
        ] + [
            {
                "claim_id": "edge:" + item["edge_id"], "status": "supported",
                "source_ids": ["fixture-source"], "basis": "synthetic review only",
                "reviewed_by": "test-reviewer", "review_kind": "simulated",
            }
            for item in raw["edges"]
        ]
        candidate = generate_candidate(
            request(), provider=LiveLikeProvider(), materials=materials(),
            reviewed_claims=reviewed,
        )
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertTrue(any("生成后调用 review_candidate" in issue for issue in candidate["validation"]["issues"]))

    def test_nonempty_reviewed_by_is_not_independent_proof_before_candidate_exists(self):
        class LiveLikeProvider(FixtureProvider):
            is_test_fixture = False

            def generate(self, value):
                raw = super().generate(value)
                raw["is_test_fixture"] = False
                return raw

        raw = LiveLikeProvider().generate({"goal": request()["goal"]})
        reviewed = [
            {"claim_id": "node:" + item["node_id"], "status": "supported",
             "source_ids": ["fixture-source"], "basis": "text only", "reviewed_by": "some-name"}
            for item in raw["nodes"]
        ] + [
            {"claim_id": "edge:" + item["edge_id"], "status": "supported",
             "source_ids": ["fixture-source"], "basis": "text only", "reviewed_by": "some-name"}
            for item in raw["edges"]
        ]
        candidate = generate_candidate(
            request(), provider=LiveLikeProvider(), materials=materials(), reviewed_claims=reviewed,
        )
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertTrue(any("未绑定实际候选" in issue for issue in candidate["validation"]["issues"]))

    def test_provider_sees_explicit_goal_boundary_graph_and_materials_only(self):
        class CapturingProvider(FixtureProvider):
            def generate(self, value):
                self.seen = value
                return super().generate(value)

        provider = CapturingProvider()
        generate_candidate(request(), provider=provider, materials=materials())
        self.assertIn("goal", provider.seen)
        self.assertIn("boundary", provider.seen)
        self.assertIn("current_graph", provider.seen)
        self.assertIn("materials", provider.seen)
        self.assertNotIn("learner_events", provider.seen)

    def test_provider_cannot_invent_a_source_ref(self):
        class InventedSourceProvider(FixtureProvider):
            def generate(self, value):
                result = super().generate(value)
                result["sources"][0]["source_id"] = "not-provided-by-caller"
                return result

        with self.assertRaises(CandidateUnavailable):
            generate_candidate(request(), provider=InventedSourceProvider(), materials=materials())

    def test_real_provider_protocol_candidate_is_validated_and_remains_pending(self):
        source = materials()[0]["source_ref"]
        raw = {
            "nodes": [
                node("n-goal-real", request()["goal"]["spec"]["title"], "goal", ["报名网页"]),
                node("n-form-real", "成员信息与提交校验", "topic", ["成员信息", "提交校验"]),
            ],
            "edges": [
                edge("e-goal-form-real", "n-goal-real", "n-form-real", "composition", "required")
            ],
            "sources": [source],
            "claim_checks": [{
                "claim_id": "edge:e-goal-form-real",
                "status": "supported",
                "source_ids": [source["source_id"]],
                "basis": "模型自评不得视为独立复核",
            }],
            "reason": "使用调用方提供的资料提出组成关系。",
            "warnings": [],
        }

        class Response(io.BytesIO):
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                self.close()

        envelope = json.dumps({
            "choices": [{"message": {"content": json.dumps(raw, ensure_ascii=False)}}]
        }).encode("utf-8")
        provider = OpenAICompatibleJSONProvider(
            ModelProviderConfig(
                endpoint="https://model.example/v1/chat/completions",
                model="test-model",
                api_key="test-only-secret",
                max_retries=0,
                call_budget=1,
            ),
            opener=lambda *_args, **_kwargs: Response(envelope),
        )
        candidate = generate_candidate(request(), provider=provider, materials=materials())
        validate(candidate, "PatchCandidate")
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertEqual(provider.calls_used, 1)

    def test_provider_unknown_fields_unknown_references_and_empty_result_are_rejected(self):
        class UnknownNodeField(FixtureProvider):
            def generate(self, value):
                raw = super().generate(value)
                raw["nodes"][0]["confidence"] = 0.99
                return raw

        class UnknownEvidenceRef(FixtureProvider):
            def generate(self, value):
                raw = super().generate(value)
                raw["edges"][0]["evidence_refs"] = ["not-provided"]
                raw["sources"] = []
                return raw

        class EmptyProvider:
            method_version = "empty-provider-v1"
            def generate(self, _value):
                return {"nodes": [], "edges": [], "sources": []}

        for provider in (UnknownNodeField(), EmptyProvider()):
            with self.subTest(provider=type(provider).__name__):
                with self.assertRaises(CandidateUnavailable):
                    generate_candidate(request(), provider=provider, materials=materials())

        failed = generate_candidate(
            request(), provider=UnknownEvidenceRef(), materials=materials()
        )
        self.assertEqual(failed["validation"]["structural"], "failed")

    def test_private_materials_never_cross_provider_boundary(self):
        with self.assertRaises(CandidateUnavailable):
            generate_candidate(
                request(),
                provider=FixtureProvider(),
                materials=[{
                    "source_ref": {
                        **materials()[0]["source_ref"],
                        "source_kind": "private_wiki",
                    },
                    "text": "private user wiki",
                }],
            )

    def test_invalid_model_json_is_rejected_and_transport_timeout_degrades_safely(self):
        class Response(io.BytesIO):
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                self.close()

        malformed = Response(json.dumps({
            "choices": [{"message": {"content": "{bad json"}}]
        }).encode("utf-8"))
        invalid_provider = OpenAICompatibleJSONProvider(
            ModelProviderConfig(
                endpoint="https://model.example/v1/chat/completions",
                model="test-model",
                api_key="test-only-secret",
                max_retries=0,
                call_budget=1,
            ),
            opener=lambda *_args, **_kwargs: malformed,
        )
        with self.assertRaises(CandidateUnavailable):
            generate_candidate(request(), provider=invalid_provider, materials=materials())

        timeout_provider = OpenAICompatibleJSONProvider(
            ModelProviderConfig(
                endpoint="https://model.example/v1/chat/completions",
                model="test-model",
                api_key="test-only-secret",
                max_retries=0,
                call_budget=1,
            ),
            opener=lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError()),
        )
        fallback = generate_candidate(request(), provider=timeout_provider, materials=materials())
        self.assertEqual(fallback["content_status"], "source_missing")
        self.assertEqual(fallback["validation"]["semantic"], "pending")
        self.assertEqual([item["op"] for item in fallback["operations"]], ["add_node"])


if __name__ == "__main__":
    unittest.main()
