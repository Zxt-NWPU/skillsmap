"""Create and verify a blank handoff account on the isolated live profile only."""
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
from pathlib import Path
import secrets
from urllib.request import Request, build_opener, HTTPCookieProcessor

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8000/api/v1"


def main():
    path = ROOT / "runtime/storage/skillsmap-self-test-account.json"
    if path.exists():
        raise SystemExit("A handoff account already exists; preserve it without resetting.")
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

    status = call("/self-test/status")
    if not (status.get("profile") == "isolated-live-self-test"
            and status.get("algorithm_mode") == "member_b_live"
            and status.get("model_calls_allowed") is True
            and status.get("database_revision") == "0006"):
        raise SystemExit("Wrong service profile; no account was created.")
    username = "skillsmap_live_" + datetime.now().strftime("%m%d_%H%M%S")
    password = secrets.token_urlsafe(15)
    visitor = call("/auth/session")
    account = call("/auth/register", {"username": username, "password": password}, visitor["csrf_token"])
    call("/auth/logout", {}, account["csrf_token"])
    visitor = call("/auth/session")
    authenticated = call("/auth/login", {"username": username, "password": password}, visitor["csrf_token"])
    counts = {
        "goals": len(call("/goals")),
        "learning_events": len(call("/learner-events")["items"]),
        "agent_conversations": len(call("/agent-conversations")),
        "goal_conversations": len(call("/goal-conversations")),
        "rule_practices": len(call("/rule-practices")),
    }
    if not authenticated.get("user") or any(counts.values()):
        raise RuntimeError("Blank-account verification failed; do not hand it off")
    call("/auth/logout", {}, authenticated["csrf_token"])
    data = dict(username=username, password=password, url="http://127.0.0.1:5173/?start=account",
                profile=status["profile"], created_at=datetime.now(timezone.utc).isoformat(), verified_empty_counts=counts)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation also protects against concurrent accidental overwrites.
    with path.open("x", encoding="utf-8") as handoff:
        handoff.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(dict(username=username, verified_empty_counts=counts,
                         handoff="runtime/storage/skillsmap-self-test-account.json"), ensure_ascii=False))


if __name__ == "__main__":
    main()
