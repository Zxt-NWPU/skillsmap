from contextlib import contextmanager
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from skillsmap.models.entities import Goal
from skillsmap.core.errors import ApiFailure


class Database:
    def __init__(self, url):
        self.engine = create_engine(
            url,
            connect_args=(
                {"check_same_thread": False, "timeout": 30}
                if url.startswith("sqlite")
                else {}
            ),
            pool_pre_ping=True,
        )
        if url.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def connect(dbapi, record):
                dbapi.isolation_level = None
                dbapi.execute("PRAGMA foreign_keys=ON")

            @event.listens_for(self.engine, "begin")
            def begin(connection):
                connection.exec_driver_sql("BEGIN" if connection.get_execution_options().get('read_only') else "BEGIN IMMEDIATE")

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def transaction(self):
        with self.sessions() as session:
            with session.begin():
                yield session

    def close(self):
        self.engine.dispose()

    @contextmanager
    def read(self):
        # Progress subscriptions must not acquire SQLite's reserved writer lock.
        with self.engine.connect().execution_options(read_only=True) as connection:
            with self.sessions(bind=connection) as session:
                with session.begin():yield session


def owned_goal(session, owner, goal_id, lock=False):
    query = select(Goal).where(Goal.id == goal_id, Goal.owner_id == owner, Goal.status != 'deleted')
    if lock:
        query = query.with_for_update()
    goal = session.scalar(query)
    if goal is None:
        raise ApiFailure("NOT_FOUND", "找不到目标", 404)
    return goal
