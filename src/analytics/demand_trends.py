"""Phase 5 Module 4: Demand Trend & Slow-Moving SKU Analysis.

Compares two consecutive historical windows anchored at ``as_of_date``:
- Recent window: [as_of_date - (window_days - 1), as_of_date]
- Prior window : [as_of_date - (2 * window_days - 1), as_of_date - window_days]

Distinguishes genuinely low demand from temporary stockouts by examining
``unfulfilled_qty`` and ``zero_available_days`` in each window, and guards
against calling directional trends when baseline observations are insufficient.
"""

from __future__ import annotations

from datetime import date, timedelta
import sqlite3

from config.settings import (
    DEFAULT_DECLINE_THRESHOLD_PCT,
    DEFAULT_MIN_TREND_BASELINE_UNITS,
    DEFAULT_SLOW_MOVING_DAILY_THRESHOLD,
    DEFAULT_STOCKOUT_CONSTRAINT_SHARE,
    DEFAULT_TREND_WINDOW_DAYS,
)
from src.analytics.common import parse_iso_date, resolve_as_of_date
from src.utils.logger import get_logger

logger = get_logger(__name__)


def analyze_demand_trends(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    window_days: int = DEFAULT_TREND_WINDOW_DAYS,
    slow_moving_daily_threshold: float = DEFAULT_SLOW_MOVING_DAILY_THRESHOLD,
    decline_threshold_pct: float = DEFAULT_DECLINE_THRESHOLD_PCT,
    min_baseline_units: int = DEFAULT_MIN_TREND_BASELINE_UNITS,
    stockout_constraint_share: float = DEFAULT_STOCKOUT_CONSTRAINT_SHARE,
) -> dict:
    """Analyze zero-demand, slow-moving, stockout-constrained, and declining demand."""
    if window_days <= 0:
        raise ValueError("window_days must be positive.")
    if slow_moving_daily_threshold <= 0:
        raise ValueError("slow_moving_daily_threshold must be positive.")
    if decline_threshold_pct >= 0:
        raise ValueError("decline_threshold_pct must be negative (e.g. -20.0).")
    if min_baseline_units < 1:
        raise ValueError("min_baseline_units must be >= 1.")

    end_str = resolve_as_of_date(conn, as_of_date)
    end_dt = parse_iso_date(end_str)

    recent_start_dt = end_dt - timedelta(days=window_days - 1)
    prior_end_dt = recent_start_dt - timedelta(days=1)
    prior_start_dt = prior_end_dt - timedelta(days=window_days - 1)

    recent_start = recent_start_dt.isoformat()
    prior_end = prior_end_dt.isoformat()
    prior_start = prior_start_dt.isoformat()

    rows = conn.execute(
        """
        WITH sales_agg AS (
            SELECT
                st.warehouse_id,
                st.product_id,
                SUM(CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED') THEN st.shipped_qty ELSE 0 END) AS prior_shipped,
                SUM(CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT') THEN st.unfulfilled_qty ELSE 0 END) AS prior_unfulfilled,
                COUNT(DISTINCT CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT') THEN st.sale_date END) AS prior_active_days,
                SUM(CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED') THEN st.shipped_qty ELSE 0 END) AS recent_shipped,
                SUM(CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT') THEN st.unfulfilled_qty ELSE 0 END) AS recent_unfulfilled,
                COUNT(DISTINCT CASE WHEN st.sale_date BETWEEN ? AND ? AND st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT') THEN st.sale_date END) AS recent_active_days
            FROM sales_transactions st
            WHERE st.sale_date BETWEEN ? AND ?
            GROUP BY st.warehouse_id, st.product_id
        ),
        snap_agg AS (
            SELECT
                s.warehouse_id,
                s.product_id,
                SUM(CASE WHEN s.snapshot_date BETWEEN ? AND ? THEN 1 ELSE 0 END) AS prior_snap_days,
                SUM(CASE WHEN s.snapshot_date BETWEEN ? AND ? AND (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS prior_zero_avail_days,
                SUM(CASE WHEN s.snapshot_date BETWEEN ? AND ? THEN 1 ELSE 0 END) AS recent_snap_days,
                SUM(CASE WHEN s.snapshot_date BETWEEN ? AND ? AND (s.quantity_on_hand - s.quantity_reserved) = 0 THEN 1 ELSE 0 END) AS recent_zero_avail_days,
                MAX(CASE WHEN s.snapshot_date = ? THEN s.quantity_on_hand ELSE 0 END) AS closing_on_hand_units,
                MAX(CASE WHEN s.snapshot_date = ? THEN ROUND(s.stock_value, 2) ELSE 0.0 END) AS closing_stock_value
            FROM inventory_snapshots s
            WHERE s.snapshot_date BETWEEN ? AND ?
            GROUP BY s.warehouse_id, s.product_id
        )
        SELECT
            w.warehouse_id,
            w.warehouse_code,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            COALESCE(sa.prior_shipped, 0) AS prior_shipped,
            COALESCE(sa.prior_unfulfilled, 0) AS prior_unfulfilled,
            COALESCE(sa.prior_active_days, 0) AS prior_active_days,
            COALESCE(sa.recent_shipped, 0) AS recent_shipped,
            COALESCE(sa.recent_unfulfilled, 0) AS recent_unfulfilled,
            COALESCE(sa.recent_active_days, 0) AS recent_active_days,
            COALESCE(sn.prior_snap_days, 0) AS prior_snap_days,
            COALESCE(sn.prior_zero_avail_days, 0) AS prior_zero_avail_days,
            COALESCE(sn.recent_snap_days, 0) AS recent_snap_days,
            COALESCE(sn.recent_zero_avail_days, 0) AS recent_zero_avail_days,
            COALESCE(sn.closing_on_hand_units, 0) AS closing_on_hand_units,
            COALESCE(sn.closing_stock_value, 0.0) AS closing_stock_value
        FROM warehouses w
        CROSS JOIN products p
        LEFT JOIN sales_agg sa ON w.warehouse_id = sa.warehouse_id AND p.product_id = sa.product_id
        LEFT JOIN snap_agg sn ON w.warehouse_id = sn.warehouse_id AND p.product_id = sn.product_id
        WHERE w.is_active = 1
          AND p.is_active = 1
        ORDER BY w.warehouse_code, p.sku;
        """,
        (
            prior_start, prior_end,
            prior_start, prior_end,
            prior_start, prior_end,
            recent_start, end_str,
            recent_start, end_str,
            recent_start, end_str,
            prior_start, end_str,
            prior_start, prior_end,
            prior_start, prior_end,
            recent_start, end_str,
            recent_start, end_str,
            end_str,
            end_str,
            prior_start, end_str,
        ),
    ).fetchall()

    items: list[dict] = []
    counts: dict[str, int] = {
        "ZERO_DEMAND": 0,
        "STOCKOUT_CONSTRAINED_LOW_SALES": 0,
        "SLOW_MOVING": 0,
        "NORMAL_OR_FAST": 0,
    }
    trend_counts: dict[str, int] = {
        "DECLINING": 0,
        "STABLE": 0,
        "GROWING": 0,
        "INSUFFICIENT_OBSERVATIONS": 0,
    }

    for r in rows:
        prior_shipped = int(r["prior_shipped"])
        prior_unf = int(r["prior_unfulfilled"])
        prior_obs = prior_shipped + prior_unf

        recent_shipped = int(r["recent_shipped"])
        recent_unf = int(r["recent_unfulfilled"])
        recent_obs = recent_shipped + recent_unf

        recent_snap_days = int(r["recent_snap_days"])
        recent_zero_days = int(r["recent_zero_avail_days"])
        recent_in_stock_days = max(0, recent_snap_days - recent_zero_days)
        stockout_share = (recent_zero_days / recent_snap_days) if recent_snap_days > 0 else 0.0

        recent_daily_shipped = recent_shipped / float(window_days)
        recent_daily_observed = recent_obs / float(window_days)
        prior_daily_observed = prior_obs / float(window_days)
        in_stock_daily_shipped = (
            round(recent_shipped / float(recent_in_stock_days), 4)
            if recent_in_stock_days > 0
            else None
        )

        is_stockout_constrained = recent_unf > 0 or stockout_share >= stockout_constraint_share

        if recent_obs == 0 and is_stockout_constrained:
            demand_class = "STOCKOUT_CONSTRAINED_LOW_SALES"
        elif recent_obs == 0:
            demand_class = "ZERO_DEMAND"
        elif recent_daily_shipped < slow_moving_daily_threshold and is_stockout_constrained:
            demand_class = "STOCKOUT_CONSTRAINED_LOW_SALES"
        elif recent_daily_observed < slow_moving_daily_threshold:
            demand_class = "SLOW_MOVING"
        else:
            demand_class = "NORMAL_OR_FAST"

        counts[demand_class] += 1

        # Observed period-over-period change (guarded against small-sample noise)
        prior_snap_days = int(r["prior_snap_days"])
        has_sufficient_obs = (
            prior_obs >= min_baseline_units
            and int(r["prior_active_days"]) >= 3
            and prior_snap_days > 0
            and recent_snap_days > 0
        )
        if not has_sufficient_obs or prior_daily_observed <= 0.0:
            pct_change: float | None = None
            trend_class = "INSUFFICIENT_OBSERVATIONS"
        else:
            pct_change = round(((recent_daily_observed - prior_daily_observed) / prior_daily_observed) * 100.0, 2)
            if pct_change <= decline_threshold_pct:
                trend_class = "DECLINING"
            elif pct_change >= abs(decline_threshold_pct):
                trend_class = "GROWING"
            else:
                trend_class = "STABLE"

        trend_counts[trend_class] += 1

        items.append(
            {
                "warehouse_code": r["warehouse_code"],
                "sku": r["sku"],
                "product_name": r["product_name"],
                "category": r["category"],
                "prior_window": f"{prior_start}..{prior_end}",
                "recent_window": f"{recent_start}..{end_str}",
                "prior_shipped_units": prior_shipped,
                "prior_unfulfilled_units": prior_unf,
                "prior_observed_demand_units": prior_obs,
                "recent_shipped_units": recent_shipped,
                "recent_unfulfilled_units": recent_unf,
                "recent_observed_demand_units": recent_obs,
                "recent_avg_daily_shipped": round(recent_daily_shipped, 4),
                "recent_avg_daily_observed": round(recent_daily_observed, 4),
                "recent_zero_available_days": recent_zero_days,
                "recent_in_stock_days": recent_in_stock_days,
                "in_stock_daily_shipped_rate": in_stock_daily_shipped,
                "stockout_constrained": is_stockout_constrained,
                "demand_classification": demand_class,
                "observed_demand_change_pct": pct_change,
                "trend_classification": trend_class,
                "closing_on_hand_units": int(r["closing_on_hand_units"]),
                "closing_stock_value": float(r["closing_stock_value"]),
            }
        )

    logger.info(
        "Demand trends computed (%s..%s vs %s..%s): %s | trends=%s",
        prior_start,
        prior_end,
        recent_start,
        end_str,
        counts,
        trend_counts,
    )
    return {
        "as_of_date": end_str,
        "window_days": window_days,
        "prior_window": f"{prior_start}..{prior_end}",
        "recent_window": f"{recent_start}..{end_str}",
        "methodology_note": (
            "Period-over-period comparison on observed demand (shipped + unfulfilled); "
            "flags descriptive changes only when baseline observations meet minimum thresholds "
            "and is not a statistical significance test or ML forecast."
        ),
        "demand_classification_counts": counts,
        "trend_classification_counts": trend_counts,
        "items": items,
    }
