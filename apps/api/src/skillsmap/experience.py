"""Isolated local experience profile: no user configuration or network providers."""
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from skillsmap.api.application import create_app
from skillsmap.core.config import ROOT, Settings


def experience_settings():
    # A fixed separate file prevents accidental migration of the daily database.
    path = ROOT / "runtime/storage/skillsmap.experience.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return Settings(
        "sqlite:///" + path.as_posix(),
        algorithm_adapter="mock",
        enable_mock=True,
        run_worker=True,
        ai_enabled=False,
        deepseek_allow_calls=False,
        graph_search_enabled=False,
        ai_budget_path=str(ROOT / "runtime/storage/skillsmap.experience-ai-budget.db"),
        ai_lock_path=str(ROOT / "runtime/storage/skillsmap.experience-ai.lock"),
    )


def create_experience_app():
    settings = experience_settings()
    engine = create_engine(settings.database_url)
    try:
        cfg = Config(str(ROOT / "apps/api/alembic.ini"))
        # Supplied connection bypasses Settings.environment() and all private .env.
        with engine.begin() as connection:
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
    finally:
        engine.dispose()
    app = create_app(settings)

    @app.get("/api/v1/experience/status")
    def status():
        return {
            "profile": "isolated-offline-experience",
            "database_revision": "0007",
            "algorithm_mode": "mock",
            "model_calls_allowed": False,
            "search_calls_allowed": False,
        }

    return app
