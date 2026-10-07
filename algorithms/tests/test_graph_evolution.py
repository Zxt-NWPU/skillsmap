import copy
import io
import json
import unittest

from packages.contracts.api.validation import validate
from skillsmap_algorithms.graph_evolution.api import (
    CandidateUnavailable,
    analyze_revision,
    classify_identity,
    propose_revision,
    propose_revision_with_report,
    validate_revision,
)
from skillsmap_algorithms.graph_generation.provider import (
    ModelProviderConfig,
    OpenAICompatibleJSONProvider,
)


def goal_spec():
    return {
        "title": "做一个社团报名网页",
        "domain": "网页应用",
        "purpose": "收集社团报名信息",
        "current_level": "会基础 HTML",
        "boundary": {
            "included_topics": ["报名表单"],
            "excluded_topics": ["在线支付"],
            "target_depth": "application",
            "notes": "验收条件：测试报名可以提交并看到确认页。",
        },
        "explanation_preference": "步骤加示例",
    }


def node(node_id, title, kind="topic", coverage=None, depth="basic", context="社团报名网页"):
    return {
        "node_id": node_id,
        "title": title,
        "description": "用于离线校验的合成节点",
        "kind": kind,
        "scope": {
            "capability_id": None,
            "coverage": coverage or [title],
            "depth": depth,
            "context": context,
        },
        "evidence_refs": [],
    }


def edge(edge_id, source_id, target_id, relation="composition", requirement="required", group=None, evidence_refs=None):
    return {
        "edge_id": edge_id,
        "source_id": source_id,
        "target_id": target_id,
        "relation": relation,
        "requirement": requirement,
        "prerequisite_group": group,
        "evidence_refs": evidence_refs or [],
    }


def graph(extra_nodes=None, extra_edges=None):
    nodes = [
        node("n-goal", "做一个社团报名网页", "goal", ["做一个社团报名网页"], "application"),
        node("n-form", "报名表单", "topic", ["报名表单", "字段校验"], "basic", "网页表单"),
        node("n-detail", "表单字段", "detail", ["报名表单字段"], "basic", "网页表单"),
    ]
    nodes.extend(extra_nodes or [])
    edges = [edge("e-goal-form", "n-goal", "n-form")]
    edges.extend(extra_edges or [])
    return {
        "goal_id": "goal-1",
        "goal_version": 1,
        "graph_version": 1,
        "nodes": nodes,
        "edges": edges,
        "sources": [],
        "content_status": "mock",
        "warnings": ["合成测试图"],
    }


def context(base=None):
    return {
        "goal": {
            "goal_id": "goal-1",
            "goal_version": 1,
            "spec": goal_spec(),
            "status": "draft",
            "confirmed_at": None,
            "graph_version": (base or {}).get("graph_version", 0),
        },
        "graph": base,
        "kind": "expand",
        "node_id": "n-form",
        "instruction": "细分报名表单中的字段校验",
        "learner_events": [
            {"event_id": "event-study-1", "node_id": "n-form", "kind": "self_report"}
        ],
    }


class FixtureRevisionProvider:
    method_version = "offline-revision-fixture-v1"
    is_test_fixture = True

    def __init__(self, operations=None, **kwargs):
        self.operations = [
            {"op": "add_node", "value": node("n-validation", "字段校验", "detail", ["字段校验"], "basic", "网页表单")},
            {"op": "add_edge", "value": edge("e-form-validation", "n-form", "n-validation")},
        ] if operations is None else operations
        self.kwargs = kwargs

    def propose(self, context):
        return {"operations": copy.deepcopy(self.operations), "is_test_fixture": True, **copy.deepcopy(self.kwargs)}


