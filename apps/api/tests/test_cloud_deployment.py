"""Production boundary, real SQLite upgrade/backup and HTTPS cookie tests; zero external calls."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

from skillsmap.core.config import ROOT, Settings
from skillsmap.core.cloud_deployment import instance_lock, prepare_sqlite, backup_sqlite, restore_sqlite
from skillsmap.api.application import create_app

ORIGIN = "https://synthetic.pages.dev"
SECRET = "synthetic-edge-secret-32-characters-long"


def cloud_environment(directory):
    return dict(SKILLSMAP_ENV="production", SKILLSMAP_DATA_DIR=str(directory),
                SKILLSMAP_PRODUCTION_SQLITE="true", SKILLSMAP_ORIGINS=ORIGIN,
                SKILLSMAP_PROXY_SECRET=SECRET, SKILLSMAP_ENABLE_MOCK="false",
                SKILLSMAP_ALGORITHM_ADAPTER="member_b_live", SKILLSMAP_AI_PROVIDER="deepseek",
                SKILLSMAP_AI_ENABLED="true", SKILLSMAP_DEEPSEEK_API_KEY="synthetic-never-call",
                SKILLSMAP_DEEPSEEK_ALLOW_CALLS="true", SKILLSMAP_SEARCH_PROVIDER="deepseek",
                SKILLSMAP_RUN_WORKER="false")


class CloudDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve()
        self.env = cloud_environment(self.directory)

    def settings(self, **changes):
        with patch("skillsmap.core.config.local_environment", return_value={**self.env, **changes}):
            return Settings.environment()

    def test_production_is_explicit_and_does_not_allow_mock_workbuddy_or_ephemeral_storage(self):
        settings = self.settings()
        self.assertTrue(settings.production and settings.secure_cookie)
        self.assertEqual(settings.ai_budget_path, str(self.directory / "ai-budget.db"))
        cases = [dict(SKILLSMAP_ENABLE_MOCK="true"), dict(SKILLSMAP_ALGORITHM_ADAPTER="member_b_offline"),
                 dict(SKILLSMAP_AI_PROVIDER="workbuddy", SKILLSMAP_SEARCH_PROVIDER="workbuddy"),
                 dict(SKILLSMAP_AI_ENABLED="false"), dict(SKILLSMAP_DEEPSEEK_API_KEY=""),
                 dict(SKILLSMAP_DEEPSEEK_ALLOW_CALLS="false"), dict(SKILLSMAP_PROXY_SECRET="short"),
                 dict(SKILLSMAP_PROXY_SECRET="非ASCII密钥" * 10),
                 dict(SKILLSMAP_ORIGINS="https://example.test/path"), dict(SKILLSMAP_ORIGINS="http://example.test"),
                 dict(SKILLSMAP_ORIGINS="https://*.pages.dev"), dict(SKILLSMAP_PRODUCTION_SQLITE="false"),
                 dict(SKILLSMAP_DATABASE_URL="sqlite://"), dict(SKILLSMAP_DATABASE_URL="sqlite:///relative.db"),
                 dict(SKILLSMAP_DATABASE_URL="sqlite:///" + str(self.directory.parent / "outside.db")),
                 dict(SKILLSMAP_AI_BUDGET_PATH=str(self.directory.parent / "outside-budget.db")),
                 dict(SKILLSMAP_AI_BUDGET_PATH=str(self.directory / "skillsmap.db"))]
        for changes in cases:
            with self.subTest(changes=list(changes)), self.assertRaises((RuntimeError, ValueError)):
                self.settings(**changes)

    def test_production_ignores_local_private_env(self):
        with patch.dict("os.environ", self.env, clear=True), \
                patch("pathlib.Path.read_text", side_effect=AssertionError("Do not read local .env")):
            self.assertEqual(Settings.environment().ai_provider, "deepseek")

    def test_migration_backup_preserves_old_rows_and_restart_preserves_accounts(self):
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine
        settings = self.settings()
        engine = create_engine(settings.database_url)
        config = Config(str(ROOT / "apps/api/alembic.ini"))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0008")
            connection.execute(text("INSERT INTO users(id,username,password_hash) VALUES ('synthetic','synthetic','hash')"))
        engine.dispose()
        with instance_lock(self.directory):
            result = prepare_sqlite(settings)
        self.assertEqual(result["previous_revision"], "0008")
        self.assertTrue(result["backup_created"])
        backup = list((self.directory / "backups").glob("*.db"))[0]
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0], "0008")
            self.assertEqual(connection.execute("SELECT username FROM users").fetchone()[0], "synthetic")
        with instance_lock(self.directory):
            self.assertFalse(prepare_sqlite(settings)["backup_created"])
        with closing(sqlite3.connect(self.directory / "skillsmap.db")) as connection:
            self.assertEqual(connection.execute("SELECT username FROM users").fetchone()[0], "synthetic")
            self.assertEqual(connection.execute("SELECT version_num FROM alembic_version").fetchone()[0], "0010")

    def test_unversioned_database_fails_without_modifying_private_rows(self):
        path = self.directory / "skillsmap.db"
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("CREATE TABLE private_records(value TEXT)")
            connection.execute("INSERT INTO private_records VALUES ('do not modify')")
        before = path.read_bytes()
        with self.assertRaises(RuntimeError):
            prepare_sqlite(self.settings())
        self.assertEqual(path.read_bytes(), before)

    def test_only_one_instance_can_own_a_volume(self):
        with instance_lock(self.directory):
            with self.assertRaises(RuntimeError), instance_lock(self.directory):
                self.fail("Concurrent process acquired volume lock")
        with instance_lock(self.directory):
            pass

    def test_backup_restore_round_trip_and_invalid_backup_preserve_current_database(self):
        settings = self.settings()
        prepare_sqlite(settings)
        database = self.directory / "skillsmap.db"
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("INSERT INTO users(id,username,password_hash) VALUES ('synthetic','before_restore','hash')")
        backup = backup_sqlite(settings)
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("UPDATE users SET username='after_backup'")
        with instance_lock(self.directory):
            restore_sqlite(settings, backup)
        with closing(sqlite3.connect(database)) as connection:
            self.assertEqual(connection.execute("SELECT username FROM users").fetchone()[0], "before_restore")
        self.assertEqual(len(list((self.directory / "backups").glob("*.db"))), 2)
        before = database.read_bytes()
        invalid = self.directory / "backups/invalid.db"
        invalid.write_text("not a database", encoding="utf-8")
        with self.assertRaises(sqlite3.DatabaseError), instance_lock(self.directory):
            restore_sqlite(settings, invalid)
        self.assertEqual(database.read_bytes(), before)

    def test_proxy_auth_cookie_csrf_and_user_isolation_over_https(self):
        settings = self.settings()
        prepare_sqlite(settings)
        app = create_app(settings)
        headers = {"X-SkillsMap-Proxy-Secret": SECRET, "X-SkillsMap-Client-IP": "203.0.113.7", "Origin": ORIGIN}
        with patch("skillsmap.integrations.ai_provider.urlopen", side_effect=AssertionError("No live model")), \
                TestClient(app, base_url=ORIGIN) as client:
            self.assertEqual(client.get("/api/v1/health").status_code, 200)
            self.assertEqual(client.get("/api/v1/auth/session").status_code, 403)
            self.assertEqual(client.get("/api/v1/ai/status", headers={**headers, "X-SkillsMap-Proxy-Secret": "spoofed"}).status_code, 403)
            session = client.get("/api/v1/auth/session", headers=headers)
            cookie = session.headers["set-cookie"].lower()
            for flag in ("secure", "httponly", "samesite=strict"):
                self.assertIn(flag, cookie)
            self.assertNotIn("domain=", cookie)
            csrf = session.json()["csrf_token"]
            credentials = {"username": "cloud_synthetic", "password": "Synthetic-password-429!"}
            self.assertEqual(client.post("/api/v1/auth/register", headers=headers, json=credentials).status_code, 403)
            writes = {**headers, "X-CSRF-Token": csrf}
            self.assertEqual(client.post("/api/v1/auth/register", headers={**writes, "Origin": "https://attacker.invalid"}, json=credentials).status_code, 403)
            result = client.post("/api/v1/auth/register", headers=writes, json=credentials)
            self.assertEqual(result.status_code, 200, result.text)
            user = result.json()["user"]
            self.assertEqual(client.get("/api/v1/auth/session", headers=headers).json()["user"], user)
            self.assertEqual(client.get("/api/v1/ai/status", headers=headers).json()["provider"], "deepseek")
            with app.state.db.transaction() as connection:
                values = connection.execute(text("SELECT DISTINCT address_hash FROM auth_attempts")).scalars().all()
                from skillsmap.core.security import digest
                self.assertEqual(values, [digest("203.0.113.7")])
        # Recreate the application, keeping only the persistent volume.
        with TestClient(create_app(settings), base_url=ORIGIN) as client:
            self.assertFalse(prepare_sqlite(settings)["backup_created"])
            csrf = client.get("/api/v1/auth/session", headers=headers).json()["csrf_token"]
            result = client.post("/api/v1/auth/login", headers={**headers, "X-CSRF-Token": csrf}, json=credentials)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["user"], user)
