"""WorkBuddy adapter selection and provider-independent repair regressions."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.ai_provider import WorkBuddyGraphProvider
from skillsmap.integrations.model_runtime import ContractJSONProvider
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
from skillsmap.services.jobs import renew_lease

GOOD = {"nodes": [{"node_id":"a", "title":"a", "description":"a", "kind":"goal",
                   "scope":{"capability_id":None,"coverage":["a"],"depth":"basic","context":"a"},"evidence_refs":[]}], "edges":[]}


class ModelRuntimeTests(unittest.TestCase):
    def settings(self, **changes):
        values = dict(database_url="sqlite://", algorithm_adapter="member_b_live",
                      enable_mock=False, ai_enabled=True, ai_provider="workbuddy",
                      workbuddy_api_key="synthetic-workbuddy", graph_max_attempts=4)
        values.update(changes)
        return Settings(**values)

    def test_legacy_network_provider_configuration_is_rejected(self):
        with patch("skillsmap.core.config.local_environment", return_value={"SKILLSMAP_GLM_API_KEY": "synthetic"}):
            with self.assertRaisesRegex(ValueError, "Legacy provider configuration"):
                Settings.environment()
        with patch("skillsmap.core.config.local_environment", return_value={"SKILLSMAP_AI_PROVIDER": "deepseek"}):
            with self.assertRaisesRegex(ValueError, "Only SKILLSMAP_AI_PROVIDER"):
                Settings.environment()
        for provider in ("glm", "deepseek", "unknown"):
            with self.subTest(provider=provider), self.assertRaisesRegex(ValueError, "Only SKILLSMAP_AI_PROVIDER"):
                self.settings(ai_provider=provider)
        with self.assertRaisesRegex(ValueError, "Only SKILLSMAP_SEARCH_PROVIDER"):
            self.settings(search_provider="tavily")

    def test_retired_generic_model_adapter_is_rejected_without_loading_environment(self):
        with self.assertRaisesRegex(ValueError, "Unknown SKILLSMAP_ALGORITHM_ADAPTER"):
            Settings("sqlite://", enable_mock=False, algorithm_adapter="member_b_model")
        with self.assertRaisesRegex(ApiFailure, "旧通用模型适配器已停用"):
            create_adapter("member_b_model", enable_mock=False)

    def test_explicit_workbuddy_mode_builds_one_proxy_provider_without_calling_it(self):
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings())
        self.assertIsInstance(adapter.generation_provider.provider, WorkBuddyGraphProvider)
        self.assertEqual(adapter.generation_provider.provider.runtime.provider_id, "workbuddy")
        self.assertEqual(adapter.generation_provider.provider.runtime.text_model, "deepseek-v4.1-flash")
        self.assertEqual(adapter.generation_provider.provider.calls_used, 0)
        self.assertEqual(adapter.generation_provider.trace.limit, 4)

    def test_offline_mode_does_not_create_a_provider(self):
        adapter = create_adapter("member_b_offline", enable_mock=False)
        self.assertIsNone(adapter.generation_provider)

    def test_provider_receives_contract_shapes_without_fabricated_review(self):
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings())
        wrapped = adapter.generation_provider
        wrapped.provider = MagicMock(method_version="synthetic-workbuddy")
        wrapped.provider.generate.return_value = GOOD
        value = {"goal": {"spec": {"title": "synthetic"}}, "materials": []}
        wrapped.generate(value)
        request = wrapped.provider.generate.call_args.args[0]
        self.assertIn("SkillNode", request["output_shapes"])
        self.assertNotIn("reviewed_claims", request)
        self.assertNotIn("output_shapes", value)

    def test_structural_repair_is_bounded_and_never_fills_model_fields(self):
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings())
        provider = adapter.generation_provider
        provider.provider = MagicMock(method_version="synthetic-workbuddy")
        bad = {"nodes": [{"node_id": "a"}], "edges": []}
        provider.provider.generate.side_effect = [bad, GOOD]
        self.assertEqual(provider.generate({"materials": []}), GOOD)
        self.assertEqual(provider.provider.generate.call_count, 2)
        self.assertIn("correction_required", provider.provider.generate.call_args.args[0])
        self.assertEqual(bad, {"nodes": [{"node_id": "a"}], "edges": []})
        provider.provider.generate.reset_mock()
        provider.provider.generate.side_effect = [bad] * provider.max_attempts
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        with self.assertRaises(ModelOutputError):
            provider.generate({"materials": []})
        self.assertEqual(provider.provider.generate.call_count, provider.max_attempts)

    def test_revision_repair_uses_operation_schema_and_preserves_snapshot(self):
        from test_member_b_adapter import payload
        from skillsmap.integrations.model_runtime import ContractJSONProvider

        value = payload()
        initial = MemberBAlgorithmAdapter().propose(value)
        root = initial["operations"][0]["value"]
        graph = dict(goal_id=value["goal"]["goal_id"], goal_version=2, graph_version=1,
                     nodes=[root], edges=[], sources=[], content_status="source_missing", warnings=[])
        request = dict(goal=value["goal"], current_graph=graph, kind="expand", node_id=root["node_id"],
                       instruction="Add one local skill", base_graph_version=1, source_versions=[], materials=[])
        good = dict(operations=[{"op": "update_node", "value": {**root, "description": "A clearer goal description"}}],
                    sources=[], source_versions=[], node_mappings=[], reason="Describe the same goal", warnings=[],
                    claim_checks=[], is_test_fixture=False)
        bad = dict(nodes=[root], edges=[])
        underlying = MagicMock(method_version="synthetic-revision")
        underlying.propose.side_effect = [bad, good]
        provider = ContractJSONProvider(underlying)
        original = json.loads(json.dumps(request))
        self.assertEqual(provider.propose(request), good)
        self.assertEqual(underlying.propose.call_count, 2)
        call = underlying.propose.call_args.args[0]
        self.assertIn("PatchOperation", call["output_shapes"])
        self.assertIn("correction_required", call)
        self.assertEqual(request, original)
        self.assertEqual(bad, dict(nodes=[root], edges=[]))

    def test_actual_adapter_revision_projection_stays_valid_and_private(self):
        from copy import deepcopy
        from test_member_b_adapter import payload
        from skillsmap.integrations.model_runtime import ContractJSONProvider
        from skillsmap.core.contracts import validate

        snapshot=payload()
        initial=MemberBAlgorithmAdapter().propose(snapshot)
        root=initial['operations'][0]['value']
        snapshot['goal']['graph_version']=1
        snapshot.update(graph=dict(goal_id=snapshot['goal']['goal_id'],goal_version=2,graph_version=1,
                                  nodes=[root],edges=[],sources=[],content_status='source_missing',
                                  warnings=['private graph warning must not reach provider']),
                        kind='expand',node_id=root['node_id'],instruction='Clarify existing description')
        original=deepcopy(snapshot)
        good=dict(operations=[{'op':'update_node','value':{**root,'description':'Clearer same-goal description'}}],
                  sources=[],source_versions=[],node_mappings=[],reason='Clarify same goal',warnings=[],
                  claim_checks=[],is_test_fixture=False)
        underlying=MagicMock(method_version='synthetic-projected-revision')
        underlying.propose.return_value=good
        wrapped=ContractJSONProvider(underlying)
        candidate=MemberBAlgorithmAdapter(revision_provider=wrapped).propose(snapshot)
        self.assertEqual(underlying.propose.call_count,1)
        seen=underlying.propose.call_args.args[0]['current_graph']
        validate(seen,'SkillGraph')
        self.assertEqual(seen['warnings'],[])
        self.assertNotIn('private graph warning',json.dumps(seen))
        self.assertEqual(candidate['validation']['structural'],'passed')
        self.assertEqual(candidate['validation']['semantic'],'pending')
        self.assertEqual(snapshot,original)

    def test_bad_revision_is_bounded_and_classified_as_invalid_graph(self):
        from test_member_b_adapter import payload
        from skillsmap.integrations.model_runtime import ContractJSONProvider
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError

        request = dict(goal=payload()["goal"], current_graph=None, kind="expand", base_graph_version=0,
                       source_versions=[], materials=[])
        underlying = MagicMock(method_version="synthetic-revision")
        underlying.propose.return_value = {"nodes": [], "edges": []}
        provider = ContractJSONProvider(underlying)
        with self.assertRaises(ModelOutputError):
            provider.propose(request)
        self.assertEqual(underlying.propose.call_count, 2)
        self.assertEqual(provider.last_failure.code, "INVALID_GRAPH")
        self.assertNotIn("nodes", provider.last_failure.message)

    def test_revision_transport_failure_is_not_retried_or_misreported_as_format(self):
        from skillsmap.integrations.model_runtime import ContractJSONProvider

        underlying = MagicMock(method_version="synthetic-revision")
        underlying.propose.side_effect = ApiFailure("RATE_LIMITED", "Synthetic provider busy", 429, True)
        provider = ContractJSONProvider(underlying)
        with self.assertRaises(ApiFailure):
            provider.propose({})
        self.assertEqual(underlying.propose.call_count, 1)
        self.assertEqual(provider.last_failure.code, "RATE_LIMITED")

    def test_complete_graph_revision_preserves_explicit_mapping_without_transferring_progress(self):
        from copy import deepcopy
        from test_member_b_adapter import payload
        from skillsmap_algorithms.graph_evolution.api import classify_identity, propose_revision_with_report

        original = payload()
        root = MemberBAlgorithmAdapter().propose(original)["operations"][0]["value"]
        graph = dict(goal_id=original["goal"]["goal_id"], goal_version=2, graph_version=1,
                     nodes=[root], edges=[], sources=[], content_status="source_missing", warnings=[])
        new_root = deepcopy(root)
        new_root["node_id"] += "-v2"
        new_root["scope"]["coverage"].append("additional-synthetic-topic")
        mapping = dict(old_goal_id=graph["goal_id"], old_node_id=root["node_id"],
                       new_node_id=new_root["node_id"], relation=classify_identity(root, new_root),
                       transfer_policy="no_automatic_transfer")
        versions = [dict(goal_id=graph["goal_id"], goal_version=2, graph_version=1)]
        complete = dict(nodes=[new_root], edges=[], sources=[], source_versions=versions,
                        node_mappings=[mapping], reason="Extend the requested scope", warnings=[],
                        claim_checks=[], is_test_fixture=False)
        goal = deepcopy(original["goal"])
        goal["goal_version"] = 3
        goal["spec"]["boundary"]["included_topics"].append("additional-synthetic-topic")
        request = dict(goal=goal, graph=graph, current_graph=graph, base_graph_version=1,
                       source_versions=versions, materials=[], instruction="Extend the goal scope")

        class CompleteGraphProvider:
            method_version = "synthetic-full-graph"
            full_graph_revision = True
            requires_self_review = True
            def __init__(self): self.calls = []
            def propose(self, context):
                self.calls.append(deepcopy(context))
                return deepcopy(complete)

        underlying = CompleteGraphProvider()
        before = deepcopy(request)
        wrapped = ContractJSONProvider(underlying, max_attempts=2)
        candidate, _ = propose_revision_with_report(request, provider=wrapped)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        self.assertEqual(candidate["node_mappings"], [mapping])
        self.assertEqual(candidate["source_versions"], versions)
        self.assertEqual(len(underlying.calls), 2)
        self.assertEqual(request, before)
        self.assertEqual(complete["node_mappings"][0]["transfer_policy"], "no_automatic_transfer")

        complete["source_versions"] = [dict(goal_id=graph["goal_id"], goal_version=99, graph_version=1)]
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        with self.assertRaises(ModelOutputError):
            ContractJSONProvider(underlying, max_attempts=2).propose(request)

    def test_explicit_source_id_alias_uses_catalog_and_rejects_unknown_duplicate_or_conflicting_ids(self):
        from copy import deepcopy
        source = dict(source_id="source-a", url="https://example.org/tutorial", title="Known tutorial",
                      verification_status="reachable", checked_at="2026-10-11T00:00:00Z")
        request = dict(materials=[dict(source_ref=source, text="Synthetic source body")])
        value = dict(nodes=[], edges=[], sources=["source-a"])
        before = deepcopy(value)
        resolved, issues = ContractJSONProvider.materialize_sources(value, request)
        self.assertEqual(issues, [])
        self.assertEqual(resolved["sources"], [source])
        self.assertEqual(value, before)
        for bad in (dict(sources=["missing"]), dict(sources=["source-a", "source-a"]),
                    dict(sources=["source-a"], source_ids=[])):
            with self.subTest(bad=bad):
                self.assertTrue(ContractJSONProvider.materialize_sources(bad, request)[1])

    def test_different_identity_cannot_be_fabricated_into_a_related_or_trusted_mapping(self):
        from copy import deepcopy
        old = deepcopy(GOOD['nodes'][0])
        old['title'] = 'Vectors'
        new = deepcopy(old)
        new.update(node_id='b', title='Unrelated skill')
        new['scope'] = dict(capability_id=None, coverage=['unrelated'], depth='deep', context='other context')
        request = dict(current_graph=dict(goal_id='goal-a', nodes=[old]))
        mapping = dict(old_goal_id='goal-a', old_node_id='a', new_node_id='b', relation='different', transfer_policy='no_automatic_transfer')
        value = dict(nodes=[new], node_mappings=[mapping])
        compiled, problems, warnings = ContractJSONProvider.compile_full_graph_mappings(value, request)
        self.assertEqual(compiled, [])
        self.assertEqual(problems, [])
        self.assertTrue(warnings)
        self.assertEqual(value['node_mappings'], [mapping])
        demoted = ContractJSONProvider.compile_full_graph_mappings(
            {**value, 'node_mappings': [{**mapping, 'relation': 'related'}]}, request)
        self.assertEqual(demoted[:2], ([], []))
        self.assertTrue(demoted[2])
        for invalid in ({**mapping, 'transfer_policy': 'automatic'}, {**mapping, 'old_goal_id': 'other-owner-goal'}):
            self.assertTrue(ContractJSONProvider.compile_full_graph_mappings({**value, 'node_mappings': [invalid]}, request)[1])
        equivalent = {**old, 'node_id': 'b'}
        self.assertTrue(ContractJSONProvider.compile_full_graph_mappings({**value, 'nodes': [equivalent]}, request)[1])
        from skillsmap_algorithms.graph_evolution.api import classify_identity
        self.assertEqual(classify_identity({**old, 'title': 'a'}, new), 'different')

    def test_lease_renewal_checks_claim_and_status(self):
        for claim, status, renewed in (("mine", "running", True), ("other", "running", False), ("mine", "succeeded", False)):
            with self.subTest(claim=claim, status=status):
                db = MagicMock()
                job = MagicMock(lease_token=claim, status=status, lease_until=1)
                db.transaction.return_value.__enter__.return_value.scalar.return_value = job
                stop = MagicMock()
                stop.wait.side_effect = [False, True]
                renew_lease(db, "synthetic-job", "mine", stop)
                self.assertEqual(job.lease_until != 1, renewed)


if __name__ == "__main__":
    unittest.main()
