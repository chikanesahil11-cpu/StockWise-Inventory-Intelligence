"""Module 4: Basic Replenishment & Reorder Engine (MVP).

MVP deterministic replenishment policy (warehouse-SKU grain):
- Demand: 90-day shipped-demand average (includes zero-sale days in denominator).
- Lead Time: Historical completed-PO average lead time when >= min_po_history
  completed POs exist for the primary supplier; otherwise promised_lead_time_days.
- Safety Stock (MVP): avg_daily_demand * safety_stock_days (default 7 days).
- Reorder Point (ROP): (avg_daily_demand * effective_lead_time_days) + safety_stock.
- Inventory Position: on_hand + remaining_open_po_qty - reserved_qty.
- Zero-demand SKUs do not trigger replenishment recommendations.
"""

from __future__ import annotations

from datetime import date
import math
import sqlite3

from config.settings import (
    DEFAULT_DEMAND_LOOKBACK_DAYS,
    DEFAULT_MVP_SAFETY_STOCK_DAYS,
    DEFAULT_TARGET_COVER_DAYS,
    MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
)
from src.analytics.common import resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)


def generate_reorder_recommendations(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    target_cover_days: int = DEFAULT_TARGET_COVER_DAYS,
    safety_stock_days: int = DEFAULT_MVP_SAFETY_STOCK_DAYS,
    min_po_history: int = MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
) -> list[dict]:
    """Generate MVP replenishment recommendations at warehouse-SKU grain."""
    if lookback_days <= 0:
        raise ValueError("lookback_days must be positive.")
    if target_cover_days < 0 or safety_stock_days < 0:
        raise ValueError("target_cover_days and safety_stock_days must be non-negative.")
    if min_po_history < 1:
        raise ValueError("min_po_history must be >= 1.")

    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=None, end_date=as_of_date, lookback_days=lookback_days
    )

    # 1. Supplier completed-PO lead time stats (final_delivery_date = MAX(receipt_date))
    sup_lt_rows = conn.execute(
        """
        WITH po_final_delivery AS (
            SELECT
                po.po_id,
                po.supplier_id,
                po.order_date,
                MAX(pr.receipt_date) AS final_delivery_date
            FROM purchase_orders po
            JOIN purchase_receipts pr ON po.po_id = pr.po_id
            WHERE po.status IN ('RECEIVED', 'SHORT_CLOSED')
              AND po.order_date <= ?
              AND pr.receipt_date <= ?
            GROUP BY po.po_id, po.supplier_id, po.order_date
        )
        SELECT
            supplier_id,
            COUNT(*) AS completed_po_count,
            AVG(julianday(final_delivery_date) - julianday(order_date)) AS avg_actual_lead_time
        FROM po_final_delivery
        GROUP BY supplier_id;
        """,
        (end_str, end_str),
    ).fetchall()
    sup_lt_map = {
        int(r["supplier_id"]): {
            "completed_po_count": int(r["completed_po_count"]),
            "avg_actual_lead_time": float(r["avg_actual_lead_time"]),
        }
        for r in sup_lt_rows
    }

    # 2. Remaining open PO quantities split into on-time vs overdue (no fan-out)
    open_po_rows = conn.execute(
        """
        WITH item_receipts AS (
            SELECT
                pri.po_item_id,
                SUM(pri.received_qty) AS received_qty
            FROM purchase_receipt_items pri
            JOIN purchase_receipts pr ON pri.receipt_id = pr.receipt_id
            WHERE pr.receipt_date <= ?
            GROUP BY pri.po_item_id
        ),
        open_items AS (
            SELECT
                po.po_id,
                po.warehouse_id,
                poi.product_id,
                po.expected_delivery_date,
                (poi.ordered_qty - COALESCE(ir.received_qty, 0)) AS remaining_qty
            FROM purchase_orders po
            JOIN purchase_order_items poi ON po.po_id = poi.po_id
            LEFT JOIN item_receipts ir ON poi.po_item_id = ir.po_item_id
            WHERE po.status IN ('OPEN', 'PARTIAL')
              AND po.order_date <= ?
        )
        SELECT
            warehouse_id,
            product_id,
            SUM(CASE WHEN expected_delivery_date >= ? THEN MAX(0, remaining_qty) ELSE 0 END) AS on_time_open_po_units,
            SUM(CASE WHEN expected_delivery_date < ? THEN MAX(0, remaining_qty) ELSE 0 END) AS overdue_open_po_units,
            COUNT(DISTINCT CASE WHEN expected_delivery_date < ? AND remaining_qty > 0 THEN po_id END) AS overdue_po_count
        FROM open_items
        GROUP BY warehouse_id, product_id;
        """,
        (end_str, end_str, end_str, end_str, end_str),
    ).fetchall()
    open_po_map = {
        (int(r["warehouse_id"]), int(r["product_id"])): {
            "on_time_open_po_units": int(r["on_time_open_po_units"]),
            "overdue_open_po_units": int(r["overdue_open_po_units"]),
            "overdue_po_count": int(r["overdue_po_count"]),
        }
        for r in open_po_rows
    }

    # 3. Shipped demand in lookback window + closing snapshot per active (warehouse, product)
    base_rows = conn.execute(
        """
        WITH shipped_demand AS (
            SELECT
                warehouse_id,
                product_id,
                SUM(shipped_qty) AS shipped_units_window
            FROM sales_transactions
            WHERE fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND sale_date BETWEEN ? AND ?
            GROUP BY warehouse_id, product_id
        ),
        snap AS (
            SELECT
                warehouse_id,
                product_id,
                quantity_on_hand,
                quantity_reserved
            FROM inventory_snapshots
            WHERE snapshot_date = ?
        )
        SELECT
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            p.primary_supplier_id,
            sup.supplier_code,
            sup.supplier_name,
            sup.promised_lead_time_days,
            p.unit_cost,
            p.min_order_qty,
            p.reorder_multiple,
            COALESCE(snap.quantity_on_hand, 0) AS on_hand_units,
            COALESCE(snap.quantity_reserved, 0) AS reserved_units,
            COALESCE(sd.shipped_units_window, 0) AS shipped_units_window
        FROM warehouses w
        CROSS JOIN products p
        JOIN suppliers sup ON p.primary_supplier_id = sup.supplier_id
        LEFT JOIN snap ON w.warehouse_id = snap.warehouse_id AND p.product_id = snap.product_id
        LEFT JOIN shipped_demand sd ON w.warehouse_id = sd.warehouse_id AND p.product_id = sd.product_id
        WHERE w.is_active = 1
          AND p.is_active = 1
        ORDER BY w.warehouse_code, p.sku;
        """,
        (start_str, end_str, end_str),
    ).fetchall()

    recommendations: list[dict] = []
    for r in base_rows:
        wid = int(r["warehouse_id"])
        pid = int(r["product_id"])
        sup_id = int(r["primary_supplier_id"])

        shipped_units = int(r["shipped_units_window"])
        avg_daily_demand = shipped_units / float(period_days)

        lt_info = sup_lt_map.get(sup_id)
        promised_lt = int(r["promised_lead_time_days"])
        if lt_info is not None and lt_info["completed_po_count"] >= min_po_history:
            effective_lt = lt_info["avg_actual_lead_time"]
            lt_source = "ACTUAL_PO_HISTORY"
            completed_pos = lt_info["completed_po_count"]
        else:
            effective_lt = float(promised_lt)
            lt_source = "PROMISED_FALLBACK"
            completed_pos = lt_info["completed_po_count"] if lt_info is not None else 0

        on_hand = int(r["on_hand_units"])
        reserved = int(r["reserved_units"])
        available = on_hand - reserved

        po_info = open_po_map.get((wid, pid))
        on_time_open = po_info["on_time_open_po_units"] if po_info else 0
        overdue_open = po_info["overdue_open_po_units"] if po_info else 0
        overdue_po_count = po_info["overdue_po_count"] if po_info else 0
        open_po_units = on_time_open + overdue_open

        inv_pos = on_hand + open_po_units - reserved
        inv_pos_excl_overdue = on_hand + on_time_open - reserved
        has_overdue_po = overdue_po_count > 0

        moq = int(r["min_order_qty"])
        multiple = int(r["reorder_multiple"])

        if avg_daily_demand <= 0.0:
            safety_stock = 0.0
            rop = 0.0
            target_stock = 0.0
            needs_reorder = False
            suggested_qty = 0
            action = "NO_REORDER_ZERO_DEMAND"
        else:
            safety_stock = avg_daily_demand * safety_stock_days
            rop = (avg_daily_demand * effective_lt) + safety_stock
            target_stock = (avg_daily_demand * (effective_lt + target_cover_days)) + safety_stock

            if inv_pos <= rop:
                raw_shortfall = max(0.0, target_stock - inv_pos)
                needed = max(float(moq), raw_shortfall)
                units_mult = math.ceil(round(needed / multiple, 9))
                suggested_qty = int(units_mult * multiple)
                needs_reorder = True

                if available <= 0:
                    action = "REORDER_URGENT_STOCKOUT"
                elif available < safety_stock:
                    action = "REORDER_URGENT_BELOW_SAFETY"
                else:
                    action = "REORDER_STANDARD"
            else:
                needs_reorder = False
                suggested_qty = 0
                if has_overdue_po and inv_pos_excl_overdue <= rop:
                    action = "EXPEDITE_OVERDUE_PO"
                else:
                    action = "OK"

        est_order_cost = round(suggested_qty * float(r["unit_cost"]), 2)
        recommendations.append(
            {
                "as_of_date": end_str,
                "lookback_days": period_days,
                "warehouse_id": wid,
                "warehouse_code": r["warehouse_code"],
                "warehouse_name": r["warehouse_name"],
                "product_id": pid,
                "sku": r["sku"],
                "product_name": r["product_name"],
                "category": r["category"],
                "primary_supplier_id": sup_id,
                "supplier_code": r["supplier_code"],
                "supplier_name": r["supplier_name"],
                "shipped_units_lookback": shipped_units,
                "avg_daily_demand": round(avg_daily_demand, 4),
                "promised_lead_time_days": promised_lt,
                "effective_lead_time_days": round(effective_lt, 2),
                "lead_time_source": lt_source,
                "supplier_completed_po_count": completed_pos,
                "safety_stock_units": round(safety_stock, 2),
                "reorder_point_units": round(rop, 2),
                "target_stock_units": round(target_stock, 2),
                "on_hand_units": on_hand,
                "reserved_units": reserved,
                "available_units": available,
                "on_time_open_po_units": on_time_open,
                "overdue_open_po_units": overdue_open,
                "open_po_units": open_po_units,
                "overdue_po_count": overdue_po_count,
                "has_overdue_po": has_overdue_po,
                "inventory_position_units": inv_pos,
                "inventory_position_excl_overdue_units": inv_pos_excl_overdue,
                "min_order_qty": moq,
                "reorder_multiple": multiple,
                "needs_reorder": needs_reorder,
                "suggested_order_qty": suggested_qty,
                "estimated_order_cost": est_order_cost,
                "recommended_action": action,
            }
        )

    logger.info(
        "Reorder recommendations computed for %s: total=%d, reorder_needed=%d",
        end_str,
        len(recommendations),
        sum(1 for rec in recommendations if rec["needs_reorder"]),
    )
    return recommendations
