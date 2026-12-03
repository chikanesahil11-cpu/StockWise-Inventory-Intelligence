"""Module 5: Supplier Performance Analytics (MVP).

Calculates On-Time Delivery (OTD%), Fill Rate%, Average Delay Days, and
Average Actual Lead Time per supplier.
- Completed-PO OTD% uses Final Delivery Date = MAX(purchase_receipts.receipt_date)
  for POs in status ('RECEIVED', 'SHORT_CLOSED').
- Incomplete ('OPEN', 'PARTIAL') and 'CANCELLED' POs are excluded from OTD%.
- Suppliers below ``min_completed_pos`` report ``None`` rates with explicit
  history status rather than misleading percentages.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME
from src.analytics.common import parse_iso_date
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _resolve_supplier_as_of(conn: sqlite3.Connection, as_of_date: str | date | None) -> str:
    if as_of_date is not None:
        return parse_iso_date(as_of_date).isoformat()
    row = conn.execute("SELECT MAX(snapshot_date) AS dt FROM inventory_snapshots;").fetchone()
    if row and row["dt"]:
        return str(row["dt"])
    row = conn.execute("SELECT MAX(order_date) AS dt FROM purchase_orders;").fetchone()
    if row and row["dt"]:
        return str(row["dt"])
    return date.today().isoformat()


def get_supplier_performance(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    start_date: str | date | None = None,
    min_completed_pos: int = MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
) -> list[dict]:
    """Return MVP delivery and fill-rate KPIs for all active suppliers."""
    if min_completed_pos < 1:
        raise ValueError("min_completed_pos must be >= 1.")

    end_str = _resolve_supplier_as_of(conn, as_of_date)
    start_str = parse_iso_date(start_date).isoformat() if start_date is not None else "1900-01-01"
    if start_str > end_str:
        raise ValueError(f"start_date ({start_str}) cannot be after as_of_date ({end_str}).")

    rows = conn.execute(
        """
        WITH po_ordered AS (
            SELECT po_id, SUM(ordered_qty) AS ordered_qty
            FROM purchase_order_items
            GROUP BY po_id
        ),
        po_receipt_summary AS (
            SELECT
                pr.po_id,
                MAX(pr.receipt_date) AS final_delivery_date,
                COALESCE(SUM(pri.received_qty), 0) AS received_qty
            FROM purchase_receipts pr
            LEFT JOIN purchase_receipt_items pri ON pr.receipt_id = pri.receipt_id
            WHERE pr.receipt_date <= ?
            GROUP BY pr.po_id
        ),
        po_enriched AS (
            SELECT
                po.po_id,
                po.supplier_id,
                po.order_date,
                po.expected_delivery_date,
                po.status,
                COALESCE(ord.ordered_qty, 0) AS ordered_qty,
                COALESCE(rcp.received_qty, 0) AS received_qty,
                rcp.final_delivery_date
            FROM purchase_orders po
            LEFT JOIN po_ordered ord ON po.po_id = ord.po_id
            LEFT JOIN po_receipt_summary rcp ON po.po_id = rcp.po_id
            WHERE po.order_date BETWEEN ? AND ?
        ),
        sup_agg AS (
            SELECT
                supplier_id,
                COUNT(*) AS total_po_count,
                SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_po_count,
                SUM(CASE WHEN status IN ('OPEN', 'PARTIAL') THEN 1 ELSE 0 END) AS active_open_po_count,
                SUM(CASE WHEN status IN ('OPEN', 'PARTIAL') AND expected_delivery_date < ? THEN 1 ELSE 0 END) AS overdue_open_po_count,
                SUM(CASE WHEN status IN ('RECEIVED', 'SHORT_CLOSED') AND final_delivery_date IS NOT NULL THEN 1 ELSE 0 END) AS completed_po_count,
                SUM(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED')
                         AND final_delivery_date IS NOT NULL
                         AND final_delivery_date <= expected_delivery_date
                        THEN 1 ELSE 0
                    END
                ) AS on_time_po_count,
                SUM(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED')
                         AND final_delivery_date IS NOT NULL
                         AND final_delivery_date > expected_delivery_date
                        THEN 1 ELSE 0
                    END
                ) AS late_po_count,
                AVG(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED') AND final_delivery_date IS NOT NULL
                        THEN MAX(0.0, julianday(final_delivery_date) - julianday(expected_delivery_date))
                    END
                ) AS avg_delay_days,
                AVG(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED') AND final_delivery_date IS NOT NULL
                        THEN (julianday(final_delivery_date) - julianday(order_date))
                    END
                ) AS avg_actual_lead_time_days,
                SUM(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED')
                          OR (status = 'PARTIAL' AND expected_delivery_date < ?)
                        THEN 1 ELSE 0
                    END
                ) AS fill_evaluated_po_count,
                SUM(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED')
                          OR (status = 'PARTIAL' AND expected_delivery_date < ?)
                        THEN ordered_qty ELSE 0
                    END
                ) AS evaluated_ordered_units,
                SUM(
                    CASE
                        WHEN status IN ('RECEIVED', 'SHORT_CLOSED')
                          OR (status = 'PARTIAL' AND expected_delivery_date < ?)
                        THEN received_qty ELSE 0
                    END
                ) AS evaluated_received_units
            FROM po_enriched
            GROUP BY supplier_id
        )
        SELECT
            s.supplier_id,
            s.supplier_code,
            s.supplier_name,
            s.country,
            s.promised_lead_time_days,
            COALESCE(sa.total_po_count, 0) AS total_po_count,
            COALESCE(sa.cancelled_po_count, 0) AS cancelled_po_count,
            COALESCE(sa.active_open_po_count, 0) AS active_open_po_count,
            COALESCE(sa.overdue_open_po_count, 0) AS overdue_open_po_count,
            COALESCE(sa.completed_po_count, 0) AS completed_po_count,
            COALESCE(sa.on_time_po_count, 0) AS on_time_po_count,
            COALESCE(sa.late_po_count, 0) AS late_po_count,
            sa.avg_delay_days,
            sa.avg_actual_lead_time_days,
            COALESCE(sa.fill_evaluated_po_count, 0) AS fill_evaluated_po_count,
            COALESCE(sa.evaluated_ordered_units, 0) AS evaluated_ordered_units,
            COALESCE(sa.evaluated_received_units, 0) AS evaluated_received_units
        FROM suppliers s
        LEFT JOIN sup_agg sa ON s.supplier_id = sa.supplier_id
        WHERE s.is_active = 1
        ORDER BY s.supplier_code;
        """,
        (end_str, start_str, end_str, end_str, end_str, end_str, end_str),
    ).fetchall()

    results: list[dict] = []
    for r in rows:
        completed = int(r["completed_po_count"])
        on_time = int(r["on_time_po_count"])
        promised_lt = int(r["promised_lead_time_days"])

        if completed == 0:
            otd_pct: float | None = None
            otd_status = "NO_COMPLETED_POS"
            avg_delay: float | None = None
            avg_actual_lt: float | None = None
            lt_variance: float | None = None
        elif completed < min_completed_pos:
            otd_pct = None
            otd_status = "INSUFFICIENT_HISTORY"
            avg_delay = round(float(r["avg_delay_days"]), 2)
            avg_actual_lt = round(float(r["avg_actual_lead_time_days"]), 2)
            lt_variance = round(avg_actual_lt - promised_lt, 2)
        else:
            otd_pct = round(on_time * 100.0 / completed, 2)
            otd_status = "SUFFICIENT_HISTORY"
            avg_delay = round(float(r["avg_delay_days"]), 2)
            avg_actual_lt = round(float(r["avg_actual_lead_time_days"]), 2)
            lt_variance = round(avg_actual_lt - promised_lt, 2)

        fill_eval_cnt = int(r["fill_evaluated_po_count"])
        eval_ord = int(r["evaluated_ordered_units"])
        eval_rec = int(r["evaluated_received_units"])
        if fill_eval_cnt == 0 or eval_ord <= 0:
            fill_pct: float | None = None
            fill_status = "NO_EVALUATED_POS"
        elif fill_eval_cnt < min_completed_pos:
            fill_pct = None
            fill_status = "INSUFFICIENT_HISTORY"
        else:
            fill_pct = round(eval_rec * 100.0 / eval_ord, 2)
            fill_status = "SUFFICIENT_HISTORY"

        results.append(
            {
                "as_of_date": end_str,
                "start_date": start_date if start_date is None else start_str,
                "supplier_id": int(r["supplier_id"]),
                "supplier_code": r["supplier_code"],
                "supplier_name": r["supplier_name"],
                "country": r["country"],
                "promised_lead_time_days": promised_lt,
                "total_po_count": int(r["total_po_count"]),
                "cancelled_po_count": int(r["cancelled_po_count"]),
                "active_open_po_count": int(r["active_open_po_count"]),
                "overdue_open_po_count": int(r["overdue_open_po_count"]),
                "completed_po_count": completed,
                "on_time_po_count": on_time,
                "late_po_count": int(r["late_po_count"]),
                "otd_rate_pct": otd_pct,
                "otd_history_status": otd_status,
                "avg_delay_days": avg_delay,
                "avg_actual_lead_time_days": avg_actual_lt,
                "lead_time_variance_days": lt_variance,
                "fill_evaluated_po_count": fill_eval_cnt,
                "evaluated_ordered_units": eval_ord,
                "evaluated_received_units": eval_rec,
                "fill_rate_pct": fill_pct,
                "fill_history_status": fill_status,
            }
        )

    logger.info("Supplier performance computed as of %s: suppliers=%d", end_str, len(results))
    return results
