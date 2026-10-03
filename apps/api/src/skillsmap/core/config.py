from dataclasses import dataclass
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[5]


@dataclass(frozen=True)
class Settings:
    database_url: str
    origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://127.0.0.1:8000")
    secure_cookie: bool = False
    enable_mock: bool = True
    run_worker: bool = True
    session_seconds: int = 86400

    @classmethod
    def environment(cls):
        production = os.getenv("SKILLSMAP_ENV", "development") == "production"
        url = os.getenv(
            "SKILLSMAP_DATABASE_URL",
            "sqlite:///" + (ROOT / "runtime/storage/skillsmap.local.db").as_posix(),
        )
        mock = (
            os.getenv("SKILLSMAP_ENABLE_MOCK", "false" if production else "true")
            == "true"
        )
        origins = tuple(
            os.getenv(
                "SKILLSMAP_ORIGINS", "http://127.0.0.1:5173,http://127.0.0.1:8000"
            ).split(",")
        )
        if production and (
            url.startswith("sqlite")
            or mock
            or any(not x.startswith("https://") for x in origins)
        ):
            raise RuntimeError(
                "Production requires PostgreSQL, HTTPS origins and a real algorithm adapter"
            )
        return cls(
            url,
            origins,
            production,
            mock,
            os.getenv("SKILLSMAP_RUN_WORKER", "true") == "true",
        )