def candidate_shell(base, operations, *, mappings=None, orphaned=None, kind="expand", sources=None, content_status="mock", validation_semantic="pending"):
    return {
        "goal_id": "goal-1",
        "base_goal_version": 1,
        "base_graph_version": (base or {}).get("graph_version", 0),
        "kind": kind,
        "operations": copy.deepcopy(operations),
        "sources": copy.deepcopy(sources or []),
        "source_versions": [],
        "node_mappings": copy.deepcopy(mappings or []),
        "reason": "合成测试候选",
        "validation": {"structural": "pending", "semantic": validation_semantic, "issues": []},
        "content_status": content_status,
        "warnings": ["仅用于离线测试"],
        "orphaned_node_ids": copy.deepcopy(orphaned or []),
        "method_version": "test-fixture-v1",
    }


class GraphEvolutionTests(unittest.TestCase):
    @staticmethod
    def rollback_context(source_versions=None, *, include_versions=True):
        base = graph(
            extra_nodes=[node("n-later", "后续细分", "detail", ["后续细分"], context="网页表单")],
            extra_edges=[edge("e-later", "n-form", "n-later")],
        )
        base["graph_version"] = 2
        ctx = context(base)
        ctx["kind"] = "rollback"
        proposal = {
            "operations": [
                {"op": "remove_edge", "edge_id": "e-later"},
                {"op": "remove_node", "node_id": "n-later"},
            ],
            "reason": "回退到同目标的合成历史结构",
        }
        if include_versions:
            proposal["source_versions"] = copy.deepcopy(
                source_versions if source_versions is not None else [
                    {"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}
                ]
            )
        ctx["proposal"] = proposal
        return ctx

    def test_alias_equivalent_requires_matching_scope(self):
        old = node("old", "JS", coverage=["JavaScript syntax"], context="browser scripting")
        new = node("new", "JavaScript", coverage=["JavaScript syntax"], context="browser scripting")
        self.assertEqual(classify_identity(old, new), "equivalent")

    def test_same_name_different_meaning_is_not_equivalent(self):
        old = node("old", "Go", coverage=["Go programming language"], context="software programming")
        new = node("new", "Go", coverage=["Go board strategy"], context="board game")
        self.assertEqual(classify_identity(old, new), "different")

    def test_parent_and_child_are_refinement_not_merge(self):
        old = node("old", "报名表单", coverage=["报名表单字段", "字段校验"], context="web form")
        child = node("new", "字段校验", coverage=["字段校验"], context="web form")
        self.assertEqual(classify_identity(old, child), "refines")

    def test_related_but_distinct_concepts_remain_related(self):
        old = node("old", "报名表单设计", coverage=["input fields", "html forms"], context="web form UX")
        new = node("new", "报名表单校验", coverage=["validation rules", "html forms"], context="web form UX")
        self.assertEqual(classify_identity(old, new), "related")

    def test_scope_depth_and_tool_version_prevent_equivalent_mapping(self):
        old = node("old", "React", coverage=["component state"], depth="basic", context="React 17")
        version = node("new", "React", coverage=["component state"], depth="basic", context="React 18")
        depth = node("other", "React", coverage=["component state"], depth="deep", context="React 17")
        self.assertEqual(classify_identity(old, version), "different")
        self.assertNotEqual(classify_identity(old, depth), "equivalent")

    def test_equivalent_add_keeps_existing_id_instead_of_creating_duplicate(self):
        base = graph()
        old = next(item for item in base["nodes"] if item["node_id"] == "n-form")
        duplicate = copy.deepcopy(old)
        duplicate["node_id"] = "n-form-copy"
        candidate = candidate_shell(base, [{"op": "add_node", "value": duplicate}])
        report = validate_revision(base, candidate, context(base)["goal"])
        self.assertEqual(report["semantic"], "failed")
        self.assertTrue(any("保留既有 ID" in issue for issue in report["issues"]))

    def test_normal_revision_is_non_mutating_and_contract_shaped(self):
        base = graph()
        ctx = context(base)
        before = copy.deepcopy(ctx)
        candidate = propose_revision(ctx, provider=FixtureRevisionProvider())
        validate(candidate, "PatchCandidate")
        self.assertEqual(ctx, before)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "mock")
        self.assertTrue(candidate["operations"])
        self.assertNotIn("learner_events", candidate)
        internal = analyze_revision(base, candidate, ctx["goal"])
        self.assertIn("affected_node_ids", internal["impact"])
        self.assertFalse(internal["evidence"]["learner_events_modified"])

    def test_private_claim_checks_and_ranking_stay_in_internal_report(self):
        base = graph()
        checks = [
            {"claim_id": "node:n-validation", "status": "pending", "source_ids": [], "basis": "测试依据摘要"},
            {"claim_id": "edge:e-form-validation", "status": "pending", "source_ids": [], "basis": "测试关系依据"},
        ]
        provider = FixtureRevisionProvider(claim_checks=checks)
        candidate, report = propose_revision_with_report(context(base), provider=provider)
        validate(candidate, "PatchCandidate")
        self.assertNotIn("provider_claim_checks", candidate)
        self.assertEqual(len(report["evidence"]["provider_claim_checks"]), 2)
        self.assertEqual(report["evidence"]["semantic_status"], "pending")
        self.assertTrue(report["ranking"]["applied"])

    def test_missing_provider_is_explicit_and_empty_patch_is_rejected(self):
        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(graph()))
        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(graph()), provider=FixtureRevisionProvider(operations=[]))

    def test_invalid_reference_and_dangling_edge_fail_structural_validation(self):
        base = graph()
        invalid_ref = candidate_shell(base, [
            {"op": "add_node", "value": {**node("n-new", "字段校验", "detail"), "evidence_refs": ["event-study-1"]}},
        ])
        report = validate_revision(base, invalid_ref, context(base)["goal"])
        self.assertEqual(report["structural"], "failed")

        dangling = candidate_shell(base, [
            {"op": "add_edge", "value": edge("e-dangling", "n-form", "missing-node")},
        ])
        report = validate_revision(base, dangling, context(base)["goal"])
        self.assertEqual(report["structural"], "failed")

    def test_self_edge_and_duplicate_id_fail_structural_validation(self):
        base = graph()
        self_edge = candidate_shell(base, [
            {"op": "add_edge", "value": edge("e-self", "n-form", "n-form")},
        ])
        self.assertEqual(validate_revision(base, self_edge, context(base)["goal"])["structural"], "failed")
        duplicate = candidate_shell(base, [
            {"op": "add_node", "value": node("n-form", "替代报名表单")},
        ])
        self.assertEqual(validate_revision(base, duplicate, context(base)["goal"])["structural"], "failed")

    def test_mock_provider_claims_never_promote_source_status(self):
        base = graph()
        source = {
            "source_id": "source-1",
            "url": "https://example.test/source",
            "title": "测试资料",
            "verification_status": "reachable",
            "checked_at": "2026-10-04T00:00:00Z",
        }
        unsupported_op = {"op": "add_edge", "value": edge("e-supported", "n-form", "n-detail", evidence_refs=["source-1"])}
        provider = FixtureRevisionProvider([unsupported_op], claim_checks=[
            {"claim_id": "edge:e-supported", "status": "unsupported", "source_ids": ["source-1"], "basis": "页面没有说明先后关系"}
        ])
        ctx = context(base)
        ctx["materials"] = [{"source_ref": source, "text": "合成材料，仅测试 provider 输入与证据状态。"}]
        candidate = propose_revision(ctx, provider=provider)
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "mock")

        pending = candidate_shell(base, [unsupported_op], sources=[source], content_status="sourced")
        report = validate_revision(base, pending, context(base)["goal"])
        self.assertEqual(report["structural"], "passed")
        self.assertEqual(report["semantic"], "pending")

    def test_required_all_cycle_fails_but_any_alternative_is_not_misread_as_all(self):
        extra_nodes = [node("n-a", "前项 A"), node("n-b", "前项 B")]
        base = graph(extra_nodes=extra_nodes)
        all_group = {"group_id": "g-all", "rule": "all"}
        all_ops = [
            {"op": "add_edge", "value": edge("e-a-goal", "n-a", "n-goal", "prerequisite", group=all_group)},
            {"op": "add_edge", "value": edge("e-b-goal", "n-b", "n-goal", "prerequisite", group=all_group)},
            {"op": "add_edge", "value": edge("e-goal-a", "n-goal", "n-a", "prerequisite")},
        ]
        all_candidate = candidate_shell(base, all_ops)
        self.assertEqual(validate_revision(base, all_candidate, context(base)["goal"])["semantic"], "failed")

        any_group = {"group_id": "g-any", "rule": "any"}
        any_ops = [
            {"op": "add_edge", "value": edge("e-a-goal-any", "n-a", "n-goal", "prerequisite", group=any_group)},
            {"op": "add_edge", "value": edge("e-b-goal-any", "n-b", "n-goal", "prerequisite", group=any_group)},
            {"op": "add_edge", "value": edge("e-goal-a-any", "n-goal", "n-a", "prerequisite")},
        ]
        any_candidate = candidate_shell(base, any_ops)
        report = validate_revision(base, any_candidate, context(base)["goal"])
        self.assertEqual(report["structural"], "passed")
        self.assertEqual(report["semantic"], "pending")
        self.assertTrue(any("any 先修组" in issue for issue in report["issues"]))

    def test_composition_cycle_and_invalid_any_group_fail(self):
        base = graph()
        composition = candidate_shell(base, [
            {"op": "add_edge", "value": edge("e-back", "n-form", "n-goal")},
        ])
        composition_report = validate_revision(base, composition, context(base)["goal"])
        self.assertTrue(composition_report["structural"] == "failed" or composition_report["semantic"] == "failed")

        group = {"group_id": "g-any", "rule": "any"}
        extra = [node("n-a", "前项 A"), node("n-b", "前项 B")]
        base = graph(extra_nodes=extra)
        optional_group = candidate_shell(base, [
            {"op": "add_edge", "value": edge("e-a", "n-a", "n-goal", "prerequisite", "optional", group)},
            {"op": "add_edge", "value": edge("e-b", "n-b", "n-goal", "prerequisite", "required", group)},
        ])
        self.assertEqual(validate_revision(base, optional_group, context(base)["goal"])["semantic"], "failed")

    def test_excluded_topic_and_required_goal_coverage_are_hard_constraints(self):
        base = graph()
        excluded = candidate_shell(base, [
            {"op": "add_node", "value": node("n-payment", "在线支付", "application", ["在线支付"])},
        ])
        report = validate_revision(base, excluded, context(base)["goal"])
        self.assertEqual(report["semantic"], "failed")
        self.assertTrue(any("排除" in issue for issue in report["issues"]))

        missing = candidate_shell(base, [
            {"op": "remove_edge", "edge_id": "e-goal-form"},
            {"op": "remove_node", "node_id": "n-form"},
            {"op": "remove_node", "node_id": "n-detail"},
        ], orphaned=["n-detail", "n-form"])
        changed_goal = copy.deepcopy(context(base)["goal"])
        changed_goal["spec"]["boundary"]["included_topics"] = ["报名表单"]
        report = validate_revision(base, missing, changed_goal)
        self.assertEqual(report["structural"], "passed")
        self.assertTrue(any("目标明确要求" in issue for issue in report["issues"]))

    def test_application_branch_cannot_be_required(self):
        base = graph()
        candidate = candidate_shell(base, [
            {"op": "add_node", "value": node("n-app", "报名扩展实践", "application")},
            {"op": "add_edge", "value": edge("e-app", "n-goal", "n-app", "application", "required")},
        ])
        report = validate_revision(base, candidate, context(base)["goal"])
        self.assertEqual(report["semantic"], "failed")
        self.assertTrue(any("application edge" in issue for issue in report["issues"]))

    def test_node_removal_requires_all_attached_edges_to_be_removed(self):
        base = graph()
        candidate = candidate_shell(base, [
            {"op": "remove_node", "node_id": "n-form"},
        ], orphaned=["n-form"])
        report = validate_revision(base, candidate, context(base)["goal"])
        self.assertEqual(report["structural"], "failed")
        self.assertTrue(any("remove_node must remove attached edges" in issue for issue in report["issues"]))

    def test_split_mapping_never_transfers_parent_learning_state(self):
        base = graph()
        ctx = context(base)
        before = copy.deepcopy(ctx)
        child = node("n-child", "字段校验", "detail", ["字段校验"], "basic", "网页表单")
        provider = FixtureRevisionProvider([
            {"op": "add_node", "value": child},
            {"op": "add_edge", "value": edge("e-child", "n-form", "n-child")},
        ], node_mappings=[{
            "old_goal_id": "goal-1",
            "old_node_id": "n-form",
            "new_node_id": "n-child",
            "relation": "refines",
            "transfer_policy": "no_automatic_transfer",
        }])
        candidate = propose_revision(ctx, provider=provider)
        self.assertEqual(ctx, before)
        self.assertEqual(candidate["node_mappings"][0]["transfer_policy"], "no_automatic_transfer")
        self.assertNotIn("event-study-1", str(candidate["operations"]))
        self.assertTrue(all("event-study-1" not in op.get("value", {}).get("evidence_refs", []) for op in candidate["operations"]))

    def test_rollback_proposal_keeps_learner_events_outside_graph_patch(self):
        base = graph(extra_nodes=[node("n-later", "后续细分", "detail", ["后续细分"], context="网页表单")], extra_edges=[edge("e-later", "n-form", "n-later")])
        ctx = context(base)
        ctx["kind"] = "rollback"
        before = copy.deepcopy(ctx)
        operations = [
            {"op": "remove_edge", "edge_id": "e-later"},
            {"op": "remove_node", "node_id": "n-later"},
        ]
        candidate = propose_revision(ctx, provider=FixtureRevisionProvider(operations))
        self.assertEqual(ctx, before)
        self.assertEqual(candidate["orphaned_node_ids"], ["n-later"])
        self.assertNotIn("learner_events", candidate)
        self.assertEqual(candidate["validation"]["structural"], "passed")

    def test_a_rollback_proposal_source_versions_are_compatible_and_pending(self):
        ctx = self.rollback_context()
        original = copy.deepcopy(ctx)
        candidate = propose_revision(ctx)
        self.assertEqual(ctx, original)
        self.assertEqual(
            candidate["source_versions"],
            [{"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}],
        )
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_rollback_history_versions_must_be_one_strict_older_same_goal_entry(self):
        valid = {"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}
        invalid_versions = {
            "current graph version": [{**valid, "graph_version": 2}],
            "future graph version": [{**valid, "graph_version": 3}],
            "cross goal": [{**valid, "goal_id": "goal-other"}],
            "future goal version": [{**valid, "goal_version": 2}],
            "boolean version": [{**valid, "graph_version": True}],
            "missing field": [{"goal_id": "goal-1", "graph_version": 1}],
            "multiple entries": [valid, {**valid, "graph_version": 2}],
            "duplicate entry": [valid, valid],
        }
        for label, versions in invalid_versions.items():
            with self.subTest(label=label), self.assertRaises(CandidateUnavailable):
                propose_revision(self.rollback_context(versions))

    def test_explicit_context_versions_take_precedence_and_must_match_proposal(self):
        valid = [{"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}]
        ctx = self.rollback_context(valid)
        ctx["source_versions"] = copy.deepcopy(valid)
        self.assertEqual(propose_revision(ctx)["source_versions"], valid)

        empty_precedence = self.rollback_context(valid)
        empty_precedence["source_versions"] = []
        with self.assertRaises(CandidateUnavailable):
            propose_revision(empty_precedence)

        missing_raw_value = self.rollback_context(include_versions=False)
        missing_raw_value["source_versions"] = copy.deepcopy(valid)
        with self.assertRaises(CandidateUnavailable):
            propose_revision(missing_raw_value)

    def test_explicit_empty_and_missing_history_keep_legacy_b_replay_behavior(self):
        for include_versions, versions in ((False, None), (True, [])):
            with self.subTest(include_versions=include_versions, versions=versions):
                ctx = self.rollback_context(versions, include_versions=include_versions)
                candidate = propose_revision(ctx)
                self.assertEqual(candidate["source_versions"], [])
                self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_provider_cannot_self_report_rollback_history_even_in_candidate_envelope(self):
        valid = [{"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}]
        operations = self.rollback_context()["proposal"]["operations"]

        class Provider:
            is_test_fixture = True
            method_version = "offline-test"

            def __init__(self, envelope=False):
                self.envelope = envelope

            def propose(self, _context):
                item = {"operations": copy.deepcopy(operations), "source_versions": valid}
                if self.envelope:
                    return {"candidates": [item], "is_test_fixture": True}
                return {**item, "is_test_fixture": True}

        for envelope in (False, True):
            ctx = self.rollback_context(include_versions=False)
            with self.subTest(envelope=envelope), self.assertRaises(CandidateUnavailable):
                propose_revision(ctx, provider=Provider(envelope=envelope))

    def test_provider_rollback_history_must_match_explicit_context_for_each_candidate(self):
        valid = [{"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}]
        operations = self.rollback_context()["proposal"]["operations"]

        class Provider:
            is_test_fixture = True
            method_version = "offline-test"

            def __init__(self, versions, *, envelope=False):
                self.versions = versions
                self.envelope = envelope

            def propose(self, _context):
                item = {
                    "operations": copy.deepcopy(operations),
                    "source_versions": copy.deepcopy(self.versions),
                }
                if self.envelope:
                    return {"candidates": [item], "is_test_fixture": True}
                return {**item, "is_test_fixture": True}

        explicit = self.rollback_context(include_versions=False)
        explicit["source_versions"] = copy.deepcopy(valid)
        candidate = propose_revision(explicit, provider=Provider(valid))
        self.assertEqual(candidate["source_versions"], valid)
        self.assertEqual(candidate["validation"]["semantic"], "pending")

        for envelope in (False, True):
            with self.subTest(envelope=envelope), self.assertRaises(CandidateUnavailable):
                propose_revision(
                    explicit,
                    provider=Provider([], envelope=envelope),
                )

    def test_manual_and_expand_proposals_cannot_use_rollback_compatibility(self):
        valid = [{"goal_id": "goal-1", "goal_version": 1, "graph_version": 1}]
        for kind in ("manual", "expand"):
            ctx = self.rollback_context(valid)
            ctx["kind"] = kind
            with self.subTest(kind=kind), self.assertRaises(CandidateUnavailable):
                propose_revision(ctx)

    def test_unmapped_scope_change_cannot_be_claimed_equivalent(self):
        old = node("n-react", "React", coverage=["component state"], context="React 17")
        base = graph(extra_nodes=[old])
        base["edges"].append(edge("e-react", "n-goal", "n-react"))
        new = node("n-react-new", "React", coverage=["component state"], context="React 18")
        ops = [
            {"op": "remove_edge", "edge_id": "e-react"},
            {"op": "remove_node", "node_id": "n-react"},
            {"op": "add_node", "value": new},
            {"op": "add_edge", "value": edge("e-react-new", "n-goal", "n-react-new")},
        ]
        wrong = candidate_shell(base, ops, mappings=[{
            "old_goal_id": "goal-1", "old_node_id": "n-react", "new_node_id": "n-react-new",
            "relation": "equivalent", "transfer_policy": "no_automatic_transfer",
        }])
        report = validate_revision(base, wrong, context(base)["goal"])
        self.assertEqual(report["semantic"], "failed")
        self.assertTrue(any("范围判断为 different" in issue for issue in report["issues"]))

    def test_parent_child_mapping_cannot_be_claimed_equivalent(self):
        base = graph()
        old = next(item for item in base["nodes"] if item["node_id"] == "n-form")
        child = node("n-child-only", "字段校验", "detail", ["字段校验"], "basic", "网页表单")
        operations = [
            {"op": "add_node", "value": child},
        ]
        candidate = candidate_shell(base, operations, mappings=[{
            "old_goal_id": "goal-1", "old_node_id": old["node_id"], "new_node_id": child["node_id"],
            "relation": "equivalent", "transfer_policy": "no_automatic_transfer",
        }])
        report = validate_revision(base, candidate, context(base)["goal"])
        self.assertEqual(report["semantic"], "failed")
        self.assertTrue(any("范围判断为 refines" in issue for issue in report["issues"]))

    def test_provider_receives_goal_boundary_current_graph_and_explicit_materials(self):
        class CapturingProvider(FixtureRevisionProvider):
            def propose(self, value):
                self.seen = value
                return super().propose(value)

        source = {
            "source_id": "provided-source", "url": "https://example.test/material",
            "title": "明确提供资料", "verification_status": "unverified", "checked_at": None,
        }
        ctx = context(graph())
        ctx["goal"]["private_wiki"] = {"note": "private wiki must not reach provider"}
        ctx["materials"] = [{"source_ref": source, "text": "只用于测试回放的已提供文本。"}]
        provider = CapturingProvider()
        propose_revision(ctx, provider=provider)
        self.assertIn("goal", provider.seen)
        self.assertIn("boundary", provider.seen)
        self.assertIn("current_graph", provider.seen)
        self.assertEqual(provider.seen["materials"][0]["text"], ctx["materials"][0]["text"])
        self.assertNotIn("reviewed_claims", provider.seen)
        self.assertNotIn("learner_events", provider.seen)
        self.assertNotIn("private_wiki", provider.seen)

    def test_revision_sorting_discards_illegal_candidate_before_scoring(self):
        base = graph()
        bad = [
            {"op": "add_node", "value": node("n-bad-app", "在线支付", "application")},
            {"op": "add_edge", "value": edge("e-bad-app", "n-goal", "n-bad-app", "application", "required")},
        ]
        good = [
            {"op": "add_node", "value": node("n-good", "表单帮助文本", "detail", ["表单帮助文本"], context="网页表单")},
            {"op": "add_edge", "value": edge("e-good", "n-form", "n-good")},
        ]

        class MultipleProvider:
            method_version = "multi-fixture-v1"
            is_test_fixture = True

            def propose(self, context):
                return {"candidates": [
                    {"operations": bad, "reason": "高覆盖但非法"},
                    {"operations": good, "reason": "合法局部候选"},
                ]}

        candidate = propose_revision(context(base), provider=MultipleProvider())
        self.assertEqual(candidate["reason"].startswith("合法局部候选"), True)
        self.assertNotIn("n-bad-app", str(candidate["operations"]))
        self.assertIn("不代表学习收益", candidate["reason"])

    def test_real_provider_protocol_proposes_local_patch_and_excludes_learner_events(self):
        base = graph()
        new_node = node("n-model-detail", "报名字段校验", "detail", ["报名字段校验"])
        operations = [
            {"op": "add_node", "value": new_node},
            {"op": "add_edge", "value": edge("e-model-detail", "n-form", "n-model-detail")},
        ]
        captured = {}

        class Response(io.BytesIO):
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                self.close()

        content = json.dumps({"operations": operations, "reason": "在焦点表单下增加字段校验。"})
        envelope = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

        def opener(request, timeout):
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return Response(envelope)

        provider = OpenAICompatibleJSONProvider(
            ModelProviderConfig(
                endpoint="https://model.example/v1/chat/completions",
                model="test-model",
                api_key="test-only-secret",
                max_retries=0,
                call_budget=1,
            ),
            opener=opener,
        )
        ctx = context(base)
        ctx["learner_events"][0]["note"] = "must not be sent to provider"
        candidate = propose_revision(ctx, provider=provider)
        validate(candidate, "PatchCandidate")
        sent_user_json = captured["body"]["messages"][1]["content"]
        self.assertNotIn("learner_events", sent_user_json)
        self.assertNotIn("must not be sent to provider", sent_user_json)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertEqual(provider.calls_used, 1)

    def test_revision_rejects_unknown_reference_and_empty_or_malformed_operations(self):
        base = graph()
        unknown = [
            {"op": "add_node", "value": {
                **node("n-invalid-ref", "无来源节点"),
                "evidence_refs": ["unknown-source"],
            }},
        ]
        candidate = propose_revision(
            context(base), provider=FixtureRevisionProvider(unknown)
        )
        self.assertEqual(candidate["validation"]["structural"], "failed")

        class EmptyProvider:
            method_version = "empty-v1"
            def propose(self, _ctx):
                return {"operations": []}

        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(base), provider=EmptyProvider())

        class UnknownFieldProvider:
            method_version = "unknown-field-v1"
            def propose(self, _ctx):
                return {"operations": [
                    {"op": "add_node", "value": node("n-extra", "extra"), "confidence": 0.99}
                ]}

        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(base), provider=UnknownFieldProvider())

    def test_revision_model_timeout_and_stale_base_version_are_rejected(self):
        base = graph()

        def timeout(_request, _timeout):
            raise TimeoutError("do not expose endpoint secret")

        provider = OpenAICompatibleJSONProvider(
            ModelProviderConfig(
                endpoint="https://model.example/v1/chat/completions",
                model="test-model",
                api_key="test-only-secret",
                max_retries=0,
                call_budget=1,
            ),
            opener=timeout,
        )
        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(base), provider=provider)

        ctx = context(base)
        ctx["base_graph_version"] = 0
        stale = propose_revision(ctx, provider=FixtureRevisionProvider())
        self.assertEqual(stale["base_graph_version"], 0)
        self.assertEqual(stale["validation"]["structural"], "failed")
        self.assertTrue(any("图快照不一致" in issue for issue in stale["validation"]["issues"]))

    def test_provider_claim_self_report_is_untrusted_and_unknown_claims_are_rejected(self):
        base = graph()
        valid = FixtureRevisionProvider(claim_checks=[{
            "claim_id": "node:n-validation", "status": "supported",
            "source_ids": [], "basis": "model self-report",
        }])
        candidate = propose_revision(context(base), provider=valid)
        self.assertEqual(candidate["content_status"], "mock")
        self.assertEqual(candidate["validation"]["semantic"], "pending")

        unknown = FixtureRevisionProvider(claim_checks=[{
            "claim_id": "edge:not-in-candidate", "status": "supported",
            "source_ids": [], "basis": "invalid reference",
        }])
        with self.assertRaises(CandidateUnavailable):
            propose_revision(context(base), provider=unknown)

    def test_simulated_review_cannot_promote_non_mock_revision(self):
        base = graph()
        source = {
            "source_id": "review-source", "url": "https://example.test/review",
            "title": "Synthetic review material", "verification_status": "unverified",
            "checked_at": None,
        }
        child = node(
            "n-reviewed-child", "字段校验", "detail", ["字段校验"],
            context="网页表单",
        )
        child["evidence_refs"] = [source["source_id"]]
        relation = edge(
            "e-reviewed-child", "n-form", child["node_id"],
            evidence_refs=[source["source_id"]],
        )
        operations = [
            {"op": "add_node", "value": child},
            {"op": "add_edge", "value": relation},
        ]

        class LiveLikeProvider:
            method_version = "live-like-test-provider"
            is_test_fixture = False
            def propose(self, _context):
                return {"operations": copy.deepcopy(operations), "sources": [source]}

        ctx = context(base)
        ctx["materials"] = [{"source_ref": source, "text": "Synthetic only."}]
        ctx["reviewed_claims"] = [
            {
                "claim_id": "node:n-reviewed-child", "status": "supported",
                "source_ids": [source["source_id"]], "basis": "Synthetic only.",
                "reviewed_by": "test-reviewer", "review_kind": "simulated",
            },
            {
                "claim_id": "edge:e-reviewed-child", "status": "supported",
                "source_ids": [source["source_id"]], "basis": "Synthetic only.",
                "reviewed_by": "test-reviewer", "review_kind": "simulated",
            },
        ]
        candidate = propose_revision(ctx, provider=LiveLikeProvider())
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertTrue(any("生成后调用 review_candidate" in issue for issue in candidate["validation"]["issues"]))


if __name__ == "__main__":
    unittest.main()
