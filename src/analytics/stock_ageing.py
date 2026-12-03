"""Module 2: Approximate Stock Ageing Analytics (MVP).

IMPORTANT LIMITATION:
This MVP module computes stock age using ``last_receipt_date`` from
``inventory_snapshots`` (``as_of_date - last_receipt_date``). This is an
APPROXIMATION, not batch-level FIFO ageing: when a new PO receipt arrives while
older units remain on hand, ``last_receipt_date`` resets to the newest receipt
date and understates the true age of older residual units.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import AGEING_BUCKETS, DEFAULT_DEMAND_LOOKBACK_DAYS
from src.analytics.common import parse_iso_date, resolve_as_of_date, resolve_period_window
from src.utils.logger import get_logger

logger = get_logger(__name__)

AGEING_METHODOLOGY = "APPROXIMATE_LAST_RECEIPT"
AGEING_LIMITATION_NOTE = (
    "Approximate ageing based on last_receipt_date only; new receipts reset the "
    "age clock for any older residual stock and do not represent exact FIFO batch age."
)
UNKNOWN_AGE_BUCKET = "Unknown (No Receipt Date)"


def classify_ageing_bucket(
    age_days: int | None,
    ageing_buckets: list[tuple[int, int | None, str]] = AGEING_BUCKETS,
) -> str:
    """Map ``days_since_last_receipt`` to a configured ageing bucket label."""
    if age_days is None or age_days < 0:
        return UNKNOWN_AGE_BUCKET
    for min_d, max_d, label in ageing_buckets:
        if max_d is None and age_days >= min_d:
            return label
        if max_d is not None and min_d <= age_days <= max_d:
            return label
    return UNKNOWN_AGE_BUCKET


def get_stock_ageing_detail(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    dead_stock_age_days: int = 90,
    ageing_buckets: list[tuple[int, int | None, str]] = AGEING_BUCKETS,
) -> list[dict]:
    """Return approximate stock ageing and zero-demand dead-stock flags per warehouse-SKU.

    Includes all active (warehouse, product) pairs with ``quantity_on_hand > 0``
    on ``as_of_date``.
    """
    if dead_stock_age_days < 0:
        raise ValueError("dead_stock_age_days must be non-negative.")

    start_str, end_str, period_days = resolve_period_window(
        conn, start_date=None, end_date=as_of_date, lookback_days=lookback_days
    )
    end_dt = parse_iso_date(end_str)

    rows = conn.execute(
        """
        WITH shipped_window AS (
            SELECT
                warehouse_id,
                product_id,
                SUM(shipped_qty) AS shipped_units_lookback
            FROM sales_transactions
            WHERE fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
              AND sale_date BETWEEN ? AND ?
            GROUP BY warehouse_id, product_id
        )
        SELECT
            s.snapshot_date AS as_of_date,
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            s.quantity_on_hand AS on_hand_units,
            ROUND(s.stock_value, 2) AS stock_value,
            s.last_receipt_date,
            s.last_sale_date,
            COALESCE(sw.shipped_units_lookback, 0) AS shipped_units_lookback
        FROM inventory_snapshots s
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN products p ON s.product_id = p.product_id
        LEFT JOIN shipped_window sw
            ON s.warehouse_id = sw.warehouse_id AND s.product_id = sw.product_id
        WHERE s.snapshot_date = ?
          AND w.is_active = 1
          AND p.is_active = 1
          AND s.quantity_on_hand > 0
        ORDER BY w.warehouse_code, p.sku;
        """,
        (start_str, end_str, end_str),
    ).fetchall()

    results: list[dict] = []
    for r in rows:
        last_rcp = r["last_receipt_date"]
        if last_rcp is not None:
            rcp_dt = parse_iso_date(last_rcp)
            age_days: int | None = (end_dt - rcp_dt).days if rcp_dt <= end_dt else None
        else:
            age_days = None

        last_sale = r["last_sale_date"]
        if last_sale is not None:
            sale_dt = parse_iso_date(last_sale)
            days_since_sale: int | None = (end_dt - sale_dt).days if sale_dt <= end_dt else None
        else:
            days_since_sale = None

        bucket = classify_ageing_bucket(age_days, ageing_buckets)
        shipped_units = int(r["shipped_units_lookback"])
        is_zero_demand = shipped_units == 0
        is_dead_stock_candidate = is_zero_demand and (
            age_days is None or age_days >= dead_stock_age_days
        )

        results.append(
            {
                "as_of_date": end_str,
                "lookback_days": period_days,
                "warehouse_id": r["warehouse_id"],
                "warehouse_code": r["warehouse_code"],
                "warehouse_name": r["warehouse_name"],
                "product_id": r["product_id"],
                "sku": r["sku"],
                "product_name": r["product_name"],
                "category": r["category"],
                "on_hand_units": int(r["on_hand_units"]),
                "stock_value": float(r["stock_value"]),
                "last_receipt_date": last_rcp,
                "days_since_last_receipt": age_days,
                "ageing_bucket_approx": bucket,
                "last_sale_date": last_sale,
                "days_since_last_sale": days_since_sale,
                "shipped_units_lookback": shipped_units,
                "is_zero_demand_in_window": is_zero_demand,
                "potential_dead_stock": is_dead_stock_candidate,
                "methodology": AGEING_METHODOLOGY,
                "limitation_note": AGEING_LIMITATION_NOTE,
            }
        )

    logger.info("Approximate stock ageing computed for %s: positive pairs=%d", end_str, len(results))
    return results


def get_stock_ageing_summary_by_bucket(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    dead_stock_age_days: int = 90,
    ageing_buckets: list[tuple[int, int | None, str]] = AGEING_BUCKETS,
) -> list[dict]:
    """Aggregate approximate stock ageing units and values by bucket."""
    detail = get_stock_ageing_detail(
        conn,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        dead_stock_age_days=dead_stock_age_days,
        ageing_buckets=ageing_buckets,
    )
    total_value = sum(row["stock_value"] for row in detail)

    ordered_labels = [label for _, _, label in ageing_buckets] + [UNKNOWN_AGE_BUCKET]
    agg: dict[str, dict] = {
        lbl: {
            "ageing_bucket_approx": lbl,
            "warehouse_sku_pairs": 0,
            "on_hand_units": 0,
            "stock_value": 0.0,
            "zero_demand_pairs": 0,
            "potential_dead_stock_pairs": 0,
            "potential_dead_stock_value": 0.0,
        }
        for lbl in ordered_labels
    }

    for row in detail:
        bucket = row["ageing_bucket_approx"]
        entry = agg[bucket]
        entry["warehouse_sku_pairs"] += 1
        entry["on_hand_units"] += row["on_hand_units"]
        entry["stock_value"] += row["stock_value"]
        if row["is_zero_demand_in_window"]:
            entry["zero_demand_pairs"] += 1
        if row["potential_dead_stock"]:
            entry["potential_dead_stock_pairs"] += 1
            entry["potential_dead_stock_value"] += row["stock_value"]

    target_date = resolve_as_of_date(conn, as_of_date)
    summary: list[dict] = []
    for lbl in ordered_labels:
        entry = agg[lbl]
        val = round(entry["stock_value"], 2)
        dead_val = round(entry["potential_dead_stock_value"], 2)
        share_pct = round(val * 100.0 / total_value, 2) if total_value > 0 else None
        summary.append(
            {
                "as_of_date": target_date,
                "ageing_bucket_approx": lbl,
                "warehouse_sku_pairs": entry["warehouse_sku_pairs"],
                "on_hand_units": entry["on_hand_units"],
                "stock_value": val,
                "share_of_stock_value_pct": share_pct,
                "zero_demand_pairs": entry["zero_demand_pairs"],
                "potential_dead_stock_pairs": entry["potential_dead_stock_pairs"],
                "potential_dead_stock_value": dead_val,
                "methodology": AGEING_METHODOLOGY,
                "limitation_note": AGEING_LIMITATION_NOTE,
            }
        )
    return summary


def get_potential_dead_stock(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    dead_stock_age_days: int = 90,
    ageing_buckets: list[tuple[int, int | None, str]] = AGEING_BUCKETS,
) -> list[dict]:
    """Return warehouse-SKU rows flagged as potential dead stock."""
    detail = get_stock_ageing_detail(
        conn,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        dead_stock_age_days=dead_stock_age_days,
        ageing_buckets=ageing_buckets,
    )
    dead = [row for row in detail if row["potential_dead_stock"]]
    dead.sort(key=lambda x: (-x["stock_value"], x["warehouse_code"], x["sku"]))
    return dead
