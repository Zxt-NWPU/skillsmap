from alembic import context
from sqlalchemy import create_engine
from skillsmap.core.config import Settings
from skillsmap.models.entities import Base


def run():
    engine = create_engine(Settings.environment().database_url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run()
