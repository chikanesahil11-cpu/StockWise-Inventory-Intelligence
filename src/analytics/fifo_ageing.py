"""Phase 5 Module 2: FIFO Batch-Level Stock Ageing.

Replays ``stock_movements`` chronologically (up to ``as_of_date``) to construct
FIFO inventory layers per (warehouse_id, product_id) and reconciles remaining
layer quantities against closing ledger/snapshot balances.

Layer attribution transparency:
- ``OPENING_BALANCE`` and ``PO_RECEIPT`` establish true batch/opening dates.
- ``TRANSFER_OUT`` -> ``TRANSFER_IN`` preserves original layer dates when paired
  by (reference_id, product_id); unpaired ``TRANSFER_IN`` falls back to
  ``movement_date`` as a proxy.
- ``RETURN_RESTOCKABLE``, positive ``ADJUSTMENT``, and positive ``REVERSAL``
  movements cannot be reliably traced to an original supplier batch in the
  current schema; they are assigned ``movement_date`` as a proxy and tracked
  explicitly under proxy/unattributed breakdown fields.
- Negative ``REVERSAL`` movements first cancel their exact ``reverses_movement_id``
  layer if still on hand, falling back to FIFO consumption for any remainder.
"""

from __future__ import annotations

from datetime import date
import sqlite3

