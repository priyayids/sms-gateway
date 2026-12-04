from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.settings import DB_FILE

BUSY_TIMEOUT_S = 30


class Base(DeclarativeBase):
    pass


engine = create_engine(f"sqlite:///{DB_FILE}", connect_args={"timeout": BUSY_TIMEOUT_S})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def configure_connection(connection, _record=None):
    connection.isolation_level = None  # let the "begin" hook below decide how transactions start
    for pragma in ("journal_mode = WAL", "foreign_keys = ON", "synchronous = FULL"):
        connection.execute(f"PRAGMA {pragma}")


event.listen(engine, "connect", configure_connection)


@event.listens_for(engine, "begin")
def _begin_immediate(conn):
    # Take the write lock up front. A transaction that reads, then writes, fails at once with "database is locked"
    # if another thread wrote in between, even with a timeout. So don't keep a transaction open over slow work.
    conn.exec_driver_sql("BEGIN IMMEDIATE")


def init_db() -> None:
    # shortcut: create_all only adds missing tables; add Alembic once the schema changes in production
    from app import models  # noqa: F401  (registers tables)

    Base.metadata.create_all(engine)
    # columns added after go-live: create_all won't add them to an existing table
    with engine.begin() as c:
        for table, column, ddl in (("rules", "alarm_type", "INTEGER"), ("users", "role", "VARCHAR(20) NOT NULL DEFAULT 'admin'"),
                                   ("messages", "legacy_id", "INTEGER"), ("groups", "position", "INTEGER NOT NULL DEFAULT 0")):
            if column not in {row[1] for row in c.exec_driver_sql(f"PRAGMA table_info({table})")}:
                c.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        c.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_messages_legacy_id ON messages (legacy_id)")  # same name create_all uses
