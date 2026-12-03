"""Reproducible CLI runner for StockWise Phase 4 Core MVP Analytics."""

from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import DATABASE_PATH, DEFAULT_DEMAND_LOOKBACK_DAYS
from src.analytics.inventory_overview import (
    get_inventory_by_category,
    get_inventory_by_warehouse,
    get_inventory_overview_summary,
)
from src.analytics.inventory_turnover import (
    get_company_turnover,
    get_turnover_by_category,
    get_turnover_by_warehouse,
)
from src.analytics.reorder_engine import generate_reorder_recommendations
from src.analytics.stock_ageing import (
    AGEING_LIMITATION_NOTE,
    get_potential_dead_stock,
    get_stock_ageing_summary_by_bucket,
)
from src.analytics.supplier_performance import get_supplier_performance
from src.analytics.warehouse_performance import get_warehouse_performance
from src.database.connection import get_connection


def run_mvp_analytics_report(
    db_path: Path | str = DATABASE_PATH,
    as_of_date: str | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> str:
    """Run all 6 core MVP analytics modules and return a formatted text report."""
    conn = get_connection(db_path)
    try:
        overview = get_inventory_overview_summary(conn, as_of_date=as_of_date)
        wh_overview = get_inventory_by_warehouse(conn, as_of_date=as_of_date)
        cat_overview = get_inventory_by_category(conn, as_of_date=as_of_date)
        ageing_buckets = get_stock_ageing_summary_by_bucket(
            conn, as_of_date=as_of_date, lookback_days=lookback_days
        )
        dead_stock = get_potential_dead_stock(
            conn, as_of_date=as_of_date, lookback_days=lookback_days
        )
        company_turn = get_company_turnover(
            conn, end_date=as_of_date, lookback_days=lookback_days
        )
        wh_turn = get_turnover_by_warehouse(
            conn, end_date=as_of_date, lookback_days=lookback_days
        )
        cat_turn = get_turnover_by_category(
            conn, end_date=as_of_date, lookback_days=lookback_days
        )
        reorders = generate_reorder_recommendations(
            conn, as_of_date=as_of_date, lookback_days=lookback_days
        )
        suppliers = get_supplier_performance(conn, as_of_date=as_of_date)
        warehouses = get_warehouse_performance(
            conn, end_date=as_of_date, lookback_days=lookback_days
        )
    finally:
        conn.close()

    reorder_needed = [r for r in reorders if r["needs_reorder"]]
    expedite_overdue = [r for r in reorders if r["recommended_action"] == "EXPEDITE_OVERDUE_PO"]
    zero_demand_recs = [r for r in reorders if r["recommended_action"] == "NO_REORDER_ZERO_DEMAND"]

    lines: list[str] = [
        "========================================================================",
        "STOCKWISE — PHASE 4 CORE MVP ANALYTICS REPORT (SYNTHETIC DATASET)",
        f"As-Of Date: {overview.as_of_date} | Lookback Window: {lookback_days} Days",
        "========================================================================",
        "",
        "1. INVENTORY OVERVIEW (Company Totals)",
        f"  Active (Warehouse, SKU) Pairs : {overview.active_warehouse_sku_pairs}",
        f"  On-Hand Units                 : {overview.total_on_hand_units:,}",
        f"  Reserved Units                : {overview.total_reserved_units:,}",
        f"  Available-to-Sell Units       : {overview.total_available_units:,}",
        f"  Remaining Open PO Units       : {overview.total_open_po_units:,}",
        f"  Inventory Position Units      : {overview.total_inventory_position_units:,}",
        f"  Total Inventory Value         : {overview.total_inventory_value:,.2f}",
        f"  Zero-Available Pairs          : {overview.zero_available_pairs} (Availability Stockout: {overview.availability_stockout_rate_pct}%)",
        f"  Zero-On-Hand Pairs            : {overview.zero_on_hand_pairs} (Physical Stockout: {overview.physical_stockout_rate_pct}%)",
        "",
        "  By Warehouse:",
    ]
    for w in wh_overview:
        lines.append(
            f"    - {w['warehouse_code']}: OnHand={w['on_hand_units']:,}, Reserved={w['reserved_units']}, "
            f"Avail={w['available_units']:,}, OpenPO={w['open_po_units']:,}, "
            f"InvPos={w['inventory_position_units']:,}, Value={w['inventory_value']:,.2f}"
        )
    lines.append("  By Category:")
    for c in cat_overview:
        lines.append(
            f"    - {c['category']}: SKUs={c['sku_count']}, OnHand={c['on_hand_units']:,}, "
            f"InvPos={c['inventory_position_units']:,}, Value={c['inventory_value']:,.2f}"
        )

    lines.extend(
        [
            "",
            "2. APPROXIMATE STOCK AGEING (Last-Receipt-Date Method)",
            f"  Note: {AGEING_LIMITATION_NOTE}",
        ]
    )
    for b in ageing_buckets:
        lines.append(
            f"    - {b['ageing_bucket_approx']}: Pairs={b['warehouse_sku_pairs']}, "
            f"Units={b['on_hand_units']:,}, Value={b['stock_value']:,.2f} "
            f"({b['share_of_stock_value_pct']}%), DeadStockPairs={b['potential_dead_stock_pairs']}"
        )
    dead_val = round(sum(d["stock_value"] for d in dead_stock), 2)
    lines.append(
        f"  Potential Dead Stock (>=90d & 0 shipped in {lookback_days}d): "
        f"{len(dead_stock)} pairs, Value={dead_val:,.2f}"
    )

    lines.extend(
        [
            "",
            f"3. INVENTORY TURNOVER ({company_turn['start_date']} to {company_turn['end_date']}, {company_turn['period_days']}d)",
            f"  Company COGS={company_turn['cogs']:,.2f}, AvgInv={company_turn['avg_inventory_value']:,.2f}, "
            f"PeriodITR={company_turn['period_turnover']}, AnnualizedITR={company_turn['annualized_turnover']}, "
            f"DIO={company_turn['dio_days']} days",
            "  By Warehouse:",
        ]
    )
    for w in wh_turn:
        lines.append(
            f"    - {w['warehouse_code']}: COGS={w['cogs']:,.2f}, AvgInv={w['avg_inventory_value']:,.2f}, "
            f"AnnualITR={w['annualized_turnover']}, DIO={w['dio_days']}d"
        )
    lines.append("  By Category:")
    for c in cat_turn:
        lines.append(
            f"    - {c['category']}: COGS={c['cogs']:,.2f}, AvgInv={c['avg_inventory_value']:,.2f}, "
            f"AnnualITR={c['annualized_turnover']}, DIO={c['dio_days']}d"
        )

    total_order_units = sum(r["suggested_order_qty"] for r in reorder_needed)
    total_order_cost = round(sum(r["estimated_order_cost"] for r in reorder_needed), 2)
    lines.extend(
        [
            "",
            "4. BASIC REORDER ENGINE (90d Demand, 7d Safety Buffer, 30d Target Cover)",
            f"  Evaluated Pairs               : {len(reorders)}",
            f"  Pairs Needing Reorder         : {len(reorder_needed)}",
            f"  Total Suggested Order Units   : {total_order_units:,}",
            f"  Total Estimated Order Cost    : {total_order_cost:,.2f}",
            f"  Expedite Overdue PO Alerts    : {len(expedite_overdue)}",
            f"  Zero-Demand Skipped Pairs     : {len(zero_demand_recs)}",
            "  Top 5 Reorder Recommendations (by estimated order cost):",
        ]
    )
    for r in sorted(reorder_needed, key=lambda x: (-x["estimated_order_cost"], x["warehouse_code"], x["sku"]))[:5]:
        lines.append(
            f"    - {r['warehouse_code']} | {r['sku']}: ADD={r['avg_daily_demand']}/d, "
            f"ROP={r['reorder_point_units']}, InvPos={r['inventory_position_units']}, "
            f"OrderQty={r['suggested_order_qty']}, Cost={r['estimated_order_cost']:,.2f}, "
            f"Action={r['recommended_action']}"
        )

    lines.extend(["", "5. SUPPLIER PERFORMANCE (Completed PO Final Delivery Date OTD & Fill Rate)"])
    for s in suppliers:
        lines.append(
            f"    - {s['supplier_code']} ({s['supplier_name']}): "
            f"Completed={s['completed_po_count']}, Open={s['active_open_po_count']} (Overdue={s['overdue_open_po_count']}), "
            f"OTD={s['otd_rate_pct']}% [{s['otd_history_status']}], "
            f"Fill={s['fill_rate_pct']}% [{s['fill_history_status']}], "
            f"AvgDelay={s['avg_delay_days']}d"
        )

    lines.extend(["", f"6. WAREHOUSE PERFORMANCE ({lookback_days}d Window)"])
    for w in warehouses:
        lines.append(
            f"    - {w['warehouse_code']}: Value={w['closing_inventory_value']:,.2f}, "
            f"ShippedUnits={w['shipped_units']:,}, UnfulfilledUnits={w['unfulfilled_units']:,}, "
            f"UnitFillRate={w['unit_fill_rate_pct']}%, "
            f"AvailStockout={w['availability_stockout_rate_pct']}% (Phys={w['physical_stockout_rate_pct']}%), "
            f"PeriodAvailStockout={w['period_availability_stockout_rate_pct']}% (Phys={w['period_physical_stockout_rate_pct']}%)"
        )

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run StockWise Phase 4 Core MVP Analytics.")
    parser.add_argument("--db", type=str, default=str(DATABASE_PATH), help="Path to SQLite DB")
    parser.add_argument("--as-of", type=str, default=None, help="As-of snapshot date (YYYY-MM-DD)")
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_DEMAND_LOOKBACK_DAYS, help="Lookback window days")
    args = parser.parse_args()

    print(run_mvp_analytics_report(db_path=args.db, as_of_date=args.as_of, lookback_days=args.lookback_days))


if __name__ == "__main__":
    main()
