from pathlib import Path
import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL


def create_sqlite_engine(url: URL, *, read_only: bool = False) -> Engine:
    if read_only:
        uri = Path(url.database).resolve().as_uri() + "?mode=ro"
        engine = create_engine(url, creator=lambda: sqlite3.connect(
            uri, uri=True, timeout=2, check_same_thread=False,
        ))
    else:
        engine = create_engine(url, connect_args={"timeout": 2})

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _record) -> None:
        connection.isolation_level = None
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA recursive_triggers=ON")
            cursor.execute("PRAGMA query_only=ON" if read_only else "PRAGMA journal_mode=WAL")
        finally:
            cursor.close()

    @event.listens_for(engine, "begin")
    def begin_sqlite(connection) -> None:
        # Explicit transactions also cover reads, DDL, and a first-write SAVEPOINT.
        operation = "BEGIN IMMEDIATE" if connection.get_execution_options().get("sqlite_begin_immediate") else "BEGIN"
        connection.exec_driver_sql(operation)

    return engine
