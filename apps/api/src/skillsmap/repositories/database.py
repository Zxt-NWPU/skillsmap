from contextlib import contextmanager
from sqlalchemy import create_engine, event, select, inspect
from sqlalchemy.orm import sessionmaker
from skillsmap.models.entities import Goal, Job, Patch, GraphVersion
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
        @event.listens_for(self.sessions, 'before_flush')
        def track_graph_changes(session, context, instances):
            ids=session.info.setdefault('_practice_changed_goals',set())
            for row in [*session.new,*session.dirty,*session.deleted]:
                if isinstance(row,Goal):ids.add(row.id)
                elif isinstance(row,(Patch,GraphVersion)) or isinstance(row,Job) and row.result_patch_id:
                    ids.add(row.goal_id)

    @contextmanager
    def transaction(self):
        with self.sessions() as session:
            with session.begin():
                yield session
                session.flush()
                ids=session.info.get('_practice_changed_goals',set())
                # Migration fixtures may legitimately predate Agent storage.
                if ids and inspect(session.connection()).has_table('agent_conversations'):
                    from skillsmap.services.practice_evidence import finalize_changes
                    finalize_changes(session,ids)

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
