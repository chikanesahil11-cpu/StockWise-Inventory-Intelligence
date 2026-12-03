"""Phase 5 Module 1: Statistical Safety Stock & Advanced Reorder Engine.

Calculates statistical safety stock using both daily demand variability and
supplier lead-time variability at a configurable cycle service level Z
(default Z = 1.65 for ~95% cycle service level, assuming approximate normality
of lead-time demand):

    SS_stat = Z * sqrt((L_bar * sigma_d^2) + (d_bar^2 * sigma_L^2))
    ROP_adv = (d_bar * L_bar) + SS_stat

Preserves all Phase 4 anti-double-counting, active-reservation, open/overdue-PO,
MOQ, reorder-multiple, and zero-demand rules.
"""

from __future__ import annotations

from datetime import date, timedelta
import math
import sqlite3

from config.settings import (
    DEFAULT_DEMAND_LOOKBACK_DAYS,
    DEFAULT_MVP_SAFETY_STOCK_DAYS,
    DEFAULT_SERVICE_LEVEL_Z,
    DEFAULT_TARGET_COVER_DAYS,
    MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
)
from src.analytics.common import parse_iso_date, resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _sample_std_dev(values: list[float]) -> float:
    """Compute sample standard deviation (ddof=1); returns 0.0 for n < 2."""
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    variance = sum((x - mean) ** 2 for x in values) / (n - 1)
    return math.sqrt(variance)


