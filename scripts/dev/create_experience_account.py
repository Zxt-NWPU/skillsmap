"""Create one new empty account only on the isolated, offline local profile."""
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
from pathlib import Path
import secrets
from urllib.request import Request, build_opener, HTTPCookieProcessor

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8000/api/v1"


def main():
    path = ROOT / "runtime/storage/skillsmap-experience-account.json"
    if path.exists():
        raise SystemExit("A handoff account already exists. Preserve it; do not reset or overwrite it.")
    http = build_opener(HTTPCookieProcessor(CookieJar()))
    def call(route, body=None, csrf=None):
        headers = {"Origin": "http://127.0.0.1:5173"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(BASE + route, data=None if body is None else json.dumps(body).encode(), headers=headers)
        with http.open(request, timeout=15) as response:
            return json.load(response)
    status = call("/experience/status")
    if status != {
        "profile": "isolated-offline-experience", "database_revision": "0006",
        "algorithm_mode": "mock", "model_calls_allowed": False, "search_calls_allowed": False,
    }:
        raise SystemExit("Only the isolated offline profile is allowed; no account was created.")
    username = "skillsmap_test_" + datetime.now().strftime("%m%d_%H%M%S")
    password = secrets.token_urlsafe(15)
    visitor = call("/auth/session")
    account = call("/auth/register", {"username": username, "password": password}, visitor["csrf_token"])
    if not account.get("user"):
        raise RuntimeError("Registration did not return an account")
    # Authenticate again using the same path that the user will use.
    call("/auth/logout", {}, account["csrf_token"])
    visitor = call("/auth/session")
    call("/auth/login", {"username": username, "password": password}, visitor["csrf_token"])
    counts = {
        "goals": len(call("/goals")),
        "learning_events": len(call("/learner-events")["items"]),
        "agent_conversations": len(call("/agent-conversations")),
        "goal_conversations": len(call("/goal-conversations")),
        "rule_practices": len(call("/rule-practices")),
    }
    if any(counts.values()):
        raise RuntimeError("The new account is not empty; do not hand it off")
    data = dict(username=username, password=password, url="http://127.0.0.1:5173/?start=account",
                profile=status["profile"], created_at=datetime.now(timezone.utc).isoformat(), verified_empty_counts=counts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Empty account created and login verified. Private handoff: runtime/storage/skillsmap-experience-account.json")


if __name__ == "__main__":
    main()
