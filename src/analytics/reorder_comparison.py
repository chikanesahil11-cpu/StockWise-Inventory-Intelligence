"""Phase 5 Module 6: Reorder Scenario Comparison (MVP Phase 4 vs. Advanced Phase 5).

Compares Phase 4 fixed 7-day buffer recommendations against Phase 5 statistical
safety stock recommendations across suggested quantities, safety stock, ROP,
estimated replenishment cost, and stockout-risk implications.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import (
    DEFAULT_DEMAND_LOOKBACK_DAYS,
    DEFAULT_MVP_SAFETY_STOCK_DAYS,
    DEFAULT_SERVICE_LEVEL_Z,
    DEFAULT_TARGET_COVER_DAYS,
    MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
)
from src.analytics.advanced_reorder import generate_advanced_reorder_recommendations
from src.analytics.reorder_engine import generate_reorder_recommendations
from src.utils.logger import get_logger

logger = get_logger(__name__)


def compare_reorder_scenarios(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    target_cover_days: int = DEFAULT_TARGET_COVER_DAYS,
    mvp_safety_stock_days: int = DEFAULT_MVP_SAFETY_STOCK_DAYS,
    service_level_z: float = DEFAULT_SERVICE_LEVEL_Z,
    min_po_history: int = MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
) -> dict:
    """Compare Phase 4 MVP vs. Phase 5 Advanced reorder recommendations."""
    mvp_rows = generate_reorder_recommendations(
        conn,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        target_cover_days=target_cover_days,
        safety_stock_days=mvp_safety_stock_days,
        min_po_history=min_po_history,
    )
    adv_rows = generate_advanced_reorder_recommendations(
        conn,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        target_cover_days=target_cover_days,
        service_level_z=service_level_z,
        mvp_safety_stock_days=mvp_safety_stock_days,
        min_po_history=min_po_history,
    )

    adv_by_key = {(r["warehouse_id"], r["product_id"]): r for r in adv_rows}
    detail: list[dict] = []

    higher_stat_ss_count = 0
    lower_stat_ss_count = 0
    new_reorders_triggered = 0
    reorders_avoided = 0

    for mvp in mvp_rows:
        key = (mvp["warehouse_id"], mvp["product_id"])
        adv = adv_by_key[key]

        ss_diff = round(adv["statistical_safety_stock_units"] - mvp["safety_stock_units"], 2)
        rop_diff = round(adv["reorder_point_units"] - mvp["reorder_point_units"], 2)
        qty_diff = adv["suggested_order_qty"] - mvp["suggested_order_qty"]
        cost_diff = round(adv["estimated_order_cost"] - mvp["estimated_order_cost"], 2)

        if ss_diff > 0:
            higher_stat_ss_count += 1
        elif ss_diff < 0:
            lower_stat_ss_count += 1

        if not mvp["needs_reorder"] and adv["needs_reorder"]:
            new_reorders_triggered += 1
            reason = "NEW_REORDER_TRIGGERED_BY_VARIABILITY"
            risk_implication = "MVP buffer underestimated variability; Advanced reduces stockout exposure."
        elif mvp["needs_reorder"] and not adv["needs_reorder"]:
            reorders_avoided += 1
            reason = "REORDER_AVOIDED_BY_LOWER_STAT_ROP"
            risk_implication = "Demand/lead-time variability lower than 7d buffer; Advanced reduces overstocking."
        elif mvp["avg_daily_demand"] <= 0:
            reason = "ZERO_DEMAND_SKIPPED"
            risk_implication = "No reorder in either model due to zero shipped demand."
        elif qty_diff > 0:
            reason = "HIGHER_VARIABILITY_INCREASED_ORDER"
            risk_implication = "Higher statistical safety stock increased target cover and order quantity."
        elif qty_diff < 0:
            reason = "LOWER_VARIABILITY_DECREASED_ORDER"
            risk_implication = "Lower statistical safety stock reduced order size while maintaining target Z=1.65."
        elif ss_diff > 0:
            reason = "HIGHER_VARIABILITY_INCREASED_BUFFER_ONLY"
            risk_implication = "ROP increased due to variability, without crossing current inventory position."
        elif ss_diff < 0:
            reason = "LOWER_VARIABILITY_DECREASED_BUFFER_ONLY"
            risk_implication = "ROP decreased due to low variability, without changing order decision."
        else:
            reason = "UNCHANGED"
            risk_implication = "Identical safety stock, ROP, and order decision."

        detail.append(
            {
                "as_of_date": mvp["as_of_date"],
                "warehouse_code": mvp["warehouse_code"],
                "sku": mvp["sku"],
                "category": mvp["category"],
                "avg_daily_demand": adv["avg_daily_demand"],
                "demand_std_dev": adv["demand_std_dev"],
                "effective_lead_time_days": adv["effective_lead_time_days"],
                "lead_time_std_dev": adv["lead_time_std_dev"],
                "inventory_position_units": mvp["inventory_position_units"],
                "mvp_safety_stock_units": mvp["safety_stock_units"],
                "adv_safety_stock_units": adv["statistical_safety_stock_units"],
                "safety_stock_diff_units": ss_diff,
                "mvp_rop_units": mvp["reorder_point_units"],
                "adv_rop_units": adv["reorder_point_units"],
                "rop_diff_units": rop_diff,
                "mvp_needs_reorder": mvp["needs_reorder"],
                "adv_needs_reorder": adv["needs_reorder"],
                "mvp_suggested_order_qty": mvp["suggested_order_qty"],
                "adv_suggested_order_qty": adv["suggested_order_qty"],
                "order_qty_diff": qty_diff,
                "mvp_estimated_order_cost": mvp["estimated_order_cost"],
                "adv_estimated_order_cost": adv["estimated_order_cost"],
                "order_cost_diff": cost_diff,
                "mvp_action": mvp["recommended_action"],
                "adv_action": adv["recommended_action"],
                "difference_reason": reason,
                "risk_implication": risk_implication,
            }
        )

    summary = {
        "as_of_date": mvp_rows[0]["as_of_date"] if mvp_rows else None,
        "evaluated_pairs": len(detail),
        "mvp_reorder_count": sum(1 for r in mvp_rows if r["needs_reorder"]),
        "adv_reorder_count": sum(1 for r in adv_rows if r["needs_reorder"]),
        "mvp_total_order_units": sum(r["suggested_order_qty"] for r in mvp_rows),
        "adv_total_order_units": sum(r["suggested_order_qty"] for r in adv_rows),
        "order_units_diff": sum(r["order_qty_diff"] for r in detail),
        "mvp_total_order_cost": round(sum(r["estimated_order_cost"] for r in mvp_rows), 2),
        "adv_total_order_cost": round(sum(r["estimated_order_cost"] for r in adv_rows), 2),
        "order_cost_diff": round(sum(r["order_cost_diff"] for r in detail), 2),
        "mvp_total_safety_stock_units": round(sum(r["safety_stock_units"] for r in mvp_rows), 2),
        "adv_total_safety_stock_units": round(sum(r["statistical_safety_stock_units"] for r in adv_rows), 2),
        "higher_stat_ss_pairs": higher_stat_ss_count,
        "lower_stat_ss_pairs": lower_stat_ss_count,
        "new_reorders_triggered": new_reorders_triggered,
        "reorders_avoided": reorders_avoided,
    }
    logger.info("Reorder scenario comparison finished: %s", summary)
    return {"summary": summary, "detail": detail}
