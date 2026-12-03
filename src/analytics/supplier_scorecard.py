"""Phase 5 Module 5: Supplier Composite Scorecard.

Uses the approved Phase 1 composite scoring formula and weights:
- On-Time Delivery Rate (OTD %): 50%
- Order Fill Rate (%): 35%
- Delay Penalty Score: 15%, defined as MAX(0, 100 - 5 * avg_delay_days)

Suppliers with insufficient PO history (< min_completed_pos) return None for
composite_score and 'INSUFFICIENT_HISTORY' tier rather than misleading scores.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME, SUPPLIER_SCORE_WEIGHTS
from src.analytics.supplier_performance import get_supplier_performance
from src.utils.logger import get_logger

logger = get_logger(__name__)


def get_supplier_scorecard(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    start_date: str | date | None = None,
    min_completed_pos: int = MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME,
    weights: dict[str, float] = SUPPLIER_SCORE_WEIGHTS,
) -> list[dict]:
    """Return weighted composite supplier scorecard rows for active suppliers."""
    weight_sum = round(weights["otd"] + weights["fill_rate"] + weights["delay_penalty"], 6)
    if abs(weight_sum - 1.0) > 1e-6:
        raise ValueError(f"Supplier score weights must sum to 1.0, got {weight_sum}.")

    base_rows = get_supplier_performance(
        conn,
        as_of_date=as_of_date,
        start_date=start_date,
        min_completed_pos=min_completed_pos,
    )

    scorecard: list[dict] = []
    for row in base_rows:
        otd = row["otd_rate_pct"]
        fill = row["fill_rate_pct"]
        avg_delay = row["avg_delay_days"]

        if otd is None or fill is None or avg_delay is None:
            delay_score: float | None = None
            composite: float | None = None
            tier = "INSUFFICIENT_HISTORY"
        else:
            delay_score = round(max(0.0, 100.0 - 5.0 * float(avg_delay)), 2)
            composite = round(
                weights["otd"] * float(otd)
                + weights["fill_rate"] * float(fill)
                + weights["delay_penalty"] * delay_score,
                2,
            )
            if composite >= 90.0:
                tier = "EXCELLENT"
            elif composite >= 80.0:
                tier = "GOOD"
            elif composite >= 70.0:
                tier = "WATCHLIST"
            else:
                tier = "HIGH_RISK"

        scorecard.append(
            {
                **row,
                "delay_penalty_score": delay_score,
                "composite_score": composite,
                "performance_tier": tier,
                "weights_used": dict(weights),
            }
        )

    scorecard.sort(key=lambda x: (x["composite_score"] is None, -(x["composite_score"] or 0.0), x["supplier_code"]))
    logger.info("Supplier composite scorecard computed: suppliers=%d", len(scorecard))
    return scorecard
