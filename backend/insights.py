"""Rule-based analytical business insight generator for StockWise.

Every insight strictly cites verified outputs from src/analytics/ modules.
Insights are deterministic analytical rules — not predictive ML or LLM guesses.
"""

from __future__ import annotations

from typing import Any


def build_business_insights(
    *,
    as_of_date: str,
    lookback_days: int,
    scoped_overview: dict[str, Any],
    wh_rows: list[dict[str, Any]],
    fifo: dict[str, Any],
    dead_stock: list[dict[str, Any]],
    abc: dict[str, Any],
    trends: dict[str, Any],
    reord: dict[str, Any],
    scorecard: list[dict[str, Any]],
    overdue_pos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Generate rule-based, evidence-backed analytical insights for management."""
    insights: list[dict[str, Any]] = []

    # 1. Critical 180+ day inventory ageing exposure
    fifo_buckets = fifo.get("fifo_summary_by_bucket", [])
    total_fifo_val = sum(float(b.get("fifo_value", 0.0)) for b in fifo_buckets)
    critical_bucket = next(
        (b for b in fifo_buckets if "180+" in str(b.get("ageing_bucket", ""))),
        None,
    )
    if critical_bucket and float(critical_bucket.get("fifo_value", 0.0)) > 0:
        crit_val = float(critical_bucket["fifo_value"])
        crit_units = int(critical_bucket["fifo_units"])
        crit_share = round((crit_val / total_fifo_val * 100.0) if total_fifo_val else 0.0, 2)
        insights.append(
            {
                "id": "INS-AGEING-180",
                "title": "Capital Tied in 180+ Day Aged Inventory",
                "category": "Ageing & Capital",
                "severity": "WARNING" if crit_share < 10.0 else "CRITICAL",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "inventory",
                "scope": {"warehouse_code": "ALL", "category": "ALL", "sku": None, "supplier_code": None},
                "observation": (
                    f"Exact FIFO ledger replay identifies {crit_units:,} units valued at "
                    f"{crit_val:,.2f} ({crit_share:.2f}% of total valuation) sitting in the 180+ Days (Critical) bucket as of {as_of_date}."
                ),
                "evidence": f"FIFO 180+ Days: {crit_units:,} units | Valuation: {crit_val:,.2f} ({crit_share:.2f}%)",
                "business_impact": (
                    "Working capital remains locked in aged layers, increasing obsolescence, storage cost, and markdown risk."
                ),
                "recommended_action": (
                    "Review top 180+ day SKU layers in Inventory Intelligence and initiate targeted markdowns or inter-warehouse balancing."
                ),
            }
        )

    # 2. Zero-consumption / potential dead stock concentration
    flagged_dead = [d for d in dead_stock if d.get("potential_dead_stock")]
    dead_val = round(sum(float(d.get("stock_value", 0.0)) for d in flagged_dead), 2)
    zero_abc = next(
        (c for c in abc.get("summary_by_class", []) if c.get("abc_class") == "ZERO_CONSUMPTION"),
        None,
    )
    if flagged_dead or (zero_abc and int(zero_abc.get("sku_count", 0)) > 0):
        zero_skus = int(zero_abc["sku_count"]) if zero_abc else 0
        zero_val = float(zero_abc["closing_inventory_value"]) if zero_abc else dead_val
        top_dead = sorted(flagged_dead, key=lambda x: float(x.get("stock_value", 0.0)), reverse=True)
        top_ref = top_dead[0] if top_dead else None
        insights.append(
            {
                "id": "INS-DEAD-STOCK",
                "title": "High-Value Zero-Movement & Dead-Stock Exposure",
                "category": "Ageing & Capital",
                "severity": "CRITICAL" if dead_val > 500000 else "WARNING",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "inventory",
                "scope": {
                    "warehouse_code": top_ref["warehouse_code"] if top_ref else "ALL",
                    "category": top_ref["category"] if top_ref else "ALL",
                    "sku": top_ref["sku"] if top_ref else None,
                    "supplier_code": None,
                },
                "observation": (
                    f"{len(flagged_dead)} warehouse-SKU pairs ({dead_val:,.2f}) meet dead-stock criteria "
                    f"(zero shipped units in {lookback_days}d & age >= 90d), while {zero_skus} SKUs recorded zero annual consumption ({zero_val:,.2f})."
                ),
                "evidence": (
                    f"Flagged pairs: {len(flagged_dead)} | Dead-stock value: {dead_val:,.2f} | "
                    f"Top item: {top_ref['sku']} ({top_ref['warehouse_code']}: {top_ref['stock_value']:,.2f})"
                    if top_ref
                    else f"ZERO_CONSUMPTION SKUs: {zero_skus} ({zero_val:,.2f})"
                ),
                "business_impact": (
                    "Slow and zero-consumption stock distorts Class C Pareto analysis and reduces cash available for fast-turning Class A replenishment."
                ),
                "recommended_action": (
                    "Quarantine zero-consumption SKUs from automated replenishment and approve liquidation or vendor return negotiations."
                ),
            }
        )

    # 3. Stockout-constrained demand vs genuinely slow SKUs
    trend_items = trends.get("items", [])
    constrained = [t for t in trend_items if t.get("demand_classification") == "STOCKOUT_CONSTRAINED_LOW_SALES"]
    if constrained:
        unmet_units = sum(int(t.get("recent_unfulfilled_units", 0)) for t in constrained)
        top_c = max(constrained, key=lambda x: int(x.get("recent_unfulfilled_units", 0)))
        insights.append(
            {
                "id": "INS-STOCKOUT-DEMAND",
                "title": "Stockout-Constrained Demand Masked as Low Sales",
                "category": "Stockout & Demand",
                "severity": "CRITICAL",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "inventory",
                "scope": {
                    "warehouse_code": top_c["warehouse_code"],
                    "category": top_c["category"],
                    "sku": top_c["sku"],
                    "supplier_code": None,
                },
                "observation": (
                    f"{len(constrained)} warehouse-SKU pairs appear slow by shipped volume but lost {unmet_units:,} "
                    f"unfulfilled units or faced >= 10% zero-available days during the {lookback_days}d window."
                ),
                "evidence": (
                    f"Constrained pairs: {len(constrained)} | Unfulfilled units: {unmet_units:,} | "
                    f"Highest unmet: {top_c['sku']} @ {top_c['warehouse_code']} ({top_c['recent_unfulfilled_units']} units)"
                ),
                "business_impact": (
                    "Using raw shipped sales instead of observed demand understates true demand and perpetuates chronic stockouts."
                ),
                "recommended_action": (
                    "Inspect stockout-constrained items separately from true slow movers and prioritize allocation to affected warehouses."
                ),
            }
        )

    # 4. Warehouse inventory & stockout imbalance
    if wh_rows:
        highest_so = max(wh_rows, key=lambda w: float(w.get("availability_stockout_rate_pct") or 0.0))
        if float(highest_so.get("availability_stockout_rate_pct") or 0.0) > 0:
            insights.append(
                {
                    "id": "INS-WH-IMBALANCE",
                    "title": f"Localized Availability Stockouts Concentrated at {highest_so['warehouse_code']}",
                    "category": "Warehouse Imbalance",
                    "severity": "WARNING",
                    "badge": "Rule-Based Analytical Insight",
                    "target_module": "inventory",
                    "scope": {
                        "warehouse_code": highest_so["warehouse_code"],
                        "category": "ALL",
                        "sku": None,
                        "supplier_code": None,
                    },
                    "observation": (
                        f"{highest_so['warehouse_code']} ({highest_so['warehouse_name']}) shows "
                        f"{highest_so['availability_stockout_rate_pct']:.2f}% availability stockout rate "
                        f"while holding {highest_so['inventory_value']:,.2f} in closing inventory."
                    ),
                    "evidence": (
                        f"Avail Stockout: {highest_so['availability_stockout_rate_pct']:.2f}% | "
                        f"Phys Stockout: {highest_so['physical_stockout_rate_pct']:.2f}% | "
                        f"Reserved: {highest_so['reserved_units']:,}"
                    ),
                    "business_impact": (
                        "Imbalanced regional buffers leave specific fulfillment hubs exposed to lost orders despite adequate network stock."
                    ),
                    "recommended_action": (
                        f"Check zero-available SKUs at {highest_so['warehouse_code']} and evaluate lateral warehouse transfers before new POs."
                    ),
                }
            )

    # 5. Statistical vs fixed 7-day replenishment policy impact
    rsum = reord.get("summary", {})
    rdetail = reord.get("detail", [])
    if rsum:
        cost_diff = float(rsum.get("order_cost_diff", 0.0))
        triggered = int(rsum.get("new_reorders_triggered", 0))
        avoided = int(rsum.get("reorders_avoided", 0))
        urgent_items = [
            r for r in rdetail
            if r.get("adv_action") in ("REORDER_URGENT_STOCKOUT", "REORDER_URGENT_BELOW_SAFETY", "EXPEDITE_OVERDUE_PO")
        ]
        insights.append(
            {
                "id": "INS-REORDER-POLICY",
                "title": "Statistical Z=1.65 Safety Stock Reallocates Replenishment Buffer",
                "category": "Replenishment Policy",
                "severity": "INFO" if not urgent_items else "WARNING",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "replenishment",
                "scope": {"warehouse_code": "ALL", "category": "ALL", "sku": None, "supplier_code": None},
                "observation": (
                    f"Statistical Z=1.65 modeling shifts order suggestions from {rsum.get('mvp_total_order_units', 0):,} units "
                    f"({rsum.get('mvp_total_order_cost', 0.0):,.2f}) under fixed 7d buffers to "
                    f"{rsum.get('adv_total_order_units', 0):,} units ({rsum.get('adv_total_order_cost', 0.0):,.2f}), "
                    f"triggering +{triggered} variability-exposed SKUs and avoiding -{avoided} over-buffered orders."
                ),
                "evidence": (
                    f"Order Cost Delta: {cost_diff:+,.2f} | Higher Stat SS Pairs: {rsum.get('higher_stat_ss_pairs', 0)} | "
                    f"Lower Stat SS Pairs: {rsum.get('lower_stat_ss_pairs', 0)}"
                ),
                "business_impact": (
                    "Lower suggested spend reflects tighter safety buffers on stable demand/lead-time pairs — not automatically realized cash savings until service levels remain verified."
                ),
                "recommended_action": (
                    "Prioritize urgent/expedite items in Replenishment Intelligence and validate Z=1.65 cover thresholds on Class A items."
                ),
            }
        )

    # 6. Supplier delivery risk & insufficient history transparency
    scored = [s for s in scorecard if s.get("composite_score") is not None]
    unscored = [s for s in scorecard if s.get("composite_score") is None]
    if scored:
        lowest = min(scored, key=lambda s: float(s["composite_score"]))
        insights.append(
            {
                "id": "INS-SUPPLIER-RISK",
                "title": f"Lowest-Ranked Active Supplier Reliability: {lowest['supplier_code']} ({lowest['performance_tier']})",
                "category": "Supplier & Procurement",
                "severity": "WARNING" if float(lowest["composite_score"]) < 85.0 else "INFO",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "suppliers",
                "scope": {
                    "warehouse_code": "ALL",
                    "category": "ALL",
                    "sku": None,
                    "supplier_code": lowest["supplier_code"],
                },
                "observation": (
                    f"{lowest['supplier_code']} ({lowest['supplier_name']}) holds the lowest composite score "
                    f"({lowest['composite_score']:.2f}/100) with {lowest['otd_rate_pct']:.2f}% OTD across "
                    f"{lowest['completed_po_count']} completed POs and {len(overdue_pos)} open overdue POs across the network."
                ),
                "evidence": (
                    f"OTD: {lowest['otd_rate_pct']:.2f}% | Fill: {lowest['fill_rate_pct']:.2f}% | "
                    f"Avg Delay: {lowest['avg_delay_days']:.2f}d | Excluded (<3 POs): {', '.join(u['supplier_code'] for u in unscored) or 'None'}"
                ),
                "business_impact": (
                    "Supplier lead-time variance inflates statistical safety stock requirements and elevates expedite pressure on downstream warehouses."
                ),
                "recommended_action": (
                    f"Review delivery delays with {lowest['supplier_code']} and expedite open overdue POs before issuing duplicate replenishment orders."
                ),
            }
        )

    # 7. Demand shifts (Declining vs Growing)
    declining = [t for t in trend_items if t.get("trend_classification") == "DECLINING"]
    growing = [t for t in trend_items if t.get("trend_classification") == "GROWING"]
    if declining or growing:
        insights.append(
            {
                "id": "INS-DEMAND-SHIFTS",
                "title": "90-Day Observed Demand Shifts Across Active Assortment",
                "category": "Demand Shift",
                "severity": "INFO",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "inventory",
                "scope": {"warehouse_code": "ALL", "category": "ALL", "sku": None, "supplier_code": None},
                "observation": (
                    f"Comparing recent {lookback_days}d against the prior {lookback_days}d window reveals "
                    f"{len(declining)} declining warehouse-SKU pairs (<= -20%) and {len(growing)} growing pairs (>= +20%)."
                ),
                "evidence": f"Declining pairs: {len(declining)} | Growing pairs: {len(growing)} | Baseline guard: >=10 prior units",
                "business_impact": (
                    "Failing to adjust reorder targets downward on declining SKUs risks future ageing, while growing SKUs require tighter lead-time watch."
                ),
                "recommended_action": (
                    "Inspect declining Class A/B items and calibrate procurement cadence before stock builds above target cover."
                ),
            }
        )

    # Ensure inventory value KPI card insight summary stays crisp
    if not insights and scoped_overview.get("active_pairs", 0) == 0:
        insights.append(
            {
                "id": "INS-EMPTY-SCOPE",
                "title": "No Matching Inventory Records in Active Scope",
                "category": "Scope Notice",
                "severity": "INFO",
                "badge": "Rule-Based Analytical Insight",
                "target_module": "executive",
                "scope": {"warehouse_code": "ALL", "category": "ALL", "sku": None, "supplier_code": None},
                "observation": "Current warehouse/category filter combination matches zero active records.",
                "evidence": "Active pairs = 0",
                "business_impact": "Cannot compute insights on an empty filter slice.",
                "recommended_action": "Reset global scope filters to restore full company visibility.",
            }
        )

    return insights
