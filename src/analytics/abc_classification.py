"""Phase 5 Module 3: ABC Inventory Classification.

Classifies active SKUs by annual (or configurable window) consumption value:
    Consumption Value = SUM(shipped_qty * unit_cost)

Zero-consumption SKUs are separated as ``ZERO_CONSUMPTION`` so they do not
distort Class C Pareto shares. Positive-consumption SKUs are sorted descending
by consumption value and classified using prior cumulative share:
- Class A: prior_cumulative_share_pct < a_threshold_pct (default 80.0%)
- Class B: a_threshold_pct <= prior_cumulative_share_pct < b_threshold_pct (default 95.0%)
- Class C: prior_cumulative_share_pct >= b_threshold_pct
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import (
    DEFAULT_ABC_A_THRESHOLD_PCT,
    DEFAULT_ABC_B_THRESHOLD_PCT,
    DEFAULT_ABC_LOOKBACK_DAYS,
)
from src.analytics.common import resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)


def classify_abc_inventory(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_ABC_LOOKBACK_DAYS,
    a_threshold_pct: float = DEFAULT_ABC_A_THRESHOLD_PCT,
    b_threshold_pct: float = DEFAULT_ABC_B_THRESHOLD_PCT,
) -> dict:
    """Compute ABC Pareto classification across all active products."""
    if not (0.0 < a_threshold_pct < b_threshold_pct <= 100.0):
        raise ValueError(
            f"Thresholds must satisfy 0 < A ({a_threshold_pct}) < B ({b_threshold_pct}) <= 100."
        )

    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    rows = conn.execute(
        """
        WITH consumption AS (
            SELECT
                st.product_id,
                SUM(st.shipped_qty) AS consumption_units,
                SUM(st.shipped_qty * st.unit_cost) AS consumption_value,
                SUM(st.shipped_qty * st.unit_price) AS shipped_revenue
            FROM sales_transactions st
            JOIN warehouses w ON st.warehouse_id = w.warehouse_id
            WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND st.sale_date BETWEEN ? AND ?
              AND w.is_active = 1
            GROUP BY st.product_id
        ),
        closing_inv AS (
            SELECT
                s.product_id,
                SUM(s.quantity_on_hand) AS closing_on_hand_units,
                SUM(s.stock_value) AS closing_inventory_value
            FROM inventory_snapshots s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            WHERE s.snapshot_date = ?
              AND w.is_active = 1
            GROUP BY s.product_id
        )
        SELECT
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            p.sub_category,
            p.unit_cost,
            COALESCE(c.consumption_units, 0) AS consumption_units,
            COALESCE(c.consumption_value, 0.0) AS consumption_value,
            COALESCE(c.shipped_revenue, 0.0) AS shipped_revenue,
            COALESCE(ci.closing_on_hand_units, 0) AS closing_on_hand_units,
            COALESCE(ci.closing_inventory_value, 0.0) AS closing_inventory_value
        FROM products p
        LEFT JOIN consumption c ON p.product_id = c.product_id
        LEFT JOIN closing_inv ci ON p.product_id = ci.product_id
        WHERE p.is_active = 1
        ORDER BY consumption_value DESC, p.sku ASC;
        """,
        (start_str, end_str, end_str),
    ).fetchall()

    total_consumption_value = sum(float(r["consumption_value"]) for r in rows)
    running_value = 0.0
    classified: list[dict] = []

    class_order = ["A", "B", "C", "ZERO_CONSUMPTION"]
    class_agg: dict[str, dict] = {
        cls: {
            "abc_class": cls,
            "sku_count": 0,
            "consumption_units": 0,
            "consumption_value": 0.0,
            "closing_inventory_value": 0.0,
        }
        for cls in class_order
    }

    for rank_idx, r in enumerate(rows, start=1):
        val = float(r["consumption_value"])
        units = int(r["consumption_units"])
        inv_val = float(r["closing_inventory_value"])

        if val <= 0.0 or total_consumption_value <= 0.0:
            abc_class = "ZERO_CONSUMPTION"
            share_pct = 0.0
            cum_pct = round(running_value * 100.0 / total_consumption_value, 4) if total_consumption_value > 0 else 0.0
        else:
            prior_cum_pct = (running_value * 100.0) / total_consumption_value
            running_value += val
            share_pct = round((val * 100.0) / total_consumption_value, 4)
            cum_pct = round((running_value * 100.0) / total_consumption_value, 4)

            if prior_cum_pct < a_threshold_pct:
                abc_class = "A"
            elif prior_cum_pct < b_threshold_pct:
                abc_class = "B"
            else:
                abc_class = "C"

        c_entry = class_agg[abc_class]
        c_entry["sku_count"] += 1
        c_entry["consumption_units"] += units
        c_entry["consumption_value"] += val
        c_entry["closing_inventory_value"] += inv_val

        classified.append(
            {
                "start_date": start_str,
                "end_date": end_str,
                "period_days": period_days,
                "rank": rank_idx,
                "product_id": int(r["product_id"]),
                "sku": r["sku"],
                "product_name": r["product_name"],
                "category": r["category"],
                "sub_category": r["sub_category"],
                "consumption_units": units,
                "consumption_value": round(val, 2),
                "shipped_revenue": round(float(r["shipped_revenue"]), 2),
                "value_share_pct": share_pct,
                "cumulative_value_pct": cum_pct,
                "abc_class": abc_class,
                "closing_on_hand_units": int(r["closing_on_hand_units"]),
                "closing_inventory_value": round(inv_val, 2),
            }
        )

    total_skus = len(classified)
    total_inv_val = sum(c["closing_inventory_value"] for c in classified)
    summary: list[dict] = []
    for cls in class_order:
        c = class_agg[cls]
        c_val = round(c["consumption_value"], 2)
        c_inv = round(c["closing_inventory_value"], 2)
        summary.append(
            {
                "abc_class": cls,
                "sku_count": c["sku_count"],
                "sku_share_pct": round(c["sku_count"] * 100.0 / total_skus, 2) if total_skus > 0 else None,
                "consumption_units": c["consumption_units"],
                "consumption_value": c_val,
                "consumption_value_share_pct": (
                    round(c_val * 100.0 / total_consumption_value, 2) if total_consumption_value > 0 else 0.0
                ),
                "closing_inventory_value": c_inv,
                "inventory_value_share_pct": round(c_inv * 100.0 / total_inv_val, 2) if total_inv_val > 0 else None,
            }
        )

    logger.info(
        "ABC classification complete for %s..%s (%d SKUs): total_consumption=%.2f",
        start_str,
        end_str,
        total_skus,
        total_consumption_value,
    )
    return {
        "start_date": start_str,
        "end_date": end_str,
        "period_days": period_days,
        "a_threshold_pct": a_threshold_pct,
        "b_threshold_pct": b_threshold_pct,
        "total_consumption_value": round(total_consumption_value, 2),
        "summary_by_class": summary,
        "items": classified,
    }
