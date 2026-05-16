import logging
from collections.abc import Generator
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


logger = logging.getLogger(__name__)


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    if not database_url.startswith("sqlite"):
        return
    parts = urlsplit(database_url)
    raw_path = parts.path
    if not raw_path or raw_path == "/:memory:" or raw_path.endswith(":memory:"):
        return
    db_path = Path(raw_path.lstrip("/")) if parts.netloc == "" else Path(raw_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_parent_dir(settings.database_url)

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(settings.database_url, connect_args=connect_args, future=True)


if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            journal_mode = settings.sqlite_journal_mode.strip()
            if journal_mode:
                cursor.execute(f"PRAGMA journal_mode={journal_mode}")
            busy_timeout = int(settings.sqlite_busy_timeout_ms)
            if busy_timeout > 0:
                cursor.execute(f"PRAGMA busy_timeout={busy_timeout}")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_SQLITE_LIGHTWEIGHT_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "articles": [
        ("locked_at", "DATETIME"),
    ],
}

# 表名 -> "如果这一列还存在,DROP 整张表然后让 create_all 重建"
# 用于不向前兼容的 schema 重设(只对从未持久化过真实数据的表使用)
_SQLITE_DROP_IF_LEGACY_COLUMN: dict[str, str] = {
    "article_analytics": "int_page_read_user",
}


def init_db() -> None:
    import app.models  # noqa: F401

    _drop_legacy_sqlite_tables()
    Base.metadata.create_all(bind=engine)
    _apply_sqlite_lightweight_migrations()


def _drop_legacy_sqlite_tables() -> None:
    if not settings.database_url.startswith("sqlite"):
        return
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, legacy_column in _SQLITE_DROP_IF_LEGACY_COLUMN.items():
            if table not in existing_tables:
                continue
            current = {col["name"] for col in inspector.get_columns(table)}
            if legacy_column in current:
                logger.warning(
                    "dropping table %s (legacy column %s detected, schema rebuild required)",
                    table,
                    legacy_column,
                )
                conn.execute(text(f"DROP TABLE {table}"))


def _apply_sqlite_lightweight_migrations() -> None:
    if not settings.database_url.startswith("sqlite"):
        return
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _SQLITE_LIGHTWEIGHT_COLUMNS.items():
            if table not in existing_tables:
                continue
            current = {col["name"] for col in inspector.get_columns(table)}
            for column_name, column_type in columns:
                if column_name in current:
                    continue
                logger.info("adding column %s.%s on existing sqlite database", table, column_name)
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column_name} {column_type}"))