from config.settings import AGEING_BUCKETS
from src.analytics.common import parse_iso_date, resolve_as_of_date
from src.analytics.stock_ageing import (
    UNKNOWN_AGE_BUCKET,
    classify_ageing_bucket,
    get_stock_ageing_summary_by_bucket,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

PROXY_SOURCE_TYPES = frozenset(
    {
        "RETURN_RESTOCKABLE_PROXY",
        "ADJUSTMENT_IN_PROXY",
        "REVERSAL_IN_PROXY",
        "TRANSFER_IN_UNPAIRED_PROXY",
    }
)


def _consume_fifo(layers: list[dict], qty_to_consume: int, context: str) -> list[dict]:
    """Consume ``qty_to_consume`` from oldest FIFO layers; raise if insufficient."""
    available = sum(layer["qty"] for layer in layers)
    if qty_to_consume > available:
        raise ValueError(
            f"FIFO consumption overflow ({context}): requested={qty_to_consume}, available={available}."
        )

    consumed: list[dict] = []
    remaining = qty_to_consume
    while remaining > 0:
        head = layers[0]
        take = min(remaining, head["qty"])
        consumed.append(
            {
                "layer_date": head["layer_date"],
                "qty": take,
                "is_proxy_layer": head["is_proxy_layer"],
                "source_type": head["source_type"],
            }
        )
        head["qty"] -= take
        remaining -= take
        if head["qty"] == 0:
            layers.pop(0)
    return consumed


def _insert_layer_sorted(layers: list[dict], new_layer: dict) -> None:
    """Insert a layer maintaining chronological (layer_date, origin_movement_id) order."""
    layers.append(new_layer)
    layers.sort(key=lambda x: (x["layer_date"], x["origin_movement_id"]))


def compute_fifo_ageing(
    conn: sqlite3.Connection,
    as_of_date: str | date | None = None,
    ageing_buckets: list[tuple[int, int | None, str]] = AGEING_BUCKETS,
) -> dict:
    """Compute FIFO batch-level ageing and ledger reconciliation as of ``as_of_date``."""
    target_str = resolve_as_of_date(conn, as_of_date)
    target_dt = parse_iso_date(target_str)

    # Active master metadata & closing snapshots
    pair_rows = conn.execute(
        """
        SELECT
            w.warehouse_id,
            w.warehouse_code,
            w.warehouse_name,
            p.product_id,
            p.sku,
            p.product_name,
            p.category,
            p.unit_cost,
            COALESCE(s.quantity_on_hand, 0) AS snapshot_on_hand,
            COALESCE(s.stock_value, 0.0) AS snapshot_stock_value
        FROM warehouses w
        CROSS JOIN products p
        LEFT JOIN inventory_snapshots s
            ON s.snapshot_date = ?
           AND s.warehouse_id = w.warehouse_id
           AND s.product_id = p.product_id
        WHERE w.is_active = 1
          AND p.is_active = 1
        ORDER BY w.warehouse_code, p.sku;
        """,
        (target_str,),
    ).fetchall()

    pair_meta = {(int(r["warehouse_id"]), int(r["product_id"])): dict(r) for r in pair_rows}
    layers_by_pair: dict[tuple[int, int], list[dict]] = {k: [] for k in pair_meta}

    # Replay all stock_movements chronologically up to target_str
    mov_rows = conn.execute(
        """
        SELECT
            movement_id,
            movement_date,
            warehouse_id,
            product_id,
            movement_type,
            quantity_delta,
            reference_type,
            reference_id,
            reverses_movement_id
        FROM stock_movements
        WHERE movement_date <= ?
        ORDER BY movement_date ASC, movement_id ASC;
        """,
        (target_str,),
    ).fetchall()

    pending_transfers: dict[tuple[int | None, int], list[dict]] = {}
    reversal_fallback_units = 0
    unpaired_transfer_in_units = 0

    for m in mov_rows:
        mov_id = int(m["movement_id"])
        mov_date = str(m["movement_date"])
        wid = int(m["warehouse_id"])
        pid = int(m["product_id"])
        mtype = str(m["movement_type"])
        delta = int(m["quantity_delta"])
        ref_id = m["reference_id"]

        key = (wid, pid)
        pair_layers = layers_by_pair.setdefault(key, [])

        if mtype in ("OPENING_BALANCE", "PO_RECEIPT"):
            _insert_layer_sorted(
                pair_layers,
                {
                    "layer_date": mov_date,
                    "qty": delta,
                    "origin_movement_id": mov_id,
                    "source_type": mtype,
                    "is_proxy_layer": False,
                },
            )
        elif mtype == "RETURN_RESTOCKABLE":
            _insert_layer_sorted(
                pair_layers,
                {
                    "layer_date": mov_date,
                    "qty": delta,
                    "origin_movement_id": mov_id,
                    "source_type": "RETURN_RESTOCKABLE_PROXY",
                    "is_proxy_layer": True,
                },
            )
        elif mtype == "ADJUSTMENT":
            if delta > 0:
                _insert_layer_sorted(
                    pair_layers,
                    {
                        "layer_date": mov_date,
                        "qty": delta,
                        "origin_movement_id": mov_id,
                        "source_type": "ADJUSTMENT_IN_PROXY",
                        "is_proxy_layer": True,
                    },
                )
            else:
                _consume_fifo(pair_layers, abs(delta), f"ADJUSTMENT mov_id={mov_id} {key}")
        elif mtype == "SALE":
            _consume_fifo(pair_layers, abs(delta), f"SALE mov_id={mov_id} {key}")
        elif mtype == "TRANSFER_OUT":
            popped = _consume_fifo(pair_layers, abs(delta), f"TRANSFER_OUT mov_id={mov_id} {key}")
            t_key = (ref_id, pid)
            pending_transfers.setdefault(t_key, []).extend(popped)
        elif mtype == "TRANSFER_IN":
            t_key = (ref_id, pid)
            slices = pending_transfers.get(t_key, [])
            avail_transfer = sum(s["qty"] for s in slices)
            if avail_transfer >= delta and delta > 0:
                rem = delta
                while rem > 0 and slices:
                    sl = slices[0]
                    take = min(rem, sl["qty"])
                    _insert_layer_sorted(
                        pair_layers,
                        {
                            "layer_date": sl["layer_date"],
                            "qty": take,
                            "origin_movement_id": mov_id,
                            "source_type": "TRANSFER_IN_PRESERVED",
                            "is_proxy_layer": sl["is_proxy_layer"],
                        },
                    )
                    sl["qty"] -= take
                    rem -= take
                    if sl["qty"] == 0:
                        slices.pop(0)
            else:
                unpaired_transfer_in_units += delta
                _insert_layer_sorted(
                    pair_layers,
                    {
                        "layer_date": mov_date,
                        "qty": delta,
                        "origin_movement_id": mov_id,
                        "source_type": "TRANSFER_IN_UNPAIRED_PROXY",
                        "is_proxy_layer": True,
                    },
                )
        elif mtype == "REVERSAL":
            rev_target_id = int(m["reverses_movement_id"])
            if delta < 0:
                rem_to_cancel = abs(delta)
                for idx, lyr in enumerate(list(pair_layers)):
                    if lyr["origin_movement_id"] == rev_target_id:
                        take = min(rem_to_cancel, lyr["qty"])
                        lyr["qty"] -= take
                        rem_to_cancel -= take
                        if lyr["qty"] == 0:
                            pair_layers.remove(lyr)
                        break
                if rem_to_cancel > 0:
                    reversal_fallback_units += rem_to_cancel
                    _consume_fifo(pair_layers, rem_to_cancel, f"REVERSAL fallback mov_id={mov_id} {key}")
            else:
                _insert_layer_sorted(
                    pair_layers,
                    {
                        "layer_date": mov_date,
                        "qty": delta,
                        "origin_movement_id": mov_id,
                        "source_type": "REVERSAL_IN_PROXY",
                        "is_proxy_layer": True,
                    },
                )
        else:
            raise ValueError(f"Unsupported movement_type in FIFO replay: {mtype}")

    # Reconcile FIFO remaining quantities against snapshot_on_hand and aggregate buckets
    ordered_labels = [lbl for _, _, lbl in ageing_buckets] + [UNKNOWN_AGE_BUCKET]
    bucket_agg: dict[str, dict] = {
        lbl: {
            "ageing_bucket_fifo": lbl,
            "layer_count": 0,
            "on_hand_units": 0,
            "stock_value": 0.0,
            "proxy_units": 0,
            "proxy_value": 0.0,
        }
        for lbl in ordered_labels
    }
    proxy_source_units: dict[str, int] = {src: 0 for src in sorted(PROXY_SOURCE_TYPES)}

    pair_details: list[dict] = []
    reconciled_pairs = 0
    mismatch_pairs = 0
    total_fifo_units = 0
    total_snapshot_units = 0
    total_fifo_value = 0.0

    for key, meta in pair_meta.items():
        layers = layers_by_pair.get(key, [])
        fifo_units = sum(lyr["qty"] for lyr in layers)
        snap_units = int(meta["snapshot_on_hand"])
        unit_cost = float(meta["unit_cost"])

        total_fifo_units += fifo_units
        total_snapshot_units += snap_units
        if fifo_units == snap_units:
            reconciled_pairs += 1
        else:
            mismatch_pairs += 1

        if fifo_units == 0:
            continue

        pair_val = round(fifo_units * unit_cost, 2)
        total_fifo_value += pair_val

        pair_bucket_units: dict[str, int] = {lbl: 0 for lbl in ordered_labels}
        pair_proxy_units = 0
        oldest_layer_date = layers[0]["layer_date"]
        max_age_days = (target_dt - parse_iso_date(oldest_layer_date)).days
        weighted_age_sum = 0

        for lyr in layers:
            age_days = (target_dt - parse_iso_date(lyr["layer_date"])).days
            lbl = classify_ageing_bucket(age_days, ageing_buckets)
            qty = int(lyr["qty"])
            val = qty * unit_cost
            weighted_age_sum += age_days * qty
            pair_bucket_units[lbl] += qty

            b_entry = bucket_agg[lbl]
            b_entry["layer_count"] += 1
            b_entry["on_hand_units"] += qty
            b_entry["stock_value"] += val

            if lyr["is_proxy_layer"]:
                pair_proxy_units += qty
                b_entry["proxy_units"] += qty
                b_entry["proxy_value"] += val
                if lyr["source_type"] in proxy_source_units:
                    proxy_source_units[lyr["source_type"]] += qty

        pair_details.append(
            {
                "as_of_date": target_str,
                "warehouse_code": meta["warehouse_code"],
                "sku": meta["sku"],
                "category": meta["category"],
                "fifo_on_hand_units": fifo_units,
                "snapshot_on_hand_units": snap_units,
                "fifo_stock_value": pair_val,
                "oldest_layer_date": oldest_layer_date,
                "max_fifo_age_days": max_age_days,
                "weighted_avg_fifo_age_days": round(weighted_age_sum / fifo_units, 2),
                "proxy_attributed_units": pair_proxy_units,
                "bucket_units": {k: v for k, v in pair_bucket_units.items() if v > 0},
            }
        )

    bucket_summary: list[dict] = []
    for lbl in ordered_labels:
        b = bucket_agg[lbl]
        val = round(b["stock_value"], 2)
        p_val = round(b["proxy_value"], 2)
        share_pct = round(val * 100.0 / total_fifo_value, 2) if total_fifo_value > 0 else None
        bucket_summary.append(
            {
                "as_of_date": target_str,
                "ageing_bucket_fifo": lbl,
                "layer_count": b["layer_count"],
                "on_hand_units": b["on_hand_units"],
                "stock_value": val,
                "share_of_stock_value_pct": share_pct,
                "proxy_units": b["proxy_units"],
                "proxy_value": p_val,
            }
        )

    # Compare against Phase 4 approximate last-receipt ageing
    approx_summary = {
        row["ageing_bucket_approx"]: row
        for row in get_stock_ageing_summary_by_bucket(conn, as_of_date=target_str, ageing_buckets=ageing_buckets)
    }
    comparison_by_bucket: list[dict] = []
    for b in bucket_summary:
        lbl = b["ageing_bucket_fifo"]
        approx_row = approx_summary.get(lbl, {})
        approx_units = int(approx_row.get("on_hand_units", 0))
        approx_val = float(approx_row.get("stock_value", 0.0))
        comparison_by_bucket.append(
            {
                "ageing_bucket": lbl,
                "fifo_units": b["on_hand_units"],
                "approx_last_receipt_units": approx_units,
                "unit_diff_fifo_minus_approx": b["on_hand_units"] - approx_units,
                "fifo_value": b["stock_value"],
                "approx_last_receipt_value": approx_val,
                "value_diff_fifo_minus_approx": round(b["stock_value"] - approx_val, 2),
            }
        )

    reconciliation = {
        "as_of_date": target_str,
        "reconciled_pairs": reconciled_pairs,
        "mismatch_pairs": mismatch_pairs,
        "total_fifo_units": total_fifo_units,
        "total_snapshot_units": total_snapshot_units,
        "unit_diff": total_fifo_units - total_snapshot_units,
        "reconciliation_passed": mismatch_pairs == 0 and total_fifo_units == total_snapshot_units,
        "reversal_fifo_fallback_units": reversal_fallback_units,
        "unpaired_transfer_in_units": unpaired_transfer_in_units,
        "proxy_source_units": proxy_source_units,
    }
    logger.info(
        "FIFO ageing computed for %s: reconciled=%d/%d, total_units=%d",
        target_str,
        reconciled_pairs,
        len(pair_meta),
        total_fifo_units,
    )
    return {
        "methodology": "FIFO_LEDGER_LAYERS",
        "reconciliation": reconciliation,
        "bucket_summary": bucket_summary,
        "comparison_vs_approximate": comparison_by_bucket,
        "pair_details": pair_details,
    }