def generate_advanced_reorder_recommendations(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    target_cover_days: int = DEFAULT_TARGET_COVER_DAYS,
    service_level_z: float = DEFAULT_SERVICE_LEVEL_Z,
    mvp_safety_stock_days: int = DEFAULT_MVP_SAFETY_STOCK_DAYS,
    min_po_history: int = MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
) -> list[dict]:
    """Generate Phase 5 statistical safety stock and reorder recommendations."""
    if lookback_days <= 0:
        raise ValueError("lookback_days must be positive.")
    if target_cover_days < 0 or mvp_safety_stock_days < 0:
        raise ValueError("target_cover_days and mvp_safety_stock_days must be non-negative.")
    if service_level_z < 0:
        raise ValueError("service_level_z must be non-negative.")
    if min_po_history < 1:
        raise ValueError("min_po_history must be >= 1.")

    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=None, end_date=as_of_date, lookback_days=lookback_days
    )
    start_dt = parse_iso_date(start_str)

    # 1. Supplier completed-PO lead times (all individual observations for mean & sample std dev)
    sup_lt_obs_rows = conn.execute(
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
            (julianday(final_delivery_date) - julianday(order_date)) AS actual_lead_time_days
        FROM po_final_delivery
        ORDER BY supplier_id, po_id;
        """,
        (end_str, end_str),
    ).fetchall()

    sup_lt_series: dict[int, list[float]] = {}
    for r in sup_lt_obs_rows:
        sup_lt_series.setdefault(int(r["supplier_id"]), []).append(float(r["actual_lead_time_days"]))

    # 2. Daily shipped demand per (warehouse_id, product_id, sale_date) for exact sigma_d
    daily_sales_rows = conn.execute(
        """
        SELECT
            warehouse_id,
            product_id,
            sale_date,
            SUM(shipped_qty) AS day_shipped_units
        FROM sales_transactions
        WHERE fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
          AND sale_date BETWEEN ? AND ?
        GROUP BY warehouse_id, product_id, sale_date;
        """,
        (start_str, end_str),
    ).fetchall()

    daily_demand_map: dict[tuple[int, int], dict[str, int]] = {}
    for r in daily_sales_rows:
        key = (int(r["warehouse_id"]), int(r["product_id"]))
        daily_demand_map.setdefault(key, {})[str(r["sale_date"])] = int(r["day_shipped_units"])

    all_window_dates = [(start_dt + timedelta(days=i)).isoformat() for i in range(period_days)]

    # 3. Remaining open PO quantities split into on-time vs overdue (no fan-out)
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

    # 4. Active (warehouse, product) master + snapshot on as_of_date
    base_rows = conn.execute(
        """
        WITH snap AS (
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
            COALESCE(snap.quantity_reserved, 0) AS reserved_units
        FROM warehouses w
        CROSS JOIN products p
        JOIN suppliers sup ON p.primary_supplier_id = sup.supplier_id
        LEFT JOIN snap ON w.warehouse_id = snap.warehouse_id AND p.product_id = snap.product_id
        WHERE w.is_active = 1
          AND p.is_active = 1
        ORDER BY w.warehouse_code, p.sku;
        """,
        (end_str,),
    ).fetchall()

    results: list[dict] = []
    for r in base_rows:
        wid = int(r["warehouse_id"])
        pid = int(r["product_id"])
        sup_id = int(r["primary_supplier_id"])

        # Daily demand series including 0-sale days in [start_str, end_str]
        date_qty = daily_demand_map.get((wid, pid), {})
        demand_series = [float(date_qty.get(d_str, 0)) for d_str in all_window_dates]
        shipped_units = int(sum(demand_series))
        avg_daily_demand = shipped_units / float(period_days)
        demand_std_dev = _sample_std_dev(demand_series) if shipped_units > 0 else 0.0

        # Lead time mean & std dev
        promised_lt = int(r["promised_lead_time_days"])
        lt_obs = sup_lt_series.get(sup_id, [])
        completed_pos = len(lt_obs)
        if completed_pos >= min_po_history:
            effective_lt = sum(lt_obs) / completed_pos
            lt_std_dev = _sample_std_dev(lt_obs)
            lt_source = "ACTUAL_PO_HISTORY"
            lt_var_status = "ESTIMATED_FROM_PO_HISTORY"
        else:
            effective_lt = float(promised_lt)
            lt_std_dev = 0.0
            lt_source = "PROMISED_FALLBACK"
            lt_var_status = "INSUFFICIENT_PO_HISTORY_ZERO_SIGMA"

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

        mvp_safety_stock = avg_daily_demand * mvp_safety_stock_days if avg_daily_demand > 0 else 0.0

        if avg_daily_demand <= 0.0:
            stat_safety_stock = 0.0
            rop = 0.0
            target_stock = 0.0
            needs_reorder = False
            suggested_qty = 0
            action = "NO_REORDER_ZERO_DEMAND"
        else:
            combined_var = (effective_lt * (demand_std_dev ** 2)) + ((avg_daily_demand ** 2) * (lt_std_dev ** 2))
            stat_safety_stock = service_level_z * math.sqrt(max(0.0, combined_var))
            rop = (avg_daily_demand * effective_lt) + stat_safety_stock
            target_stock = (avg_daily_demand * (effective_lt + target_cover_days)) + stat_safety_stock

            if inv_pos <= rop:
                raw_shortfall = max(0.0, target_stock - inv_pos)
                needed = max(float(moq), raw_shortfall)
                units_mult = math.ceil(round(needed / multiple, 9))
                suggested_qty = int(units_mult * multiple)
                needs_reorder = True

                if available <= 0:
                    action = "REORDER_URGENT_STOCKOUT"
                elif available < stat_safety_stock:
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
        results.append(
            {
                "as_of_date": end_str,
                "lookback_days": period_days,
                "service_level_z": service_level_z,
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
                "demand_std_dev": round(demand_std_dev, 4),
                "promised_lead_time_days": promised_lt,
                "effective_lead_time_days": round(effective_lt, 2),
                "lead_time_std_dev": round(lt_std_dev, 4),
                "lead_time_source": lt_source,
                "lead_time_variability_status": lt_var_status,
                "supplier_completed_po_count": completed_pos,
                "mvp_safety_stock_units": round(mvp_safety_stock, 2),
                "statistical_safety_stock_units": round(stat_safety_stock, 2),
                "safety_stock_diff_units": round(stat_safety_stock - mvp_safety_stock, 2),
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
        "Advanced statistical reorder recommendations computed for %s (Z=%.2f): total=%d, reorder_needed=%d",
        end_str,
        service_level_z,
        len(results),
        sum(1 for rec in results if rec["needs_reorder"]),
    )
    return results
