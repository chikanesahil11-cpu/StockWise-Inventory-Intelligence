"""Module 3: Inventory Turnover Analytics (MVP).

Measures Cost of Goods Sold (COGS) and snapshot-averaged Inventory Value over
the exact same inclusive reporting window [start_date, end_date].
COGS uses shipped_qty only (never requested_qty or cancelled orders).
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import DEFAULT_DEMAND_LOOKBACK_DAYS
from src.analytics.common import resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _compute_turnover_metrics(
    cogs: float,
    avg_inventory_value: float,
    period_days: int,
) -> dict:
    """Compute period turnover, annualized turnover, DIO, and status safely."""
    cogs_r = round(float(cogs), 2)
    avg_inv_r = round(float(avg_inventory_value), 2)

    if avg_inventory_value <= 0.0:
        return {
            "cogs": cogs_r,
            "avg_inventory_value": avg_inv_r,
            "period_turnover": None,
            "annualized_turnover": None,
            "dio_days": None,
            "turnover_status": "ZERO_INVENTORY_DENOMINATOR",
        }

    if cogs <= 0.0:
        return {
            "cogs": 0.0,
            "avg_inventory_value": avg_inv_r,
            "period_turnover": 0.0,
            "annualized_turnover": 0.0,
            "dio_days": None,
            "turnover_status": "ZERO_COGS",
        }

    period_itr = cogs / avg_inventory_value
    annualized_itr = period_itr * (365.0 / period_days)
    dio = period_days / period_itr

    return {
        "cogs": cogs_r,
        "avg_inventory_value": avg_inv_r,
        "period_turnover": round(period_itr, 4),
        "annualized_turnover": round(annualized_itr, 4),
        "dio_days": round(dio, 2),
        "turnover_status": "ACTIVE",
    }


def get_company_turnover(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> dict:
    """Compute company-wide inventory turnover and DIO over [start_date, end_date]."""
    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    cogs_row = conn.execute(
        """
        SELECT
            COALESCE(SUM(st.shipped_qty), 0) AS shipped_units,
            COALESCE(SUM(st.shipped_qty * st.unit_cost), 0.0) AS cogs
        FROM sales_transactions st
        JOIN warehouses w ON st.warehouse_id = w.warehouse_id
        JOIN products p ON st.product_id = p.product_id
        WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
          AND st.sale_date BETWEEN ? AND ?
          AND w.is_active = 1
          AND p.is_active = 1;
        """,
        (start_str, end_str),
    ).fetchone()

    inv_row = conn.execute(
        """
        WITH daily_totals AS (
            SELECT
                s.snapshot_date,
                SUM(s.stock_value) AS day_stock_value
            FROM inventory_snapshots s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            JOIN products p ON s.product_id = p.product_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND w.is_active = 1
              AND p.is_active = 1
            GROUP BY s.snapshot_date
        )
        SELECT
            COUNT(*) AS snapshot_days,
            COALESCE(AVG(day_stock_value), 0.0) AS avg_inventory_value
        FROM daily_totals;
        """,
        (start_str, end_str),
    ).fetchone()

    metrics = _compute_turnover_metrics(
        cogs=float(cogs_row["cogs"]),
        avg_inventory_value=float(inv_row["avg_inventory_value"]),
        period_days=period_days,
    )
    return {
        "start_date": start_str,
        "end_date": end_str,
        "period_days": period_days,
        "snapshot_days": int(inv_row["snapshot_days"]),
        "shipped_units": int(cogs_row["shipped_units"]),
        **metrics,
    }


def get_turnover_by_warehouse(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> list[dict]:
    """Compute inventory turnover and DIO by warehouse over [start_date, end_date]."""
    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    rows = conn.execute(
        """
        WITH sales_wh AS (
            SELECT
                st.warehouse_id,
                SUM(st.shipped_qty) AS shipped_units,
                SUM(st.shipped_qty * st.unit_cost) AS cogs
            FROM sales_transactions st
            JOIN products p ON st.product_id = p.product_id
            WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND st.sale_date BETWEEN ? AND ?
              AND p.is_active = 1
            GROUP BY st.warehouse_id
        ),
        daily_wh_inv AS (
            SELECT
                s.warehouse_id,
                s.snapshot_date,
                SUM(s.stock_value) AS day_stock_value
            FROM inventory_snapshots s
            JOIN products p ON s.product_id = p.product_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND p.is_active = 1
            GROUP BY s.warehouse_id, s.snapshot_date
        ),
        avg_wh_inv AS (
            SELECT
                warehouse_id,
                COUNT(*) AS snapshot_days,
                AVG(day_stock_value) AS avg_inventory_value
            FROM daily_wh_inv
            GROUP BY warehouse_id
        )
        SELECT
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            COALESCE(sw.shipped_units, 0) AS shipped_units,
            COALESCE(sw.cogs, 0.0) AS cogs,
            COALESCE(aw.snapshot_days, 0) AS snapshot_days,
            COALESCE(aw.avg_inventory_value, 0.0) AS avg_inventory_value
        FROM warehouses w
        LEFT JOIN sales_wh sw ON w.warehouse_id = sw.warehouse_id
        LEFT JOIN avg_wh_inv aw ON w.warehouse_id = aw.warehouse_id
        WHERE w.is_active = 1
        ORDER BY w.warehouse_code;
        """,
        (start_str, end_str, start_str, end_str),
    ).fetchall()

    results = []
    for r in rows:
        metrics = _compute_turnover_metrics(
            cogs=float(r["cogs"]),
            avg_inventory_value=float(r["avg_inventory_value"]),
            period_days=period_days,
        )
        results.append(
            {
                "start_date": start_str,
                "end_date": end_str,
                "period_days": period_days,
                "warehouse_id": r["warehouse_id"],
                "warehouse_code": r["warehouse_code"],
                "warehouse_name": r["warehouse_name"],
                "snapshot_days": int(r["snapshot_days"]),
                "shipped_units": int(r["shipped_units"]),
                **metrics,
            }
        )
    return results


def get_turnover_by_category(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> list[dict]:
    """Compute inventory turnover and DIO by product category over [start_date, end_date]."""
    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    rows = conn.execute(
        """
        WITH active_categories AS (
            SELECT DISTINCT category FROM products WHERE is_active = 1
        ),
        sales_cat AS (
            SELECT
                p.category,
                SUM(st.shipped_qty) AS shipped_units,
                SUM(st.shipped_qty * st.unit_cost) AS cogs
            FROM sales_transactions st
            JOIN warehouses w ON st.warehouse_id = w.warehouse_id
            JOIN products p ON st.product_id = p.product_id
            WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND st.sale_date BETWEEN ? AND ?
              AND w.is_active = 1
              AND p.is_active = 1
            GROUP BY p.category
        ),
        daily_cat_inv AS (
            SELECT
                p.category,
                s.snapshot_date,
                SUM(s.stock_value) AS day_stock_value
            FROM inventory_snapshots s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            JOIN products p ON s.product_id = p.product_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND w.is_active = 1
              AND p.is_active = 1
            GROUP BY p.category, s.snapshot_date
        ),
        avg_cat_inv AS (
            SELECT
                category,
                COUNT(*) AS snapshot_days,
                AVG(day_stock_value) AS avg_inventory_value
            FROM daily_cat_inv
            GROUP BY category
        )
        SELECT
            ac.category,
            COALESCE(sc.shipped_units, 0) AS shipped_units,
            COALESCE(sc.cogs, 0.0) AS cogs,
            COALESCE(ai.snapshot_days, 0) AS snapshot_days,
            COALESCE(ai.avg_inventory_value, 0.0) AS avg_inventory_value
        FROM active_categories ac
        LEFT JOIN sales_cat sc ON ac.category = sc.category
        LEFT JOIN avg_cat_inv ai ON ac.category = ai.category
        ORDER BY ac.category;
        """,
        (start_str, end_str, start_str, end_str),
    ).fetchall()

    results = []
    for r in rows:
        metrics = _compute_turnover_metrics(
            cogs=float(r["cogs"]),
            avg_inventory_value=float(r["avg_inventory_value"]),
            period_days=period_days,
        )
        results.append(
            {
                "start_date": start_str,
                "end_date": end_str,
                "period_days": period_days,
                "category": r["category"],
                "snapshot_days": int(r["snapshot_days"]),
                "shipped_units": int(r["shipped_units"]),
                **metrics,
            }
        )
    return results


def get_turnover_by_product(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> list[dict]:
    """Compute inventory turnover and DIO by product (across active warehouses)."""
    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    rows = conn.execute(
        """
        WITH sales_prod AS (
            SELECT
                st.product_id,
                SUM(st.shipped_qty) AS shipped_units,
                SUM(st.shipped_qty * st.unit_cost) AS cogs
            FROM sales_transactions st
            JOIN warehouses w ON st.warehouse_id = w.warehouse_id
            WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND st.sale_date BETWEEN ? AND ?
              AND w.is_active = 1
            GROUP BY st.product_id
        ),
        daily_prod_inv AS (
            SELECT
                s.product_id,
                s.snapshot_date,
                SUM(s.stock_value) AS day_stock_value
            FROM inventory_snapshots s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND w.is_active = 1
            GROUP BY s.product_id, s.snapshot_date
        ),
        avg_prod_inv AS (
            SELECT
                product_id,
                COUNT(*) AS snapshot_days,
                AVG(day_stock_value) AS avg_inventory_value
            FROM daily_prod_inv
            GROUP BY product_id
        )
        SELECT
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            COALESCE(sp.shipped_units, 0) AS shipped_units,
            COALESCE(sp.cogs, 0.0) AS cogs,
            COALESCE(ap.snapshot_days, 0) AS snapshot_days,
            COALESCE(ap.avg_inventory_value, 0.0) AS avg_inventory_value
        FROM products p
        LEFT JOIN sales_prod sp ON p.product_id = sp.product_id
        LEFT JOIN avg_prod_inv ap ON p.product_id = ap.product_id
        WHERE p.is_active = 1
        ORDER BY p.sku;
        """,
        (start_str, end_str, start_str, end_str),
    ).fetchall()

    results = []
    for r in rows:
        metrics = _compute_turnover_metrics(
            cogs=float(r["cogs"]),
            avg_inventory_value=float(r["avg_inventory_value"]),
            period_days=period_days,
        )
        results.append(
            {
                "start_date": start_str,
                "end_date": end_str,
                "period_days": period_days,
                "product_id": r["product_id"],
                "sku": r["sku"],
                "product_name": r["product_name"],
                "category": r["category"],
                "snapshot_days": int(r["snapshot_days"]),
                "shipped_units": int(r["shipped_units"]),
                **metrics,
            }
        )
    logger.info("Product turnover computed for %s..%s (%d SKUs)", start_str, end_str, len(results))
    return results
