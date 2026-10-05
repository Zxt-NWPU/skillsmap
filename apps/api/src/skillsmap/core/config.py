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
    algorithm_adapter: str | None = None

    def __post_init__(self):
        if self.algorithm_mode not in ("mock", "member_b_offline", "member_b_model", "not_configured"):
            raise ValueError("Unknown SKILLSMAP_ALGORITHM_ADAPTER")
        if self.algorithm_mode == "mock" and not self.enable_mock:
            raise ValueError("Mock adapter requires SKILLSMAP_ENABLE_MOCK=true")

    @property
    def algorithm_mode(self):
        return self.algorithm_adapter or ("mock" if self.enable_mock else "not_configured")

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
        adapter = os.getenv("SKILLSMAP_ALGORITHM_ADAPTER") or None
        if production and (
            url.startswith("sqlite")
            or mock
            or any(not x.startswith("https://") for x in origins)
        ):
            raise RuntimeError(
                "Production requires PostgreSQL, HTTPS origins and a real algorithm adapter"
            )
        if production:
            # Development model connectivity does not qualify a production deployment.
            raise RuntimeError("A production algorithm provider is not configured")
        return cls(
            url,
            origins,
            production,
            mock,
            os.getenv("SKILLSMAP_RUN_WORKER", "true") == "true",
            algorithm_adapter=adapter,
        )
