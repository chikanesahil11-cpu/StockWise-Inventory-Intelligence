"""SQLite database connection manager for StockWise.

SQLite is the initial implementation target. Every connection explicitly enables
foreign key enforcement via ``PRAGMA foreign_keys = ON``.
"""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator

from config.settings import DATABASE_PATH


def get_connection(db_path: Path | str = DATABASE_PATH) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys enabled and Row factory set."""
    resolved_path = Path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(resolved_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | str = DATABASE_PATH) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection that commits or rolls back safely."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
