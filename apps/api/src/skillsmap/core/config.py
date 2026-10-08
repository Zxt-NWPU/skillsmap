from dataclasses import dataclass, field
from pathlib import Path
import os
import re

ROOT = Path(__file__).resolve().parents[5]


def local_environment():
    """Read the ignored development file without interpolation or logging secrets."""
    values = {}
    path = ROOT / "deploy/local/.env"
    if os.getenv("SKILLSMAP_ENV") != "production" and path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, separator, value = line.partition("=")
            if not separator or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name.strip()):
                raise ValueError("deploy/local/.env contains an invalid variable declaration")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[name.strip()] = value
    return {**values, **os.environ}


@dataclass(frozen=True)
class Settings:
    database_url: str
    origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://127.0.0.1:8000")
    secure_cookie: bool = False
    enable_mock: bool = True
    run_worker: bool = True
    session_seconds: int = 86400
    algorithm_adapter: str | None = None
    ai_enabled: bool = False
    glm_api_key: str = field(default="", repr=False)
    tavily_api_key: str = field(default="", repr=False)
    ai_timeout_seconds: float = 45
    search_daily_limit: int = 30
    search_monthly_limit: int = 900
    ai_budget_path: str | None = None
    ai_lock_path: str | None = None

    def __post_init__(self):
        if self.algorithm_mode not in ("mock", "member_b_offline", "member_b_model", "member_b_live", "not_configured"):
            raise ValueError("Unknown SKILLSMAP_ALGORITHM_ADAPTER")
        if self.algorithm_mode == "mock" and not self.enable_mock:
            raise ValueError("Mock adapter requires SKILLSMAP_ENABLE_MOCK=true")
        if not 5 <= self.ai_timeout_seconds <= 60:
            raise ValueError("AI timeout must be between 5 and 60 seconds")
        if not 1 <= self.search_daily_limit <= 1000 or not 1 <= self.search_monthly_limit <= 1000:
            raise ValueError("Search limits must be between 1 and 1000")

    @property
    def algorithm_mode(self):
        return self.algorithm_adapter or ("mock" if self.enable_mock else "not_configured")

    @classmethod
    def environment(cls):
        env = local_environment()
        production = env.get("SKILLSMAP_ENV", "development") == "production"
        url = env.get(
            "SKILLSMAP_DATABASE_URL",
            "sqlite:///" + (ROOT / "runtime/storage/skillsmap.local.db").as_posix(),
        )
        mock = (
            env.get("SKILLSMAP_ENABLE_MOCK", "false" if production else "true")
            == "true"
        )
        origins = tuple(
            env.get(
                "SKILLSMAP_ORIGINS", "http://127.0.0.1:5173,http://127.0.0.1:8000"
            ).split(",")
        )
        adapter = env.get("SKILLSMAP_ALGORITHM_ADAPTER") or None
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
            env.get("SKILLSMAP_RUN_WORKER", "true") == "true",
            algorithm_adapter=adapter,
            ai_enabled=env.get("SKILLSMAP_AI_ENABLED", "false").lower() in ("1", "true"),
            glm_api_key=env.get("SKILLSMAP_GLM_API_KEY", "").strip(),
            tavily_api_key=env.get("SKILLSMAP_TAVILY_API_KEY", "").strip(),
            ai_timeout_seconds=float(env.get("SKILLSMAP_AI_TIMEOUT_SECONDS", "45")),
            search_daily_limit=int(env.get("SKILLSMAP_SEARCH_DAILY_LIMIT", "30")),
            search_monthly_limit=int(env.get("SKILLSMAP_SEARCH_MONTHLY_LIMIT", "900")),
            ai_budget_path=env.get("SKILLSMAP_AI_BUDGET_PATH") or None,
            ai_lock_path=env.get("SKILLSMAP_AI_LOCK_PATH") or None,
        )
