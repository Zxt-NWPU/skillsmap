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

ENV = {"SKILLSMAP_MODEL_ENABLED": "1", "SKILLSMAP_MODEL_NAME": "synthetic-model",
       "SKILLSMAP_MODEL_ENDPOINT": "http://127.0.0.1:11434/v1/chat/completions",
       "SKILLSMAP_MODEL_API_KEY": "synthetic-placeholder"}
GOOD = {"nodes": [{"node_id":"a", "title":"a", "description":"a", "kind":"goal",
                   "scope":{"capability_id":None,"coverage":["a"],"depth":"basic","context":"a"},"evidence_refs":[]}], "edges":[]}


class ModelRuntimeTests(unittest.TestCase):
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
