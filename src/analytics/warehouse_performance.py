"""Module 6: Warehouse Performance Analytics (MVP).

Measures warehouse inventory valuation, shipped demand, order-placement
availability/fill rates, point-in-time availability/physical stockout rates,
and daily-pair historical period stockout rates using consistent denominators.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import DEFAULT_DEMAND_LOOKBACK_DAYS
from src.analytics.common import resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)


def get_warehouse_performance(
    conn: sqlite3.Connection,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> list[dict]:
    """Return warehouse-level inventory, demand, and stockout KPIs for [start_date, end_date]."""
    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=start_date, end_date=end_date, lookback_days=lookback_days
    )

    rows = conn.execute(
        """
        WITH closing_snap AS (
            SELECT
                s.warehouse_id,
                COUNT(*) AS active_sku_count,
                SUM(s.quantity_on_hand) AS closing_on_hand_units,
                SUM(s.quantity_reserved) AS closing_reserved_units,
                SUM(s.quantity_on_hand - s.quantity_reserved) AS closing_available_units,
                SUM(s.quantity_on_order) AS closing_open_po_units,
                ROUND(SUM(s.stock_value), 2) AS closing_inventory_value,
                SUM(CASE WHEN s.quantity_on_hand = 0 THEN 1 ELSE 0 END) AS zero_on_hand_skus,
                SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS zero_available_skus
            FROM inventory_snapshots s
            JOIN products p ON s.product_id = p.product_id
            WHERE s.snapshot_date = ?
              AND p.is_active = 1
            GROUP BY s.warehouse_id
        ),
        period_snap AS (
            SELECT
                s.warehouse_id,
                COUNT(*) AS snapshot_pair_days,
                SUM(CASE WHEN s.quantity_on_hand = 0 THEN 1 ELSE 0 END) AS zero_on_hand_pair_days,
                SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS zero_available_pair_days
            FROM inventory_snapshots s
            JOIN products p ON s.product_id = p.product_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND p.is_active = 1
            GROUP BY s.warehouse_id
        ),
        period_sales AS (
            SELECT
                st.warehouse_id,
                SUM(CASE WHEN st.fulfillment_status = 'SHIPPED' THEN 1 ELSE 0 END) AS shipped_orders,
                SUM(CASE WHEN st.fulfillment_status = 'PARTIAL_SHIPPED' THEN 1 ELSE 0 END) AS partial_orders,
                SUM(CASE WHEN st.fulfillment_status = 'UNFULFILLED_STOCKOUT' THEN 1 ELSE 0 END) AS unfulfilled_orders,
                SUM(CASE WHEN st.fulfillment_status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_orders,
                SUM(CASE WHEN st.fulfillment_status = 'ALLOCATED' THEN 1 ELSE 0 END) AS allocated_orders,
                SUM(CASE WHEN st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED') THEN st.shipped_qty ELSE 0 END) AS shipped_units,
                SUM(CASE WHEN st.fulfillment_status IN ('PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT') THEN st.unfulfilled_qty ELSE 0 END) AS unfulfilled_units,
                SUM(CASE WHEN st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED') THEN st.shipped_qty * st.unit_price ELSE 0.0 END) AS shipped_revenue,
                SUM(CASE WHEN st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED') THEN st.shipped_qty * st.unit_cost ELSE 0.0 END) AS shipped_cogs
            FROM sales_transactions st
            JOIN products p ON st.product_id = p.product_id
            WHERE st.sale_date BETWEEN ? AND ?
              AND p.is_active = 1
            GROUP BY st.warehouse_id
        )
        SELECT
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            w.city,
            w.region,
            COALESCE(cs.active_sku_count, 0) AS active_sku_count,
            COALESCE(cs.closing_on_hand_units, 0) AS closing_on_hand_units,
            COALESCE(cs.closing_reserved_units, 0) AS closing_reserved_units,
            COALESCE(cs.closing_available_units, 0) AS closing_available_units,
            COALESCE(cs.closing_open_po_units, 0) AS closing_open_po_units,
            COALESCE(cs.closing_inventory_value, 0.0) AS closing_inventory_value,
            COALESCE(cs.zero_on_hand_skus, 0) AS zero_on_hand_skus,
            COALESCE(cs.zero_available_skus, 0) AS zero_available_skus,
            COALESCE(ps.snapshot_pair_days, 0) AS snapshot_pair_days,
            COALESCE(ps.zero_on_hand_pair_days, 0) AS zero_on_hand_pair_days,
            COALESCE(ps.zero_available_pair_days, 0) AS zero_available_pair_days,
            COALESCE(sl.shipped_orders, 0) AS shipped_orders,
            COALESCE(sl.partial_orders, 0) AS partial_orders,
            COALESCE(sl.unfulfilled_orders, 0) AS unfulfilled_orders,
            COALESCE(sl.cancelled_orders, 0) AS cancelled_orders,
            COALESCE(sl.allocated_orders, 0) AS allocated_orders,
            COALESCE(sl.shipped_units, 0) AS shipped_units,
            COALESCE(sl.unfulfilled_units, 0) AS unfulfilled_units,
            COALESCE(sl.shipped_revenue, 0.0) AS shipped_revenue,
            COALESCE(sl.shipped_cogs, 0.0) AS shipped_cogs
        FROM warehouses w
        LEFT JOIN closing_snap cs ON w.warehouse_id = cs.warehouse_id
        LEFT JOIN period_snap ps ON w.warehouse_id = ps.warehouse_id
        LEFT JOIN period_sales sl ON w.warehouse_id = sl.warehouse_id
        WHERE w.is_active = 1
        ORDER BY w.warehouse_code;
        """,
        (end_str, start_str, end_str, start_str, end_str),
    ).fetchall()

    results: list[dict] = []
    for r in rows:
        active_skus = int(r["active_sku_count"])
        zero_oh_skus = int(r["zero_on_hand_skus"])
        zero_avail_skus = int(r["zero_available_skus"])
        avail_stockout_pct = round(zero_avail_skus * 100.0 / active_skus, 2) if active_skus > 0 else None
        phys_stockout_pct = round(zero_oh_skus * 100.0 / active_skus, 2) if active_skus > 0 else None

        pair_days = int(r["snapshot_pair_days"])
        zero_oh_pair_days = int(r["zero_on_hand_pair_days"])
        zero_avail_pair_days = int(r["zero_available_pair_days"])
        period_avail_stockout_pct = round(zero_avail_pair_days * 100.0 / pair_days, 2) if pair_days > 0 else None
        period_phys_stockout_pct = round(zero_oh_pair_days * 100.0 / pair_days, 2) if pair_days > 0 else None

        shipped_orders = int(r["shipped_orders"])
        partial_orders = int(r["partial_orders"])
        unfulfilled_orders = int(r["unfulfilled_orders"])
        evaluated_orders = shipped_orders + partial_orders + unfulfilled_orders

        shipped_units = int(r["shipped_units"])
        unfulfilled_units = int(r["unfulfilled_units"])
        evaluated_demand_units = shipped_units + unfulfilled_units

        unit_fill_pct = (
            round(shipped_units * 100.0 / evaluated_demand_units, 2)
            if evaluated_demand_units > 0
            else None
        )
        full_order_avail_pct = (
            round(shipped_orders * 100.0 / evaluated_orders, 2)
            if evaluated_orders > 0
            else None
        )

        results.append(
            {
                "start_date": start_str,
                "end_date": end_str,
                "period_days": period_days,
                "warehouse_id": int(r["warehouse_id"]),
                "warehouse_code": r["warehouse_code"],
                "warehouse_name": r["warehouse_name"],
                "city": r["city"],
                "region": r["region"],
                "active_sku_count": active_skus,
                "closing_on_hand_units": int(r["closing_on_hand_units"]),
                "closing_reserved_units": int(r["closing_reserved_units"]),
                "closing_available_units": int(r["closing_available_units"]),
                "closing_open_po_units": int(r["closing_open_po_units"]),
                "closing_inventory_value": float(r["closing_inventory_value"]),
                "zero_on_hand_skus": zero_oh_skus,
                "zero_available_skus": zero_avail_skus,
                "availability_stockout_rate_pct": avail_stockout_pct,
                "physical_stockout_rate_pct": phys_stockout_pct,
                "snapshot_pair_days": pair_days,
                "zero_on_hand_pair_days": zero_oh_pair_days,
                "zero_available_pair_days": zero_avail_pair_days,
                "period_availability_stockout_rate_pct": period_avail_stockout_pct,
                "period_physical_stockout_rate_pct": period_phys_stockout_pct,
                "evaluated_orders": evaluated_orders,
                "shipped_orders": shipped_orders,
                "partial_orders": partial_orders,
                "unfulfilled_orders": unfulfilled_orders,
                "cancelled_orders": int(r["cancelled_orders"]),
                "allocated_orders": int(r["allocated_orders"]),
                "evaluated_demand_units": evaluated_demand_units,
                "shipped_units": shipped_units,
                "unfulfilled_units": unfulfilled_units,
                "unit_fill_rate_pct": unit_fill_pct,
                "full_order_availability_pct": full_order_avail_pct,
                "shipped_revenue": round(float(r["shipped_revenue"]), 2),
                "shipped_cogs": round(float(r["shipped_cogs"]), 2),
            }
        )

    logger.info("Warehouse performance computed for %s..%s: warehouses=%d", start_str, end_str, len(results))
    return results
