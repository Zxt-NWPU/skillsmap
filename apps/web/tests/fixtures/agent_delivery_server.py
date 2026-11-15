"""Disposable loopback-only backend for the browser delivery regression."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / 'apps/api/src'), str(ROOT / 'algorithms/src')]

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
import uvicorn
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings

database, port, origin = Path(sys.argv[1]).resolve(), int(sys.argv[2]), sys.argv[3]
if database.exists():
    raise SystemExit('Refusing to reuse a database')
settings = Settings(database_url='sqlite:///' + database.as_posix(), origins=(origin,),
    algorithm_adapter='mock', enable_mock=True, run_worker=True, ai_enabled=False,
    graph_search_enabled=False)
engine = create_engine(settings.database_url)
try:
    cfg = Config(str(ROOT / 'apps/api/alembic.ini'))
    with engine.begin() as connection:
        cfg.attributes['connection'] = connection
        command.upgrade(cfg, 'head')
finally:
    engine.dispose()
uvicorn.run(create_app(settings), host='127.0.0.1', port=port, log_level='warning', access_log=False)
