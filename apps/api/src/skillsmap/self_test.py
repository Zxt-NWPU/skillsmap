"""Persistent loopback self-test profile using the user's configured providers."""
from dataclasses import replace

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from skillsmap.api.application import create_app
from skillsmap.core.config import ROOT, Settings
from skillsmap.integrations.ai_provider import AIRuntime


def self_test_settings():
    configured = Settings.environment()
    if not (configured.ai_provider == "deepseek" and configured.ai_enabled
            and configured.deepseek_allow_calls and configured.deepseek_api_key):
        raise RuntimeError("Self-test requires an enabled, permitted DeepSeek configuration")
    path = ROOT / "runtime/storage/skillsmap.self-test.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return replace(
        configured,
        database_url="sqlite:///" + path.as_posix(),
        origins=("http://127.0.0.1:5173", "http://127.0.0.1:8000"),
        secure_cookie=False,
        enable_mock=False,
        algorithm_adapter="member_b_live",
        run_worker=True,
        # Native DeepSeek reuses its permitted key; Tavily needs its own key.
        graph_search_enabled=AIRuntime(configured).status()["search_ready"],
        # Preserve the configured/global budgets and lock across live profiles.
    )


def create_self_test_app():
    settings = self_test_settings()
    engine = create_engine(settings.database_url)
    try:
        cfg = Config(str(ROOT / "apps/api/alembic.ini"))
        with engine.begin() as connection:
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
    finally:
        engine.dispose()
    app = create_app(settings)

    @app.get("/api/v1/self-test/status")
    def status():
        with app.state.db.read() as session:
            revision = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        return {
            "profile": "isolated-live-self-test",
            "database_revision": revision,
            "algorithm_mode": settings.algorithm_mode,
            "model_calls_allowed": True,
            "search_requested": True,
            "search_configured": AIRuntime(settings).status()["search_ready"],
            "search_provider": AIRuntime(settings).search_provider,
            "graph_search_enabled": settings.graph_search_enabled,
            "worker_enabled": settings.run_worker,
        }

    return app
