"""WorkBuddy-only live handoff readiness without real provider calls."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from skillsmap import self_test
from skillsmap.core.config import Settings


class SelfTestProfileTests(unittest.TestCase):
    def configured(self):
        return Settings("sqlite:///daily-never-open.db", ai_enabled=True,
                        ai_provider="workbuddy", workbuddy_api_key="synthetic-only",
                        ai_lock_path="shared.lock", ai_budget_path="shared-budget.db")

    def test_permission_required_before_creating_storage(self):
        disabled = replace(self.configured(), ai_enabled=False)
        with patch.object(self_test.Settings, "environment", return_value=disabled):
            with self.assertRaisesRegex(RuntimeError, "WorkBuddy proxy"):
                self_test.self_test_settings()

    def test_shared_budgets_and_workbuddy_search_readiness(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(self_test, "ROOT", Path(folder)):
            with patch.object(self_test.Settings, "environment", return_value=self.configured()):
                settings = self_test.self_test_settings()
            self.assertTrue(settings.graph_search_enabled)
            self.assertEqual(settings.algorithm_mode, "member_b_live")
            self.assertEqual(settings.ai_budget_path, "shared-budget.db")
            self.assertEqual(settings.ai_lock_path, "shared.lock")
            self.assertFalse(settings.enable_mock)
            with self.assertRaisesRegex(ValueError, "Only SKILLSMAP"):
                replace(self.configured(), search_provider="tavily")

    def test_migrates_only_new_profile_and_starts_without_paid_requests(self):
        migration = self_test.Config(str(self_test.ROOT / "apps/api/alembic.ini"))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            daily = root / "runtime/storage/skillsmap.local.db"
            daily.parent.mkdir(parents=True)
            daily.write_bytes(b"Preserve daily and offline user data")
            with patch.object(self_test, "ROOT", root), \
                 patch.object(self_test, "Config", return_value=migration), \
                 patch.object(self_test.Settings, "environment", return_value=self.configured()), \
                 patch("skillsmap.integrations.ai_provider.AIRuntime._post", side_effect=AssertionError("No paid calls")):
                app = self_test.create_self_test_app()
                with TestClient(app) as client:
                    self.assertEqual(client.get("/api/v1/health").status_code, 200)
                    status = client.get("/api/v1/self-test/status").json()
                    self.assertEqual(status["profile"], "isolated-live-self-test")
                    self.assertTrue(status["search_configured"])
                    self.assertEqual(status["search_provider"], "workbuddy")
                    self.assertTrue(client.get("/api/v1/ai/status").json()["text_ready"])
                    self.assertNotIn("synthetic-only", str(status))
            self.assertEqual(daily.read_bytes(), b"Preserve daily and offline user data")


if __name__ == "__main__":
    unittest.main()
