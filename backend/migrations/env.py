from pathlib import Path

from alembic import context

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.models import Base
from app.models.types import UTCDateTime


def render_item(kind, value, autogen_context):
    if kind == "type" and isinstance(value, UTCDateTime):
        return "sa.DateTime()"
    return False


def run():
    if context.is_offline_mode():
        raise RuntimeError("Run migrations online so SQLite foreign keys and transactional DDL are enabled")
    url = Settings().sqlite_url
    Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_sqlite_engine(url)
    try:
        with engine.connect().execution_options(sqlite_begin_immediate=True) as connection, connection.begin():
            context.configure(connection=connection, target_metadata=Base.metadata,
                              transactional_ddl=True, render_item=render_item)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run()
