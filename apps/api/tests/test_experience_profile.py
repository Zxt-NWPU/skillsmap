"""The offline experience cannot read keys, migrate daily data or use cloud providers."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

from skillsmap import experience


class ExperienceProfileTests(unittest.TestCase):
    def test_new_database_and_worker_without_private_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            storage = root / "runtime/storage"
            storage.mkdir(parents=True)
            daily = storage / "skillsmap.local.db"
            daily.write_bytes(b"Daily database must stay unchanged")
            # The migration scripts are real; only the isolated storage root is replaced.
            migration_config = experience.Config(str(experience.ROOT / "apps/api/alembic.ini"))
            with patch.object(experience, "Config", return_value=migration_config), \
                 patch.object(experience, "ROOT", root), \
                 patch("skillsmap.core.config.local_environment", side_effect=AssertionError("No private config")):
                app = experience.create_experience_app()
                with TestClient(app) as client:
                    status = client.get("/api/v1/experience/status").json()
                    self.assertFalse(status["model_calls_allowed"])
                    self.assertFalse(status["search_calls_allowed"])
                    self.assertEqual(client.get("/api/v1/health").status_code, 200)
                    with app.state.db.engine.connect() as connection:
                        self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), "0008")
                    self.assertTrue(app.state.settings.run_worker)
                    self.assertEqual(app.state.settings.algorithm_mode, "mock")
                    self.assertFalse(app.state.settings.ai_enabled)
                    self.assertFalse(hasattr(app.state.settings, "deepseek_api_key"))
                    self.assertFalse(hasattr(app.state.settings, "glm_api_key"))
            self.assertEqual(daily.read_bytes(), b"Daily database must stay unchanged")
