from threading import Event
from skillsmap.core.config import Settings
from skillsmap.repositories.database import Database
from skillsmap.services.jobs import worker_loop

if __name__ == "__main__":
    settings = Settings.environment()
    if settings.algorithm_mode == "not_configured":
        raise SystemExit("Algorithm adapter is not configured")
    worker_loop(Database(settings.database_url), Event(), settings)
