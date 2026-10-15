"""Production configuration and explicit single-instance SQLite preparation.

No model calls, account provisioning, or development .env reads occur here.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import ipaddress
import os
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url


def validate_production(settings, *, allow_sqlite):
    if (settings.enable_mock or settings.algorithm_mode != "member_b_live"
            or settings.ai_provider != "deepseek" or not settings.ai_enabled
            or not settings.deepseek_api_key or not settings.deepseek_allow_calls
            or settings.search_provider not in ("auto", "deepseek")):
        raise RuntimeError("Production requires the enabled official DeepSeek live adapter and credentials")
    for origin in settings.origins:
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment or "*" in parsed.netloc
                or parsed.hostname in ("localhost", "127.0.0.1", "::1")):
            raise RuntimeError("Production requires explicit HTTPS frontend origins without paths")
    if not settings.origins or len(settings.proxy_secret) < 32 or not settings.proxy_secret.isascii():
        raise RuntimeError("Production requires a private proxy secret of at least 32 characters")
    directory = Path(settings.data_dir)
    if not settings.data_dir or not directory.is_absolute():
        raise RuntimeError("Production requires an absolute persistent SKILLSMAP_DATA_DIR")
    directory = directory.resolve()
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        database = Path(url.database or "")
        if (not allow_sqlite or not url.database or url.database == ":memory:"
                or not database.is_absolute() or not database.resolve().is_relative_to(directory)
                or database.resolve() == directory or url.query):
            raise RuntimeError("Production SQLite requires explicit opt-in and a file inside the persistent volume")
    elif url.get_backend_name() != "postgresql":
        raise RuntimeError("Unsupported production database")
    for value in (settings.ai_budget_path, settings.ai_lock_path):
        if (not value or not Path(value).is_absolute()
                or not Path(value).resolve().is_relative_to(directory)
                or Path(value).resolve() == directory):
            raise RuntimeError("AI budget and lock must remain inside the persistent volume")
    paths = [Path(settings.ai_budget_path).resolve(), Path(settings.ai_lock_path).resolve()]
    if url.get_backend_name() == "sqlite":
        paths.append(Path(url.database).resolve())
    if len(set(paths)) != len(paths):
        raise RuntimeError("Business database, AI budget and lock must use different files")


def proxy_client(request, settings):
    """Only the trusted edge may assert a client IP; the health probe is read-only."""
    if request.url.path == "/api/v1/health" and request.method in ("GET", "HEAD"):
        return True
    provided = request.headers.get("x-skillsmap-proxy-secret", "")
    if not provided.isascii() or not secrets.compare_digest(provided, settings.proxy_secret):
        return False
    try:
        address = str(ipaddress.ip_address(request.headers.get("x-skillsmap-client-ip", "")))
    except ValueError:
        return False
    request.scope["client"] = (address, 0)
    return True


@contextmanager
def instance_lock(directory):
    """Hold a filesystem lock for migrations and the entire ASGI process lifetime."""
    path = Path(directory) / "server.lock"
    with path.open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Another server is using this volume; deploy exactly one replica") from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_UN)


def prepare_sqlite(settings):
    """Called by the cloud entrypoint under instance_lock, before accepting traffic.

    New empty volumes are initialized. Existing versions are backed up before
    upgrade. Unknown/unversioned nonempty databases fail without modification.
    """
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine
    from skillsmap.core.config import ROOT

    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite":
        raise RuntimeError("This entrypoint supports single-instance SQLite only")
    path = Path(url.database)
    path.parent.mkdir(parents=True, exist_ok=True)
    config = Config(str(ROOT / "apps/api/alembic.ini"))
    scripts = ScriptDirectory.from_config(config)
    head = scripts.get_current_head()
    old = None
    backup = None
    if path.exists() and path.stat().st_size:
        # Read-only preflight cannot create or silently stamp a user's database.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source:
            if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Database integrity check failed")
            tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables:
                if "alembic_version" not in tables:
                    raise RuntimeError("Refusing an unversioned database; restore or migrate it explicitly")
                revisions = source.execute("SELECT version_num FROM alembic_version").fetchall()
                if len(revisions) != 1:
                    raise RuntimeError("Unexpected database revision state")
                old = revisions[0][0]
                scripts.get_revision(old)  # Reject an unknown/newer schema before any migration.
            if old != head and tables:
                backups = Path(settings.data_dir) / "backups"
                backups.mkdir(exist_ok=True)
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup = backups / (stamp + "-before-upgrade.db")
                with closing(sqlite3.connect(backup)) as target:
                    source.backup(target)
                    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise RuntimeError("Backup integrity check failed")
    engine = create_engine(settings.database_url)
    try:
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        with engine.connect() as connection:
            if connection.exec_driver_sql("PRAGMA integrity_check").scalar_one() != "ok":
                raise RuntimeError("Database integrity check failed after migration")
            if connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Database foreign key check failed")
    finally:
        engine.dispose()
    return {"previous_revision": old, "revision": head, "backup_created": backup is not None}


def backup_sqlite(settings):
    """Online native backup; safe while the service runs. Never copies a live .db file."""
    database = Path(make_url(settings.database_url).database)
    if not database.is_file():
        raise RuntimeError("No existing database to back up")
    folder = Path(settings.data_dir) / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-manual.db")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(target)) as backup:
        source.backup(backup)
        if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup integrity check failed")
    return target


def restore_sqlite(settings, backup):
    """Offline restore under instance_lock. Keeps a safety snapshot of current data.

    AI usage budgets are deliberately not rewound by a business database restore.
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from skillsmap.core.config import ROOT

    backup = Path(backup).resolve()
    folder = (Path(settings.data_dir) / "backups").resolve()
    if not backup.is_relative_to(folder) or not backup.is_file():
        raise RuntimeError("Restore source must be an existing file in the persistent backups directory")
    database = Path(make_url(settings.database_url).database)
    if any(Path(str(database) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise RuntimeError("Database journal sidecars exist; stop writers and recover them before restore")
    temporary = database.with_name("restore-" + secrets.token_hex(8) + ".db")
    try:
        with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as source:
            if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Restore source integrity failed")
            if source.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Restore source contains foreign key violations")
            revisions = source.execute("SELECT version_num FROM alembic_version").fetchall()
            if len(revisions) != 1:
                raise RuntimeError("Unexpected backup schema revision")
            ScriptDirectory.from_config(Config(str(ROOT / "apps/api/alembic.ini"))).get_revision(revisions[0][0])
            with closing(sqlite3.connect(temporary)) as target:
                source.backup(target)
        if database.exists():
            backup_sqlite(settings)
        os.replace(temporary, database)
    finally:
        if temporary.exists():
            temporary.unlink()
