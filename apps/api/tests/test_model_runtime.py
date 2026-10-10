"""Synthetic provider/configuration tests; never call a live model."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.services.jobs import renew_lease
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter

ENV = {"SKILLSMAP_MODEL_ENABLED": "1", "SKILLSMAP_MODEL_NAME": "synthetic-model",
       "SKILLSMAP_MODEL_ENDPOINT": "http://127.0.0.1:11434/v1/chat/completions",
       "SKILLSMAP_MODEL_API_KEY": "synthetic-placeholder"}
GOOD = {"nodes": [{"node_id":"a", "title":"a", "description":"a", "kind":"goal",
                   "scope":{"capability_id":None,"coverage":["a"],"depth":"basic","context":"a"},"evidence_refs":[]}], "edges":[]}


class ModelRuntimeTests(unittest.TestCase):
    def test_generic_deepseek_adapter_cannot_bypass_paid_call_gate(self):
        from skillsmap.integrations.model_runtime import ContractJSONProvider, model_call_guard
        from types import SimpleNamespace
        for endpoint, model in (("https://api.deepseek.com/chat/completions", "synthetic-model"),
                                ("https://synthetic.test/chat/completions", "deepseek-flash")):
            underlying = MagicMock(method_version="synthetic")
            underlying.config = SimpleNamespace(endpoint=endpoint, model=model)
            guarded = ContractJSONProvider(underlying, call_guard=model_call_guard(underlying, {}))
            for method in ("generate", "propose", "clarify", "propose_fields"):
                with self.subTest(endpoint=endpoint, method=method), self.assertRaises(ApiFailure) as error:
                    getattr(guarded, method)({})
                self.assertEqual(error.exception.status, 403)
            for method in ("generate", "propose", "clarify", "propose_fields"):
                getattr(underlying, method).assert_not_called()
        model_call_guard(underlying, {"SKILLSMAP_DEEPSEEK_ALLOW_CALLS": "true"})()

    def test_explicit_mode_and_per_operation_budget(self):
        with patch.dict(os.environ, ENV, clear=True):
            a = create_adapter("member_b_model", enable_mock=False)
            b = create_adapter("member_b_model", enable_mock=False)
            self.assertIsNot(a.generation_provider.provider, b.generation_provider.provider)
            self.assertEqual(a.generation_provider.provider.calls_used, 0)
            self.assertEqual(Settings("sqlite://", enable_mock=False, algorithm_adapter="member_b_model").algorithm_mode, "member_b_model")

    def test_disabled_missing_and_invalid_config_fail_closed(self):
        for changes in ({"SKILLSMAP_MODEL_ENABLED": "0"}, {"SKILLSMAP_MODEL_API_KEY": ""},
                        {"SKILLSMAP_MODEL_TIMEOUT_SECONDS": "9999"}):
            with self.subTest(changes=changes), patch.dict(os.environ, {**ENV, **changes}, clear=True):
                with self.assertRaises(ApiFailure) as error:
                    create_adapter("member_b_model", enable_mock=False)
                self.assertNotIn("synthetic-placeholder", error.exception.message)

    def test_offline_mode_does_not_create_provider_even_when_enabled(self):
        with patch.dict(os.environ, ENV, clear=True):
            self.assertIsNone(create_adapter("member_b_offline", enable_mock=False).generation_provider)

    def test_material_file_is_explicit_bounded_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "materials.json"
            for content in ('{}', '[{"secret":"do not send"}]', 'x' * 1_048_577):
                p.write_text(content, encoding="utf-8")
                with patch.dict(os.environ, {**ENV, "SKILLSMAP_SOURCE_MATERIALS_FILE": str(p)}, clear=True):
                    with self.assertRaises(ApiFailure):
                        create_adapter("member_b_model", enable_mock=False)
            p.write_text('[]', encoding="utf-8")
            with patch.dict(os.environ, {**ENV, "SKILLSMAP_SOURCE_MATERIALS_FILE": str(p)}, clear=True):
                self.assertEqual(create_adapter("member_b_model", enable_mock=False).materials_resolver({}), [])

    def test_provider_receives_shapes_without_fabricated_review(self):
        with patch.dict(os.environ, ENV, clear=True):
            adapter = create_adapter("member_b_model", enable_mock=False)
        provider = adapter.generation_provider
        provider.provider = MagicMock()
        provider.provider.generate.return_value = GOOD
        value = {"goal": {"spec": {"title": "synthetic"}}, "materials": []}
        provider.generate(value)
        request = provider.provider.generate.call_args.args[0]
        self.assertIn("SkillNode", request["output_shapes"])
        self.assertNotIn("reviewed_claims", request)
        self.assertNotIn("output_shapes", value)

    def test_decoder_projection_is_small_but_canonical_validation_stays_strict(self):
        with patch.dict(os.environ, {**ENV, "SKILLSMAP_MODEL_JSON_SCHEMA": "true"}, clear=True):
            provider = create_adapter("member_b_model", enable_mock=False).generation_provider
        schema = provider.provider.response_schemas["generate"]
        self.assertNotIn("allOf", schema["properties"]["edges"]["items"])
        self.assertEqual(schema["properties"]["nodes"]["maxItems"], 3)
        self.assertEqual(schema["properties"]["claim_checks"], {"const": []})
        invalid = {"node_id":"a", "title":"a", "description":"a", "kind":"goal",
                   "scope":{"capability_id":None,"coverage":["a"],"depth":"basic","context":"a"},"evidence_refs":[]}
        edge = {"edge_id":"e","source_id":"a","target_id":"a","relation":"composition",
                "requirement":"required","prerequisite_group":{"group_id":"g","rule":"any"},"evidence_refs":[]}
        self.assertTrue(provider.shape_problems({"nodes":[invalid],"edges":[edge]}, {}))

    def test_structural_repair_is_bounded_and_never_fills_model_fields(self):
        with patch.dict(os.environ, ENV, clear=True):
            provider = create_adapter("member_b_model", enable_mock=False).generation_provider
        provider.provider = MagicMock()
        bad = {"nodes": [{"node_id": "a"}], "edges": []}
        good = GOOD
        provider.provider.generate.side_effect = [bad, good]
        self.assertEqual(provider.generate({"materials": []}), good)
        self.assertEqual(provider.provider.generate.call_count, 2)
        self.assertIn("correction_required", provider.provider.generate.call_args.args[0])
        self.assertEqual(bad, {"nodes": [{"node_id": "a"}], "edges": []})
        provider.provider.generate.side_effect = [bad, bad]
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        with self.assertRaises(ModelOutputError):
            provider.generate({"materials": []})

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
