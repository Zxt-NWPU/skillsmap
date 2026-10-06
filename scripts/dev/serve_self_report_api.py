"""Disposable PostgreSQL API with synthetic coverage for browser tests."""
import argparse
import asyncio
import os
from pathlib import Path
import sys
import uuid
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from alembic import command
from alembic.config import Config
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.integrations import mock_algorithm
import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop-file", help="Optional absent signal file inside artifacts/reports")
    args = parser.parse_args()
    raw_url = os.environ.get("SKILLSMAP_TEST_DATABASE_URL", "")
    if not raw_url:
        parser.error("Configure SKILLSMAP_TEST_DATABASE_URL for a dedicated PostgreSQL *_tests database")
    url = make_url(raw_url)
    if url.get_backend_name() != "postgresql" or not (url.database or "").endswith("_tests"):
        parser.error("Only a dedicated PostgreSQL database ending in _tests is accepted")
    stop = (ROOT / args.stop_file).resolve() if args.stop_file else None
    if stop and (not stop.is_relative_to(ROOT / "artifacts/reports") or stop.exists()):
        parser.error("The stop file must be absent and inside artifacts/reports")
    schema = "test_" + uuid.uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text("CREATE SCHEMA " + schema))
    app = None
    try:
        isolated = url.update_query_dict({"options": "-csearch_path=" + schema}).render_as_string(hide_password=False)
        old = os.environ.get("SKILLSMAP_DATABASE_URL")
        os.environ["SKILLSMAP_DATABASE_URL"] = isolated
        try:
            command.upgrade(Config(str(ROOT / "apps/api/alembic.ini")), "head")
        finally:
            if old is None: os.environ.pop("SKILLSMAP_DATABASE_URL", None)
            else: os.environ["SKILLSMAP_DATABASE_URL"] = old
        original_node = mock_algorithm.node
        def fixture_node(*values):
            node = original_node(*values)
            node["scope"]["coverage"] = [node["title"] + "概念", node["title"] + "练习"]
            return node
        mock_algorithm.node = fixture_node  # Only this process uses the fixture.
        app = create_app(Settings(isolated, run_worker=True, enable_mock=True, algorithm_adapter="mock", ai_enabled=False))
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8001, log_level="warning"))
        async def serve():
            task = asyncio.create_task(server.serve())
            while not task.done():
                if stop and stop.exists(): server.should_exit = True
                await asyncio.sleep(.2)
            await task
        print("Synthetic PostgreSQL acceptance API: 127.0.0.1:8001", flush=True)
        asyncio.run(serve())
    finally:
        if app: app.state.db.engine.dispose()
        with admin.connect() as connection:
            connection.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        admin.dispose()
        print("Owned acceptance schema removed", flush=True)


if __name__ == "__main__": main()
