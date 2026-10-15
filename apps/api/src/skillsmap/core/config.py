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
    ai_provider: str = "glm"
    deepseek_api_key: str = field(default="", repr=False)
    deepseek_allow_calls: bool = False
    graph_search_enabled: bool = False
    human_reviewer_user_id: str = ""
    review_attestation_key: str = field(default="", repr=False)
    graph_max_attempts: int = 6
    agent_max_rounds: int = 6
    ai_reasoning_effort: str = "high"
    ai_reasoning_timeout_seconds: float = 90
    search_provider: str = "auto"

    workbuddy_api_key: str = field(default="", repr=False)
    workbuddy_base_url: str = "http://127.0.0.1:8787/v1"
    workbuddy_auth_file: str = ""
    human_review_users: tuple[str, ...] = ()
    human_review_key: str = field(default="", repr=False)
    independent_review_enabled: bool = False
    production: bool = False
    proxy_secret: str = field(default="", repr=False)
    data_dir: str = ""

    def __post_init__(self):
        from urllib.parse import urlsplit
        proxy=urlsplit(self.workbuddy_base_url)
        if (proxy.scheme!='http' or proxy.hostname not in ('localhost','127.0.0.1','::1')
                or proxy.username or proxy.password or proxy.query or proxy.fragment or proxy.path!='/v1'):
            raise ValueError('WorkBuddy proxy must use a credential-free loopback /v1 URL')
        if self.ai_provider=='workbuddy' and self.search_provider not in ('auto','workbuddy'):
            raise ValueError('WorkBuddy requires its own search provider')
        if self.ai_provider!='workbuddy' and self.search_provider=='workbuddy':
            raise ValueError('WorkBuddy search requires the WorkBuddy provider')
        if self.ai_provider not in ("glm", "deepseek", "workbuddy"):
            raise ValueError("Unknown SKILLSMAP_AI_PROVIDER")
        if self.search_provider not in ("auto", "deepseek", "tavily", "workbuddy"):
            raise ValueError("Unknown SKILLSMAP_SEARCH_PROVIDER")
        if self.algorithm_mode not in ("mock", "member_b_offline", "member_b_model", "member_b_live", "not_configured"):
            raise ValueError("Unknown SKILLSMAP_ALGORITHM_ADAPTER")
        if self.algorithm_mode == "mock" and not self.enable_mock:
            raise ValueError("Mock adapter requires SKILLSMAP_ENABLE_MOCK=true")
        if not 5 <= self.ai_timeout_seconds <= 60:
            raise ValueError("AI timeout must be between 5 and 60 seconds")
        if not 1 <= self.search_daily_limit <= 1000 or not 1 <= self.search_monthly_limit <= 1000:
            raise ValueError("Search limits must be between 1 and 1000")
        if not 2 <= self.graph_max_attempts <= 6 or not 2 <= self.agent_max_rounds <= 6:
            raise ValueError("Agent and graph iteration limits must be between 2 and 6")
        if self.ai_reasoning_effort not in ("low", "high", "max"):
            raise ValueError("Unsupported reasoning effort")
        if not 10 <= self.ai_reasoning_timeout_seconds <= 180:
            raise ValueError("Reasoning timeout must be between 10 and 180 seconds")

    @property
    def algorithm_mode(self):
        return self.algorithm_adapter or ("mock" if self.enable_mock else "not_configured")

    @classmethod
    def environment(cls):
        env = local_environment()
        production = env.get("SKILLSMAP_ENV", "development") == "production"
        data_dir = env.get("SKILLSMAP_DATA_DIR", "").strip()
        url = env.get(
            "SKILLSMAP_DATABASE_URL",
            "sqlite:///" + ((Path(data_dir) / "skillsmap.db") if production and data_dir
                             else ROOT / "runtime/storage/skillsmap.local.db").as_posix(),
        )
        mock = (
            env.get("SKILLSMAP_ENABLE_MOCK", "false" if production else "true")
            == "true"
        )
        origins = tuple(
            env.get(
                "SKILLSMAP_ORIGINS", "http://127.0.0.1:5173,http://127.0.0.1:8000"
            ).strip().split(",")
        )
        origins = tuple(value.strip() for value in origins)
        adapter = env.get("SKILLSMAP_ALGORITHM_ADAPTER") or None
        settings = cls(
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
            ai_budget_path=env.get("SKILLSMAP_AI_BUDGET_PATH") or (
                str(Path(data_dir) / "ai-budget.db") if production and data_dir else None),
            ai_lock_path=env.get("SKILLSMAP_AI_LOCK_PATH") or (
                str(Path(data_dir) / "ai-model.lock") if production and data_dir else None),
            ai_provider=env.get("SKILLSMAP_AI_PROVIDER", "glm").strip().lower(),
            deepseek_api_key=env.get("SKILLSMAP_DEEPSEEK_API_KEY", "").strip(),
            deepseek_allow_calls=env.get("SKILLSMAP_DEEPSEEK_ALLOW_CALLS", "false").lower() == "true",
            graph_search_enabled=env.get("SKILLSMAP_GRAPH_SEARCH_ENABLED", "false").lower() == "true",
            human_reviewer_user_id=env.get("SKILLSMAP_HUMAN_REVIEWER_USER_ID", "").strip(),
            review_attestation_key=env.get("SKILLSMAP_REVIEW_ATTESTATION_KEY", "").strip(),
            graph_max_attempts=int(env.get("SKILLSMAP_GRAPH_MAX_ATTEMPTS", "6")),
            agent_max_rounds=int(env.get("SKILLSMAP_AGENT_MAX_ROUNDS", "6")),
            ai_reasoning_effort=env.get("SKILLSMAP_AI_REASONING_EFFORT", "high"),
            ai_reasoning_timeout_seconds=float(env.get("SKILLSMAP_AI_REASONING_TIMEOUT_SECONDS", "90")),
            search_provider=env.get("SKILLSMAP_SEARCH_PROVIDER", "auto").strip().lower(),
            workbuddy_api_key=env.get("SKILLSMAP_WORKBUDDY_API_KEY", "").strip(),
            workbuddy_base_url=env.get("SKILLSMAP_WORKBUDDY_BASE_URL", "http://127.0.0.1:8787/v1").rstrip("/"),
            workbuddy_auth_file=env.get("SKILLSMAP_WORKBUDDY_AUTH_FILE", ""),
            human_review_users=tuple(x.strip() for x in env.get("SKILLSMAP_HUMAN_REVIEW_USERS", "").split(",") if x.strip()),
            human_review_key=env.get("SKILLSMAP_HUMAN_REVIEW_KEY", ""),
            independent_review_enabled=env.get("SKILLSMAP_INDEPENDENT_REVIEW_ENABLED", "false").lower()=="true",
            production=production,
            proxy_secret=env.get("SKILLSMAP_PROXY_SECRET", "").strip(),
            data_dir=data_dir,
        )
        if production:
            from skillsmap.core.cloud_deployment import validate_production
            validate_production(settings, allow_sqlite=env.get("SKILLSMAP_PRODUCTION_SQLITE") == "true")
        return settings
