"""The algorithm package keeps only model-independent provider safety helpers."""

import unittest

from skillsmap_algorithms.graph_generation import provider


class GraphProviderSafetyHelperTests(unittest.TestCase):
    def test_credential_redaction_copies_and_drops_sensitive_fields(self):
        original = {"api_key": "do-not-keep", "text": "Bearer abcdefghijklmnop", "nested": ["token=x"]}
        clean = provider.redact_secrets(original)
        self.assertNotIn("api_key", clean)
        self.assertIn("[REDACTED]", clean["text"])
        self.assertIn("[REDACTED]", clean["nested"][0])
        self.assertEqual(original["api_key"], "do-not-keep")

    def test_field_response_checks_shape_and_never_accepts_ability_suggestions(self):
        result = provider._validate_goal_field_response({
            "suggestions": {"spec.domain": "网页", "spec.boundary.included_topics": ["表单"]},
            "questions": ["准备做哪一种网页？", "准备做哪一种网页？"],
        })
        self.assertEqual(result["questions"], ["准备做哪一种网页？"])
        for value in (
            {"suggestions": {"spec.current_level": "熟练"}, "questions": []},
            {"suggestions": {"spec.unknown": "x"}, "questions": []},
            {"suggestions": {}, "questions": ["x" * 501]},
        ):
            with self.subTest(value=value), self.assertRaises(provider.ModelOutputError):
                provider._validate_goal_field_response(value)

    def test_algorithm_package_has_no_direct_model_or_search_client(self):
        for retired_name in ("OpenAICompatibleJSONProvider", "provider_from_environment",
                             "ModelProviderConfig", "provider_environment_status"):
            with self.subTest(name=retired_name):
                self.assertFalse(hasattr(provider, retired_name))


if __name__ == "__main__":
    unittest.main()
