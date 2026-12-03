"""Database schema initialization and reset utilities."""

from pathlib import Path

from config.settings import DATABASE_PATH, SCHEMA_PATH
from src.database.connection import get_connection
from src.utils.logger import get_logger

logger = get_logger(__name__)


def init_database(
    db_path: Path | str = DATABASE_PATH,
    schema_path: Path | str = SCHEMA_PATH,
    reset: bool = False,
) -> Path:
    """Initialize the SQLite database using the DDL in ``schema.sql``.

    Args:
        db_path: Target SQLite database file path.
        schema_path: Path to the SQL schema file.
        reset: If True, removes any existing database file before creating tables.

    Returns:
        Resolved path to the initialized SQLite database.
    """
    target_db = Path(db_path)
    ddl_path = Path(schema_path)

    if not ddl_path.exists():
        raise FileNotFoundError(f"Schema file not found: {ddl_path}")

    if reset and target_db.exists():
        target_db.unlink()
        logger.info("Removed existing database at %s", target_db)

    ddl_sql = ddl_path.read_text(encoding="utf-8")

    conn = get_connection(target_db)
    try:
        conn.executescript(ddl_sql)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.commit()
        logger.info("Initialized StockWise database at %s", target_db)
    finally:
        conn.close()

    return target_db


def list_tables(db_path: Path | str = DATABASE_PATH) -> list[str]:
    """Return user-defined table names present in the SQLite database."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name;
            """
        ).fetchall()
        return [row["name"] for row in rows]
    finally:
        conn.close()


if __name__ == "__main__":
    init_database(reset=True)
    tables = list_tables()
    logger.info("Verified %d tables: %s", len(tables), ", ".join(tables))
