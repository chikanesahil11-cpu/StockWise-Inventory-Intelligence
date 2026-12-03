"""Shared date-window and SQLite query helpers for StockWise analytics."""

from __future__ import annotations

from datetime import date, timedelta
import sqlite3


def parse_iso_date(value: str | date) -> date:
    """Convert an ISO YYYY-MM-DD string or date object into a ``date``."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def resolve_as_of_date(conn: sqlite3.Connection, as_of_date: str | date | None = None) -> str:
    """Return the target snapshot date as YYYY-MM-DD.

    Defaults to the latest ``snapshot_date`` present in ``inventory_snapshots``.
    """
    if as_of_date is not None:
        return parse_iso_date(as_of_date).isoformat()

    row = conn.execute("SELECT MAX(snapshot_date) AS max_date FROM inventory_snapshots;").fetchone()
    if row is None or row["max_date"] is None:
        raise ValueError("Cannot resolve as_of_date: inventory_snapshots table is empty.")
    return str(row["max_date"])


def resolve_period_window(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = 90,
) -> tuple[str, str, int]:
    """Resolve an inclusive [start_date, end_date] reporting window and day count.

    Args:
        conn: Active SQLite connection.
        start_date: Inclusive period start date. If omitted, derived from
            ``end_date - (lookback_days - 1) days``.
        end_date: Inclusive period end date. Defaults to latest snapshot date.
        lookback_days: Positive window length used when ``start_date`` is None.

    Returns:
        Tuple of ``(start_date_iso, end_date_iso, period_days)``.
    """
    if lookback_days <= 0 and start_date is None:
        raise ValueError(f"lookback_days must be positive, got {lookback_days}.")

    end_str = resolve_as_of_date(conn, end_date)
    end_dt = parse_iso_date(end_str)

    if start_date is not None:
        start_dt = parse_iso_date(start_date)
    else:
        start_dt = end_dt - timedelta(days=lookback_days - 1)

    if start_dt > end_dt:
        raise ValueError(f"start_date ({start_dt}) cannot be after end_date ({end_dt}).")

    period_days = (end_dt - start_dt).days + 1
    return start_dt.isoformat(), end_dt.isoformat(), period_days
