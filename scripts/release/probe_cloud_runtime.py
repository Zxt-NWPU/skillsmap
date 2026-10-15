"""Run INSIDE the built image with --network none and a NEW /data tmpfs.

Only synthetic accounts/credentials. Exercises the actual cloud entrypoint and
checks persistence across a full process restart; never invokes a model.
"""
import http.cookiejar
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="/data", help="An existing empty isolated test directory")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    directory = Path(args.data_dir).resolve()
    if (os.environ.get("SKILLSMAP_CLOUD_SMOKE_TEST") != "true" or not directory.is_dir()
            or any(directory.iterdir())):
        raise SystemExit("Requires an explicit smoke-test flag and an EMPTY isolated data directory")
    if not 1024 <= args.port <= 65535:
        raise SystemExit("Invalid isolated test port")
    base = "http://127.0.0.1:" + str(args.port)
    secret = "synthetic-edge-secret-for-container-only"
    env = {**{key: value for key, value in os.environ.items() if not key.startswith("SKILLSMAP_")},
           "SKILLSMAP_ENV": "production", "SKILLSMAP_DATA_DIR": str(directory),
           "RAILWAY_VOLUME_MOUNT_PATH": str(directory),
           "SKILLSMAP_DATABASE_URL": "sqlite:///" + (directory / "skillsmap.db").as_posix(),
           "SKILLSMAP_PRODUCTION_SQLITE": "true", "SKILLSMAP_ORIGINS": "https://synthetic.pages.dev",
           "SKILLSMAP_PROXY_SECRET": secret, "SKILLSMAP_ENABLE_MOCK": "false",
           "SKILLSMAP_ALGORITHM_ADAPTER": "member_b_live", "SKILLSMAP_AI_PROVIDER": "deepseek",
           "SKILLSMAP_AI_ENABLED": "true", "SKILLSMAP_DEEPSEEK_API_KEY": "synthetic-never-call",
           "SKILLSMAP_DEEPSEEK_ALLOW_CALLS": "true", "SKILLSMAP_SEARCH_PROVIDER": "deepseek",
           "SKILLSMAP_RUN_WORKER": "true", "PORT": str(args.port)}
    headers = {"X-SkillsMap-Proxy-Secret": secret, "X-SkillsMap-Client-IP": "203.0.113.7",
               "Origin": "https://synthetic.pages.dev", "Content-Type": "application/json"}
    credentials = {"username": "cloud_synthetic", "password": "Synthetic-password-429!"}

    def send(path, value=None, extra=None):
        request = Request(base + "/api/v1/" + path,
                          data=json.dumps(value).encode() if value is not None else None,
                          headers={**headers, **(extra or {})})
        with urlopen(request, timeout=5) as response:
            return json.load(response), response.headers

    user = None
    for action in ("register", "login"):
        process = subprocess.Popen([sys.executable, "deploy/containers/railway_start.py"], env=env)
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError("Cloud entrypoint exited before readiness")
                try:
                    health, _ = send("health")
                    break
                except URLError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Cloud readiness timeout")
            assert health["storage"] == "sqlite" and health["algorithm_mode"] == "member_b_live"
            session, response_headers = send("auth/session")
            cookie = http.cookiejar.split_header_words(response_headers.get_all("set-cookie"))[0][0]
            raw_cookie = response_headers.get("set-cookie").lower()
            assert "secure" in raw_cookie and "httponly" in raw_cookie and "samesite=strict" in raw_cookie
            auth_headers = {"Cookie": cookie[0] + "=" + cookie[1], "X-CSRF-Token": session["csrf_token"]}
            result, _ = send("auth/" + action, credentials, auth_headers)
            if user is None:
                user = result["user"]
            else:
                assert result["user"] == user, "Account changed across full restart"
            status, _ = send("ai/status")
            assert status["provider"] == "deepseek" and status["text_ready"]
            try:
                urlopen(base + "/api/v1/auth/session", timeout=5)
            except HTTPError as error:
                assert error.code == 403
            else:
                raise AssertionError("Backend allowed a request without the edge secret")
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    print("PASS: Cloud startup, migrations, secure cookies, proxy boundary and account persistence; zero model calls")


if __name__ == "__main__":
    main()
