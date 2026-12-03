"""Module 1: Inventory Overview Analytics (MVP).

Calculates point-in-time inventory balances, reserved stock, available-to-sell
units, open PO units, inventory position, and valuation at warehouse-SKU,
warehouse, category, product, and company grains.
"""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from datetime import date

from src.analytics.common import resolve_as_of_date
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class InventoryOverviewSummary:
    """Company-wide inventory snapshot summary on ``as_of_date``."""

    as_of_date: str
    active_warehouse_sku_pairs: int
    total_on_hand_units: int
    total_reserved_units: int
    total_available_units: int
    total_open_po_units: int
    total_inventory_position_units: int
    total_inventory_value: float
    zero_on_hand_pairs: int
    zero_available_pairs: int
    availability_stockout_rate_pct: float | None
    physical_stockout_rate_pct: float | None


def get_inventory_detail(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
) -> list[dict]:
    """Return warehouse-SKU inventory overview metrics for ``as_of_date``."""
    target_date = resolve_as_of_date(conn, as_of_date)
    rows = conn.execute(
        """
        SELECT
            s.snapshot_date AS as_of_date,
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            p.sub_category,
            s.quantity_on_hand AS on_hand_units,
            s.quantity_reserved AS reserved_units,
            (s.quantity_on_hand - s.quantity_reserved) AS available_units,
            s.quantity_on_order AS open_po_units,
            (s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved) AS inventory_position_units,
            s.unit_cost,
            ROUND(s.stock_value, 2) AS inventory_value
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1
        ORDER BY w.warehouse_code, p.sku;
        """,
        (target_date,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_inventory_overview_summary(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
) -> InventoryOverviewSummary:
    """Return company-level inventory overview KPIs for ``as_of_date``."""
    target_date = resolve_as_of_date(conn, as_of_date)
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS active_pairs,
            COALESCE(SUM(s.quantity_on_hand), 0) AS total_on_hand,
            COALESCE(SUM(s.quantity_reserved), 0) AS total_reserved,
            COALESCE(SUM(s.quantity_on_hand - s.quantity_reserved), 0) AS total_available,
            COALESCE(SUM(s.quantity_on_order), 0) AS total_open_po,
            COALESCE(SUM(s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved), 0) AS total_inv_pos,
            ROUND(COALESCE(SUM(s.stock_value), 0.0), 2) AS total_value,
            COALESCE(SUM(CASE WHEN s.quantity_on_hand = 0 THEN 1 ELSE 0 END), 0) AS zero_oh,
            COALESCE(SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END), 0) AS zero_avail
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1;
        """,
        (target_date,),
    ).fetchone()

    pairs = int(row["active_pairs"])
    zero_oh = int(row["zero_oh"])
    zero_avail = int(row["zero_avail"])
    availability_stockout_rate = round(zero_avail * 100.0 / pairs, 2) if pairs > 0 else None
    physical_stockout_rate = round(zero_oh * 100.0 / pairs, 2) if pairs > 0 else None

    summary = InventoryOverviewSummary(
        as_of_date=target_date,
        active_warehouse_sku_pairs=pairs,
        total_on_hand_units=int(row["total_on_hand"]),
        total_reserved_units=int(row["total_reserved"]),
        total_available_units=int(row["total_available"]),
        total_open_po_units=int(row["total_open_po"]),
        total_inventory_position_units=int(row["total_inv_pos"]),
        total_inventory_value=float(row["total_value"]),
        zero_on_hand_pairs=zero_oh,
        zero_available_pairs=zero_avail,
        availability_stockout_rate_pct=availability_stockout_rate,
        physical_stockout_rate_pct=physical_stockout_rate,
    )
    logger.info("Inventory overview summary computed for %s: pairs=%d", target_date, pairs)
    return summary


def get_inventory_by_warehouse(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
) -> list[dict]:
    """Return inventory overview aggregated by warehouse."""
    target_date = resolve_as_of_date(conn, as_of_date)
    rows = conn.execute(
        """
        SELECT
            s.snapshot_date AS as_of_date,
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            COUNT(*) AS active_sku_count,
            SUM(s.quantity_on_hand) AS on_hand_units,
            SUM(s.quantity_reserved) AS reserved_units,
            SUM(s.quantity_on_hand - s.quantity_reserved) AS available_units,
            SUM(s.quantity_on_order) AS open_po_units,
            SUM(s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved) AS inventory_position_units,
            ROUND(SUM(s.stock_value), 2) AS inventory_value,
            SUM(CASE WHEN s.quantity_on_hand = 0 THEN 1 ELSE 0 END) AS zero_on_hand_skus,
            SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS zero_available_skus,
            ROUND(
                SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) * 100.0
                / NULLIF(COUNT(*), 0),
                2
            ) AS availability_stockout_rate_pct,
            ROUND(
                SUM(CASE WHEN s.quantity_on_hand = 0 THEN 1 ELSE 0 END) * 100.0
                / NULLIF(COUNT(*), 0),
                2
            ) AS physical_stockout_rate_pct
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1
        GROUP BY w.warehouse_id, w.warehouse_code, w.warehouse_name
        ORDER BY inventory_value DESC, w.warehouse_code;
        """,
        (target_date,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_inventory_by_category(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
) -> list[dict]:
    """Return inventory overview aggregated by product category."""
    target_date = resolve_as_of_date(conn, as_of_date)
    rows = conn.execute(
        """
        SELECT
            s.snapshot_date AS as_of_date,
            p.category,
            COUNT(DISTINCT p.product_id) AS sku_count,
            COUNT(*) AS warehouse_sku_pairs,
            SUM(s.quantity_on_hand) AS on_hand_units,
            SUM(s.quantity_reserved) AS reserved_units,
            SUM(s.quantity_on_hand - s.quantity_reserved) AS available_units,
            SUM(s.quantity_on_order) AS open_po_units,
            SUM(s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved) AS inventory_position_units,
            ROUND(SUM(s.stock_value), 2) AS inventory_value,
            SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS zero_available_pairs
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1
        GROUP BY p.category
        ORDER BY inventory_value DESC, p.category;
        """,
        (target_date,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_inventory_by_product(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
) -> list[dict]:
    """Return inventory overview aggregated by SKU across active warehouses."""
    target_date = resolve_as_of_date(conn, as_of_date)
    rows = conn.execute(
        """
        SELECT
            s.snapshot_date AS as_of_date,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            p.sub_category,
            COUNT(*) AS active_warehouses,
            SUM(s.quantity_on_hand) AS on_hand_units,
            SUM(s.quantity_reserved) AS reserved_units,
            SUM(s.quantity_on_hand - s.quantity_reserved) AS available_units,
            SUM(s.quantity_on_order) AS open_po_units,
            SUM(s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved) AS inventory_position_units,
            ROUND(SUM(s.stock_value), 2) AS inventory_value,
            SUM(CASE WHEN (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS warehouses_out_of_stock
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1
        GROUP BY p.product_id, p.sku, p.product_name, p.category, p.sub_category
        ORDER BY inventory_value DESC, p.sku;
        """,
        (target_date,),
    ).fetchall()
    return [dict(r) for r in rows]
