"""Reproducible CLI runner for StockWise Phase 5 Advanced Analytics."""

from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import DATABASE_PATH, DEFAULT_DEMAND_LOOKBACK_DAYS
from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.demand_trends import analyze_demand_trends
from src.analytics.fifo_ageing import compute_fifo_ageing
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.database.connection import get_connection


def run_advanced_analytics_report(
    db_path: Path | str = DATABASE_PATH,
    as_of_date: str | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> str:
    """Execute all Phase 5 advanced analytics modules and return a formatted summary."""
    conn = get_connection(db_path)
    try:
        fifo = compute_fifo_ageing(conn, as_of_date=as_of_date)
        abc = classify_abc_inventory(conn, end_date=as_of_date)
        trends = analyze_demand_trends(conn, as_of_date=as_of_date, window_days=lookback_days)
        scorecard = get_supplier_scorecard(conn, as_of_date=as_of_date)
        comp = compare_reorder_scenarios(conn, as_of_date=as_of_date, lookback_days=lookback_days)
    finally:
        conn.close()

    rec = fifo["reconciliation"]
    csum = comp["summary"]

    lines: list[str] = [
        "========================================================================",
        "STOCKWISE — PHASE 5 ADVANCED ANALYTICS REPORT (SYNTHETIC DATASET)",
        f"As-Of Date: {rec['as_of_date']} | Reorder Lookback: {lookback_days} Days",
        "========================================================================",
        "",
        "1. FIFO BATCH-LEVEL STOCK AGEING & LEDGER RECONCILIATION",
        f"  Reconciled Pairs      : {rec['reconciled_pairs']} (mismatches={rec['mismatch_pairs']})",
        f"  Total FIFO Units      : {rec['total_fifo_units']:,} vs Snapshot={rec['total_snapshot_units']:,} (diff={rec['unit_diff']})",
        f"  Proxy Units by Source : {rec['proxy_source_units']}",
        "  FIFO Buckets vs Approximate Last-Receipt Ageing:",
    ]
    for c in fifo["comparison_vs_approximate"]:
        lines.append(
            f"    - {c['ageing_bucket']}: FIFO={c['fifo_units']:,} ({c['fifo_value']:,.2f}) | "
            f"Approx={c['approx_last_receipt_units']:,} ({c['approx_last_receipt_value']:,.2f}) | "
            f"DiffUnits={c['unit_diff_fifo_minus_approx']:+,}"
        )

    lines.extend(
        [
            "",
            f"2. ABC CLASSIFICATION ({abc['start_date']} to {abc['end_date']}, Total Consumption={abc['total_consumption_value']:,.2f})",
        ]
    )
    for cls in abc["summary_by_class"]:
        lines.append(
            f"    - Class {cls['abc_class']}: SKUs={cls['sku_count']} ({cls['sku_share_pct']}%), "
            f"Consumption={cls['consumption_value']:,.2f} ({cls['consumption_value_share_pct']}%), "
            f"ClosingInv={cls['closing_inventory_value']:,.2f} ({cls['inventory_value_share_pct']}%)"
        )

    lines.extend(
        [
            "",
            f"3. DEMAND TREND & SLOW-MOVING ANALYSIS ({trends['prior_window']} vs {trends['recent_window']})",
            f"  Demand Classes : {trends['demand_classification_counts']}",
            f"  Trend Classes  : {trends['trend_classification_counts']}",
            "",
            "4. SUPPLIER COMPOSITE SCORECARD (50% OTD + 35% Fill Rate + 15% Delay Penalty)",
        ]
    )
    for s in scorecard:
        lines.append(
            f"    - {s['supplier_code']} ({s['supplier_name']}): Score={s['composite_score']} "
            f"[{s['performance_tier']}] | OTD={s['otd_rate_pct']}%, Fill={s['fill_rate_pct']}%, "
            f"DelayScore={s['delay_penalty_score']} (AvgDelay={s['avg_delay_days']}d)"
        )

    lines.extend(
        [
            "",
            "5. REORDER SCENARIO COMPARISON (Phase 4 MVP 7d Buffer vs Phase 5 Statistical Z=1.65)",
            f"  Evaluated Pairs           : {csum['evaluated_pairs']}",
            f"  MVP vs Adv Reorder Count  : {csum['mvp_reorder_count']} vs {csum['adv_reorder_count']} "
            f"(new_triggered={csum['new_reorders_triggered']}, avoided={csum['reorders_avoided']})",
            f"  Total Safety Stock Units  : MVP={csum['mvp_total_safety_stock_units']:,.2f} vs Adv={csum['adv_total_safety_stock_units']:,.2f}",
            f"  Total Suggested Order Qty : MVP={csum['mvp_total_order_units']:,} vs Adv={csum['adv_total_order_units']:,} (diff={csum['order_units_diff']:+,})",
            f"  Total Est. Order Cost     : MVP={csum['mvp_total_order_cost']:,.2f} vs Adv={csum['adv_total_order_cost']:,.2f} (diff={csum['order_cost_diff']:+,.2f})",
            f"  Pairs Adv SS > MVP SS     : {csum['higher_stat_ss_pairs']} | Pairs Adv SS < MVP SS: {csum['lower_stat_ss_pairs']}",
        ]
    )

    changed = [d for d in comp["detail"] if d["mvp_needs_reorder"] != d["adv_needs_reorder"] or d["order_qty_diff"] != 0]
    if changed:
        lines.append("  Sample Differing Recommendations:")
        for d in sorted(changed, key=lambda x: -abs(x["order_cost_diff"]))[:6]:
            lines.append(
                f"    - {d['warehouse_code']} | {d['sku']}: MVP_Qty={d['mvp_suggested_order_qty']}, "
                f"Adv_Qty={d['adv_suggested_order_qty']}, MVP_ROP={d['mvp_rop_units']}, Adv_ROP={d['adv_rop_units']}, "
                f"Reason={d['difference_reason']}"
            )

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run StockWise Phase 5 Advanced Analytics.")
    parser.add_argument("--db", type=str, default=str(DATABASE_PATH), help="Path to SQLite DB")
    parser.add_argument("--as-of", type=str, default=None, help="As-of snapshot date (YYYY-MM-DD)")
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_DEMAND_LOOKBACK_DAYS, help="Lookback window days")
    args = parser.parse_args()

    print(run_advanced_analytics_report(db_path=args.db, as_of_date=args.as_of, lookback_days=args.lookback_days))


if __name__ == "__main__":
    main()
