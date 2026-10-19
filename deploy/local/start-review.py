"""Portable review server. Offline by default; live AI needs --ai and your key."""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'apps/api/src'), str(ROOT / 'algorithms/src')]


def review_settings(root, port, live=False):
    from skillsmap.core.config import Settings
    folder = root / 'runtime/storage'
    folder.mkdir(parents=True, exist_ok=True)
    database = folder / ('review-ai.db' if live else 'review-demo.db')
    url = 'sqlite:///' + database.as_posix()
    origins = (f'http://127.0.0.1:{port}', f'http://localhost:{port}')
    if not live:
        # Do not read local credentials or inherit the daily database in offline mode.
        settings = Settings(database_url=url, origins=origins, enable_mock=True,
                            ai_enabled=False, graph_search_enabled=False,
                            run_worker=False, algorithm_adapter='member_b_offline')
    else:
        configured = Settings.environment()
        from skillsmap.integrations.ai_provider import AIRuntime
        runtime = AIRuntime(configured)
        if not runtime.status()['text_ready']:
            raise RuntimeError('AI is not ready. Configure your own credentials and allow calls; no request was sent.')
        settings = replace(configured, database_url=url, origins=origins,
                           production=False, secure_cookie=False, enable_mock=False,
                           run_worker=True, algorithm_adapter='member_b_live',
                           ai_budget_path=configured.ai_budget_path or str(root/'runtime/review-ai-budget.json'),
                           ai_lock_path=configured.ai_lock_path or str(root/'runtime/review-ai.lock'))
    return settings, database


def initialize_new_database(settings, path, root):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, text
    config = Config(str(root/'apps/api/alembic.ini'))
    config.set_main_option('script_location', str(root/'apps/api/migrations'))
    existed = path.exists()
    engine = create_engine(settings.database_url)
    try:
        if existed:
            with engine.connect() as connection:
                revisions = set(connection.execute(text('SELECT version_num FROM alembic_version')).scalars())
            if revisions != set(ScriptDirectory.from_config(config).get_heads()):
                raise RuntimeError('Existing review database requires an explicit backed-up migration. Startup refused.')
        else:
            with engine.begin() as connection:
                config.attributes['connection'] = connection
                command.upgrade(config, 'head')
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--offline', action='store_true', help='Local demonstration; no model or search calls (default)')
    mode.add_argument('--ai', action='store_true', help='Enable real model calls using your own configured provider')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Choose an unprivileged port between 1024 and 65535')
    if not (ROOT/'apps/web/dist/index.html').is_file():
        parser.error('Compiled web missing: run npm ci and npm run build inside apps/web')
    settings, database = review_settings(ROOT, args.port, args.ai)
    initialize_new_database(settings, database, ROOT)
    from skillsmap.api.application import create_app
    from skillsmap.api.web_delivery import install_frontend
    import uvicorn
    app = create_app(settings)
    install_frontend(app, ROOT/'apps/web/dist')
    print(f'Review mode: {"live AI" if args.ai else "offline / no model calls"}; open http://127.0.0.1:{args.port}/', flush=True)
    uvicorn.run(app, host='127.0.0.1', port=args.port, log_level='warning')


if __name__ == '__main__':
    main()
