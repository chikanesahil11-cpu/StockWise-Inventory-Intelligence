"""Backend analytics orchestration, dataset isolation, caching, and export helpers."""

from __future__ import annotations

import csv
from datetime import datetime
import io
import os
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Any

import config.settings as settings
from backend.importer import get_imported_db_path
from backend.insights import build_business_insights
from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.advanced_reorder import generate_advanced_reorder_recommendations
from src.analytics.common import resolve_as_of_date
from src.analytics.demand_trends import analyze_demand_trends
from src.analytics.fifo_ageing import compute_fifo_ageing
from src.analytics.inventory_overview import (
    InventoryOverviewSummary,
    get_inventory_by_category,
    get_inventory_by_product,
    get_inventory_by_warehouse,
    get_inventory_detail,
    get_inventory_overview_summary,
)
from src.analytics.inventory_turnover import (
    get_company_turnover,
    get_turnover_by_category,
    get_turnover_by_product,
    get_turnover_by_warehouse,
)
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.stock_ageing import (
    AGEING_LIMITATION_NOTE,
    get_potential_dead_stock,
    get_stock_ageing_summary_by_bucket,
)
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.analytics.warehouse_performance import get_warehouse_performance
from src.data_generation.synthetic_generator import generate_synthetic_data
from src.database.connection import get_connection
from src.reporting.mis_exporter import export_mis_reports

_CACHE_LOCK = Lock()
_BUNDLE_CACHE: dict[tuple[str, int, str, int], dict[str, Any]] = {}
_EXCEL_CACHE: dict[tuple[str, int, str, int], tuple[str, bytes]] = {}


def invalidate_analytics_cache() -> None:
    """Clear in-memory analytics & export caches after dataset updates or reset."""
    with _CACHE_LOCK:
        _BUNDLE_CACHE.clear()
        _EXCEL_CACHE.clear()


def ensure_database(db_path: Path | None = None) -> Path:
    """Return existing demo DB path or bootstrap deterministic synthetic data if absent."""
    target = Path(db_path) if db_path is not None else settings.DATABASE_PATH
    if target.exists():
        return target
    if os.environ.get("STOCKWISE_REQUIRE_LOCAL_DB", "0") == "1":
        raise FileNotFoundError(
            f"SQLite database not found at {target}. Run `python main.py` to generate it."
        )
    generate_synthetic_data(db_path=target, overwrite=False)
    return target


def resolve_dataset_db_path(
    dataset_source: str = "demo", db_path: Path | None = None
) -> tuple[str, Path]:
    """Resolve active SQLite database cleanly without ever mixing Demo vs Imported data."""
    if db_path is not None:
        return dataset_source, ensure_database(db_path)
    src = (dataset_source or "demo").lower()
    if src == "imported":
        imp = get_imported_db_path()
        if not imp.exists():
            raise ValueError("No user-imported dataset found. Import a CSV or XLSX dataset first.")
        return "imported", imp
    if src != "demo":
        raise ValueError(f"Unsupported dataset source '{dataset_source}'. Expected 'demo' or 'imported'.")
    return "demo", ensure_database(settings.DATABASE_PATH)


def _in_clause(col: str, values: list[str] | None, params: list[Any]) -> str:
    if not values:
        return ""
    placeholders = ",".join("?" for _ in values)
    params.extend(values)
    return f" AND {col} IN ({placeholders})"


def load_filter_metadata(
    db_path: Path | None = None, dataset_source: str = "demo"
) -> dict[str, Any]:
    """Return available snapshot dates, date bounds, warehouses, categories, SKUs & suppliers."""
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    conn = get_connection(target)
    try:
        dates = [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT snapshot_date FROM inventory_snapshots ORDER BY snapshot_date DESC;"
            ).fetchall()
        ]
        warehouses = [
            dict(r)
            for r in conn.execute(
                "SELECT warehouse_code, warehouse_name, region, city FROM warehouses WHERE is_active = 1 ORDER BY warehouse_code;"
            ).fetchall()
        ]
        categories = [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT category FROM products WHERE is_active = 1 ORDER BY category;"
            ).fetchall()
        ]
        skus = [
            dict(r)
            for r in conn.execute(
                "SELECT sku, product_name, category FROM products WHERE is_active = 1 ORDER BY sku;"
            ).fetchall()
        ]
        suppliers = [
            dict(r)
            for r in conn.execute(
                "SELECT supplier_code, supplier_name FROM suppliers WHERE is_active = 1 AND supplier_code != 'SUP-IMPORT' ORDER BY supplier_code;"
            ).fetchall()
        ]
        counts_row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM inventory_snapshots) AS snapshot_rows,
                (SELECT COUNT(*) FROM sales_transactions) AS sales_rows,
                (SELECT COUNT(*) FROM purchase_orders) AS po_rows,
                (SELECT COUNT(*) FROM products WHERE is_active = 1) AS product_count,
                (SELECT COUNT(*) FROM stock_movements) AS movement_rows,
                (SELECT COUNT(*) FROM suppliers WHERE is_active = 1) AS supplier_count
            """
        ).fetchone()
    finally:
        conn.close()

    cdict = dict(counts_row) if counts_row else {}
    return {
        "dataset_source": src,
        "as_of_dates": dates,
        "min_date": dates[-1] if dates else None,
        "max_date": dates[0] if dates else None,
        "warehouses": warehouses,
        "categories": categories,
        "skus": skus,
        "suppliers": suppliers,
        "dataset_scale": cdict,
        "availability": {
            "inventory": int(cdict.get("snapshot_rows", 0)) > 0,
            "sales": int(cdict.get("sales_rows", 0)) > 0,
            "purchase_orders": int(cdict.get("po_rows", 0)) > 0,
            "stock_movements": int(cdict.get("movement_rows", 0)) > 0,
            "suppliers": int(cdict.get("supplier_count", 0)) > 0,
        },
        "synthetic_notice": (
            "100% deterministic synthetic retail data (seed=42, 365 days from 2025-01-01 to 2025-12-31). "
            "Never present synthetic outputs as live corporate results."
        ),
    }


def _get_bundle(
    db_path: Path, as_of_date: str | None, lookback_days: int, dataset_source: str = "demo"
) -> dict[str, Any]:
    """Load or return cached analytics bundle for `(db_path, mtime_ns, as_of_date, lookback_days)`."""
    target = ensure_database(db_path) if dataset_source == "demo" else db_path
    mtime_ns = target.stat().st_mtime_ns
    requested_date = as_of_date or ""
    cache_key = (str(target), mtime_ns, requested_date, lookback_days)
    with _CACHE_LOCK:
        if cache_key in _BUNDLE_CACHE:
            return _BUNDLE_CACHE[cache_key]

    conn = get_connection(target)
    try:
        counts = dict(
            conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM inventory_snapshots) AS snap_cnt,
                    (SELECT COUNT(*) FROM sales_transactions) AS sales_cnt,
                    (SELECT COUNT(*) FROM purchase_orders) AS po_cnt,
                    (SELECT COUNT(*) FROM stock_movements) AS mov_cnt,
                    (SELECT COUNT(*) FROM suppliers WHERE is_active = 1 AND supplier_code != 'SUP-IMPORT') AS sup_cnt
                """
            ).fetchone()
        )
        has_inv = int(counts["snap_cnt"]) > 0
        has_sales = int(counts["sales_cnt"]) > 0
        has_po = int(counts["po_cnt"]) > 0
        has_mov = int(counts["mov_cnt"]) > 0
        has_sup = int(counts["sup_cnt"]) > 0

        availability = {
            "inventory": has_inv,
            "sales": has_sales,
            "purchase_orders": has_po,
            "stock_movements": has_mov,
            "suppliers": has_sup,
        }

        if has_inv:
            resolved_date = resolve_as_of_date(conn, as_of_date)
            overview = get_inventory_overview_summary(conn, as_of_date=resolved_date)
            inv_detail = get_inventory_detail(conn, as_of_date=resolved_date)
            wh_overview = get_inventory_by_warehouse(conn, as_of_date=resolved_date)
            cat_overview = get_inventory_by_category(conn, as_of_date=resolved_date)
            prod_overview = get_inventory_by_product(conn, as_of_date=resolved_date)
            dead_stock = get_potential_dead_stock(
                conn, as_of_date=resolved_date, lookback_days=lookback_days
            )

            if has_mov:
                fifo = compute_fifo_ageing(conn, as_of_date=resolved_date)
                fifo_available = True
            else:
                approx_buckets = get_stock_ageing_summary_by_bucket(
                    conn, as_of_date=resolved_date, lookback_days=lookback_days
                )
                fifo = {
                    "comparison_vs_approximate": [
                        {
                            "ageing_bucket": b["ageing_bucket_approx"],
                            "fifo_units": 0,
                            "approx_last_receipt_units": b["on_hand_units"],
                            "unit_diff_fifo_minus_approx": -b["on_hand_units"],
                            "fifo_value": 0.0,
                            "approx_last_receipt_value": b["stock_value"],
                            "value_diff_fifo_minus_approx": -b["stock_value"],
                        }
                        for b in approx_buckets
                    ],
                    "fifo_summary_by_bucket": [],
                    "reconciliation": {
                        "reconciled_pairs": 0,
                        "total_fifo_units": 0,
                        "reconciliation_passed": False,
                        "proxy_source_units": {},
                    },
                }
                fifo_available = False

            comp_turn = get_company_turnover(conn, end_date=resolved_date, lookback_days=lookback_days)
            wh_turn = get_turnover_by_warehouse(conn, end_date=resolved_date, lookback_days=lookback_days)
            cat_turn = get_turnover_by_category(conn, end_date=resolved_date, lookback_days=lookback_days)
            prod_turn = get_turnover_by_product(conn, end_date=resolved_date, lookback_days=lookback_days)
            abc = classify_abc_inventory(conn, end_date=resolved_date)
            trends = analyze_demand_trends(conn, as_of_date=resolved_date, window_days=lookback_days)
            wh_perf = get_warehouse_performance(conn, end_date=resolved_date, lookback_days=lookback_days)
            reord_comp = compare_reorder_scenarios(conn, as_of_date=resolved_date, lookback_days=lookback_days)
            adv_rows = generate_advanced_reorder_recommendations(
                conn, as_of_date=resolved_date, lookback_days=lookback_days
            )
        else:
            resolved_date = as_of_date or datetime.now().date().isoformat()
            fifo_available = False
            overview = InventoryOverviewSummary(
                as_of_date=resolved_date,
                active_warehouse_sku_pairs=0,
                total_on_hand_units=0,
                total_reserved_units=0,
                total_available_units=0,
                total_open_po_units=0,
                total_inventory_position_units=0,
                total_inventory_value=0.0,
                zero_on_hand_pairs=0,
                zero_available_pairs=0,
                availability_stockout_rate_pct=None,
                physical_stockout_rate_pct=None,
            )
            inv_detail, wh_overview, cat_overview, prod_overview, dead_stock = [], [], [], [], []
            fifo = {
                "comparison_vs_approximate": [],
                "fifo_summary_by_bucket": [],
                "reconciliation": {
                    "reconciled_pairs": 0,
                    "total_fifo_units": 0,
                    "reconciliation_passed": False,
                    "proxy_source_units": {},
                },
            }
            comp_turn = {
                "cogs": 0.0,
                "avg_inventory_value": 0.0,
                "period_turnover": None,
                "annualized_turnover": None,
                "dio_days": None,
            }
            wh_turn, cat_turn, prod_turn, wh_perf, adv_rows = [], [], [], [], []
            abc = {"summary_by_class": [], "items": []}
            trends = {"demand_classification_counts": {}, "items": []}
            reord_comp = {
                "summary": {
                    "as_of_date": resolved_date,
                    "evaluated_pairs": 0,
                    "mvp_reorder_count": 0,
                    "adv_reorder_count": 0,
                    "mvp_total_order_units": 0,
                    "adv_total_order_units": 0,
                    "order_units_diff": 0,
                    "mvp_total_order_cost": 0.0,
                    "adv_total_order_cost": 0.0,
                    "order_cost_diff": 0.0,
                    "mvp_total_safety_stock_units": 0.0,
                    "adv_total_safety_stock_units": 0.0,
                    "higher_stat_ss_pairs": 0,
                    "lower_stat_ss_pairs": 0,
                    "new_reorders_triggered": 0,
                    "reorders_avoided": 0,
                },
                "detail": [],
            }

        scorecard = [
            s
            for s in get_supplier_scorecard(conn, as_of_date=resolved_date)
            if s["supplier_code"] != "SUP-IMPORT"
        ]
        overdue_pos = _fetch_overdue_open_pos(conn, resolved_date)
        supplier_spend = [
            s for s in _fetch_supplier_spend(conn, resolved_date) if s["supplier_code"] != "SUP-IMPORT"
        ]
        prod_sup_map = {
            r["sku"]: r["supplier_code"]
            for r in conn.execute(
                """
                SELECT p.sku, s.supplier_code
                FROM products p
                JOIN suppliers s ON p.primary_supplier_id = s.supplier_id
                WHERE p.is_active = 1;
                """
            ).fetchall()
        }
    finally:
        conn.close()

    bundle = {
        "dataset_source": dataset_source,
        "availability": {**availability, "fifo_ageing": fifo_available},
        "as_of_date": resolved_date,
        "lookback_days": lookback_days,
        "overview": overview,
        "inv_detail": inv_detail,
        "wh_overview": wh_overview,
        "cat_overview": cat_overview,
        "prod_overview": prod_overview,
        "fifo": fifo,
        "dead_stock": dead_stock,
        "comp_turn": comp_turn,
        "wh_turn": wh_turn,
        "cat_turn": cat_turn,
        "prod_turn": prod_turn,
        "abc": abc,
        "trends": trends,
        "scorecard": scorecard,
        "wh_perf": wh_perf,
        "reord_comp": reord_comp,
        "adv_rows": adv_rows,
        "overdue_pos": overdue_pos,
        "supplier_spend": supplier_spend,
        "prod_sup_map": prod_sup_map,
    }
    with _CACHE_LOCK:
        if len(_BUNDLE_CACHE) > 24:
            _BUNDLE_CACHE.clear()
        _BUNDLE_CACHE[cache_key] = bundle
    return bundle


def _fetch_overdue_open_pos(conn: sqlite3.Connection, as_of_date: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            po.po_number,
            po.order_date,
            po.expected_delivery_date,
            CAST(julianday(?) - julianday(po.expected_delivery_date) AS INTEGER) AS days_overdue,
            po.status,
            s.supplier_code,
            s.supplier_name,
            w.warehouse_code,
            SUM(poi.ordered_qty) AS ordered_qty,
            COALESCE(SUM(rec.received_qty), 0) AS received_qty,
            SUM(poi.ordered_qty) - COALESCE(SUM(rec.received_qty), 0) AS open_qty,
            ROUND(SUM((poi.ordered_qty - COALESCE(rec.received_qty, 0)) * poi.unit_cost), 2) AS open_value
        FROM purchase_orders po
        JOIN suppliers s ON po.supplier_id = s.supplier_id
        JOIN warehouses w ON po.warehouse_id = w.warehouse_id
        JOIN purchase_order_items poi ON po.po_id = poi.po_id
        LEFT JOIN (
            SELECT pri.po_item_id, SUM(pri.received_qty) AS received_qty
            FROM purchase_receipt_items pri
            JOIN purchase_receipts pr ON pri.receipt_id = pr.receipt_id
            WHERE pr.receipt_date <= ?
            GROUP BY pri.po_item_id
        ) rec ON poi.po_item_id = rec.po_item_id
        WHERE po.status IN ('OPEN', 'PARTIAL')
          AND po.order_date <= ?
          AND po.expected_delivery_date < ?
        GROUP BY po.po_id, po.po_number, po.order_date, po.expected_delivery_date,
                 po.status, s.supplier_code, s.supplier_name, w.warehouse_code
        ORDER BY days_overdue DESC, open_value DESC;
        """,
        (as_of_date, as_of_date, as_of_date, as_of_date),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_supplier_spend(conn: sqlite3.Connection, as_of_date: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            s.supplier_code,
            s.supplier_name,
            COUNT(DISTINCT po.po_id) AS po_count,
            SUM(poi.ordered_qty) AS ordered_units,
            ROUND(SUM(poi.ordered_qty * poi.unit_cost), 2) AS total_po_spend
        FROM suppliers s
        LEFT JOIN purchase_orders po
            ON s.supplier_id = po.supplier_id
           AND po.order_date <= ?
           AND po.status != 'CANCELLED'
        LEFT JOIN purchase_order_items poi ON po.po_id = poi.po_id
        WHERE s.is_active = 1
        GROUP BY s.supplier_id, s.supplier_code, s.supplier_name
        ORDER BY total_po_spend DESC, s.supplier_code;
        """,
        (as_of_date,),
    ).fetchall()
    return [
        {
            "supplier_code": r["supplier_code"],
            "supplier_name": r["supplier_name"],
            "po_count": int(r["po_count"] or 0),
            "ordered_units": int(r["ordered_units"] or 0),
            "total_po_spend": float(r["total_po_spend"] or 0.0),
        }
        for r in rows
    ]


def _fetch_time_series(
    db_path: Path,
    *,
    start_date: str | None,
    end_date: str,
    warehouse_codes: list[str] | None,
    categories: list[str] | None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    conn = get_connection(db_path)
    try:
        effective_start = start_date or "1900-01-01"
        val_params: list[Any] = [effective_start, end_date]
        wh_clause = _in_clause("w.warehouse_code", warehouse_codes, val_params)
        cat_clause = _in_clause("p.category", categories, val_params)
        sku_clause = _in_clause("p.sku", skus, val_params)
        sup_clause = _in_clause("sup.supplier_code", suppliers, val_params)
        valuation_rows = conn.execute(
            f"""
            SELECT
                s.snapshot_date AS date,
                ROUND(SUM(s.stock_value), 2) AS inventory_value,
                SUM(s.quantity_on_hand) AS on_hand_units,
                SUM(s.quantity_on_hand - s.quantity_reserved) AS available_units
            FROM inventory_snapshots s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            JOIN products p ON s.product_id = p.product_id
            JOIN suppliers sup ON p.primary_supplier_id = sup.supplier_id
            WHERE s.snapshot_date BETWEEN ? AND ?
              AND w.is_active = 1
              AND p.is_active = 1
              {wh_clause}
              {cat_clause}
              {sku_clause}
              {sup_clause}
            GROUP BY s.snapshot_date
            ORDER BY s.snapshot_date ASC;
            """,
            tuple(val_params),
        ).fetchall()

        dem_params: list[Any] = [effective_start, end_date]
        dem_wh = _in_clause("w.warehouse_code", warehouse_codes, dem_params)
        dem_cat = _in_clause("p.category", categories, dem_params)
        dem_sku = _in_clause("p.sku", skus, dem_params)
        dem_sup = _in_clause("sup.supplier_code", suppliers, dem_params)
        demand_rows = conn.execute(
            f"""
            SELECT
                strftime('%Y-%m', st.sale_date) AS year_month,
                SUM(st.shipped_qty) AS shipped_units,
                SUM(st.unfulfilled_qty) AS unfulfilled_units,
                ROUND(SUM(st.shipped_qty * st.unit_cost), 2) AS shipped_cogs,
                ROUND(SUM(st.shipped_qty * st.unit_price), 2) AS shipped_revenue
            FROM sales_transactions st
            JOIN warehouses w ON st.warehouse_id = w.warehouse_id
            JOIN products p ON st.product_id = p.product_id
            JOIN suppliers sup ON p.primary_supplier_id = sup.supplier_id
            WHERE st.sale_date BETWEEN ? AND ?
              AND st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT')
              AND w.is_active = 1
              AND p.is_active = 1
              {dem_wh}
              {dem_cat}
              {dem_sku}
              {dem_sup}
            GROUP BY strftime('%Y-%m', st.sale_date)
            ORDER BY year_month ASC;
            """,
            tuple(dem_params),
        ).fetchall()
    finally:
        conn.close()

    return [dict(r) for r in valuation_rows], [dict(r) for r in demand_rows]


def _filter_rows(
    rows: list[dict[str, Any]],
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
    prod_sup_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    wh_set = set(warehouse_codes) if warehouse_codes else None
    cat_set = set(categories) if categories else None
    sku_set = set(skus) if skus else None
    sup_set = set(suppliers) if suppliers else None
    out: list[dict[str, Any]] = []
    for row in rows:
        if wh_set is not None and "warehouse_code" in row and row["warehouse_code"] not in wh_set:
            continue
        if cat_set is not None and "category" in row and row["category"] not in cat_set:
            continue
        if sku_set is not None and "sku" in row and row["sku"] not in sku_set:
            continue
        if sup_set is not None:
            row_sup = row.get("supplier_code")
            if row_sup is None and prod_sup_map and "sku" in row:
                row_sup = prod_sup_map.get(row["sku"])
            if row_sup not in sup_set:
                continue
        out.append(row)
    return out


def _compute_scoped_overview(
    bundle: dict[str, Any],
    warehouse_codes: list[str] | None,
    categories: list[str] | None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
) -> dict[str, Any]:
    ov = bundle["overview"]
    is_unfiltered = not warehouse_codes and not categories and not skus and not suppliers
    if is_unfiltered:
        return {
            "as_of_date": ov.as_of_date,
            "active_pairs": ov.active_warehouse_sku_pairs,
            "inventory_value": ov.total_inventory_value,
            "on_hand_units": ov.total_on_hand_units,
            "reserved_units": ov.total_reserved_units,
            "available_units": ov.total_available_units,
            "open_po_units": ov.total_open_po_units,
            "inventory_position_units": ov.total_inventory_position_units,
            "availability_stockout_rate_pct": ov.availability_stockout_rate_pct or 0.0,
            "physical_stockout_rate_pct": ov.physical_stockout_rate_pct or 0.0,
            "scoped": False,
        }

    detail_f = _filter_rows(
        bundle["inv_detail"],
        warehouse_codes,
        categories,
        skus,
        suppliers,
        bundle.get("prod_sup_map"),
    )
    pairs = len(detail_f)
    zero_av = sum(1 for r in detail_f if r["available_units"] == 0)
    zero_oh = sum(1 for r in detail_f if r["on_hand_units"] == 0)
    return {
        "as_of_date": ov.as_of_date,
        "active_pairs": pairs,
        "inventory_value": round(sum(float(r["inventory_value"]) for r in detail_f), 2),
        "on_hand_units": sum(int(r["on_hand_units"]) for r in detail_f),
        "reserved_units": sum(int(r["reserved_units"]) for r in detail_f),
        "available_units": sum(int(r["available_units"]) for r in detail_f),
        "open_po_units": sum(int(r["open_po_units"]) for r in detail_f),
        "inventory_position_units": sum(int(r["inventory_position_units"]) for r in detail_f),
        "availability_stockout_rate_pct": round((zero_av / pairs * 100.0) if pairs else 0.0, 2),
        "physical_stockout_rate_pct": round((zero_oh / pairs * 100.0) if pairs else 0.0, 2),
        "scoped": True,
    }


def _aggregate_from_detail(
    detail_rows: list[dict[str, Any]], group_col: str
) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for r in detail_rows:
        key = str(r[group_col])
        bucket = grouped.setdefault(
            key,
            {
                group_col: key,
                "warehouse_name": r.get("warehouse_name", ""),
                "on_hand_units": 0,
                "reserved_units": 0,
                "available_units": 0,
                "open_po_units": 0,
                "inventory_position_units": 0,
                "inventory_value": 0.0,
                "zero_av": 0,
                "zero_oh": 0,
                "pairs": 0,
            },
        )
        bucket["on_hand_units"] += int(r["on_hand_units"])
        bucket["reserved_units"] += int(r["reserved_units"])
        bucket["available_units"] += int(r["available_units"])
        bucket["open_po_units"] += int(r["open_po_units"])
        bucket["inventory_position_units"] += int(r["inventory_position_units"])
        bucket["inventory_value"] += float(r["inventory_value"])
        bucket["zero_av"] += 1 if r["available_units"] == 0 else 0
        bucket["zero_oh"] += 1 if r["on_hand_units"] == 0 else 0
        bucket["pairs"] += 1

    res = []
    for item in grouped.values():
        pairs = item["pairs"]
        item["inventory_value"] = round(item["inventory_value"], 2)
        item["availability_stockout_rate_pct"] = round(
            (item["zero_av"] / pairs * 100.0) if pairs else 0.0, 2
        )
        item["physical_stockout_rate_pct"] = round(
            (item["zero_oh"] / pairs * 100.0) if pairs else 0.0, 2
        )
        res.append(item)
    res.sort(key=lambda x: (-x["inventory_value"], x[group_col]))
    return res


def _build_reorder_reason(row: dict[str, Any], adv_meta: dict[str, Any] | None) -> str:
    sku = row["sku"]
    wh = row["warehouse_code"]
    action = row["adv_action"]
    pos = row["inventory_position_units"]
    rop = row["adv_rop_units"]
    avail = adv_meta["available_units"] if adv_meta else pos
    ss = row["adv_safety_stock_units"]
    overdue_cnt = adv_meta["overdue_po_count"] if adv_meta else 0
    qty = row["adv_suggested_order_qty"]

    if action == "REORDER_URGENT_STOCKOUT":
        return (
            f"{sku} at {wh} requires urgent replenishment ({qty} units) because available stock is {avail} "
            f"and inventory position ({pos}) is below calculated statistical ROP ({rop:.2f})."
        )
    if action == "REORDER_URGENT_BELOW_SAFETY":
        return (
            f"{sku} at {wh} requires urgent replenishment ({qty} units) because available stock ({avail}) "
            f"dropped below statistical safety stock ({ss:.2f}) and inventory position ({pos}) <= ROP ({rop:.2f})."
        )
    if action == "REORDER_STANDARD":
        return (
            f"{sku} at {wh} requires replenishment ({qty} units) because projected inventory position ({pos}) "
            f"is at or below its calculated ROP threshold ({rop:.2f})."
        )
    if action == "EXPEDITE_OVERDUE_PO":
        return (
            f"{sku} at {wh} relies on {overdue_cnt} overdue open PO(s); position excl. overdue falls below "
            f"ROP ({rop:.2f}), so expedite existing orders instead of duplicate purchasing."
        )
    if action == "NO_REORDER_ZERO_DEMAND":
        return f"No reorder recommended for {sku} at {wh}: zero shipped demand recorded in lookback window."
    return f"Healthy stock position for {sku} at {wh}: inventory position ({pos}) exceeds ROP ({rop:.2f})."


def _paginate_and_sort(
    rows: list[dict[str, Any]],
    *,
    sort_by: str | None,
    sort_dir: str,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    ordered = list(rows)
    if sort_by and ordered and sort_by in ordered[0]:
        reverse = sort_dir.lower() != "asc"
        ordered.sort(
            key=lambda r: (r.get(sort_by) is None, r.get(sort_by) or 0),
            reverse=reverse,
        )
    total = len(ordered)
    safe_size = max(1, min(page_size, 250))
    total_pages = max(1, (total + safe_size - 1) // safe_size)
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * safe_size
    return {
        "items": ordered[start : start + safe_size],
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "total_pages": total_pages,
    }


def get_executive_overview_payload(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    start_date: str | None = None,
    lookback_days: int = 90,
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
) -> dict[str, Any]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    resolved_date = bundle["as_of_date"]
    psmap = bundle["prod_sup_map"]
    unfiltered = not warehouse_codes and not categories and not skus and not suppliers

    scoped_ov = _compute_scoped_overview(bundle, warehouse_codes, categories, skus, suppliers)
    detail_f = _filter_rows(bundle["inv_detail"], warehouse_codes, categories, skus, suppliers, psmap)
    wh_cmp = (
        bundle["wh_overview"] if unfiltered else _aggregate_from_detail(detail_f, "warehouse_code")
    )

    val_trend, monthly_demand = _fetch_time_series(
        target,
        start_date=start_date,
        end_date=resolved_date,
        warehouse_codes=warehouse_codes,
        categories=categories,
        skus=skus,
        suppliers=suppliers,
    )

    trend_items_f = _filter_rows(
        bundle["trends"]["items"], warehouse_codes, categories, skus, suppliers, psmap
    )
    health_counts: dict[str, int] = {}
    for item in trend_items_f:
        cls = item["demand_classification"]
        health_counts[cls] = health_counts.get(cls, 0) + 1
    stock_health = [
        {"classification": k, "pairs": v}
        for k, v in sorted(health_counts.items(), key=lambda kv: -kv[1])
    ]

    abc_items_f = _filter_rows(bundle["abc"]["items"], None, categories, skus, suppliers, psmap)
    abc_summary_map: dict[str, dict[str, Any]] = {}
    for row in abc_items_f:
        cls = row["abc_class"]
        agg = abc_summary_map.setdefault(
            cls,
            {
                "abc_class": cls,
                "sku_count": 0,
                "consumption_value": 0.0,
                "closing_inventory_value": 0.0,
            },
        )
        agg["sku_count"] += 1
        agg["consumption_value"] += float(row["consumption_value"])
        agg["closing_inventory_value"] += float(row["closing_inventory_value"])
    abc_dist = [
        {
            **v,
            "consumption_value": round(v["consumption_value"], 2),
            "closing_inventory_value": round(v["closing_inventory_value"], 2),
        }
        for v in abc_summary_map.values()
    ]

    reord_f = _filter_rows(
        bundle["reord_comp"]["detail"], warehouse_codes, categories, skus, suppliers, psmap
    )
    adv_lookup = {(r["warehouse_code"], r["sku"]): r for r in bundle["adv_rows"]}
    alerts = [
        {
            **r,
            "reason": _build_reorder_reason(r, adv_lookup.get((r["warehouse_code"], r["sku"]))),
        }
        for r in reord_f
        if r["adv_needs_reorder"] or r["adv_action"] == "EXPEDITE_OVERDUE_PO"
    ]
    alerts.sort(
        key=lambda r: (
            0 if "URGENT" in r["adv_action"] else 1,
            -float(r["adv_estimated_order_cost"]),
        )
    )

    overdue_f = [
        p
        for p in bundle["overdue_pos"]
        if (not warehouse_codes or p["warehouse_code"] in warehouse_codes)
        and (not suppliers or p["supplier_code"] in suppliers)
    ]

    insights = build_business_insights(
        as_of_date=resolved_date,
        lookback_days=lookback_days,
        scoped_overview=scoped_ov,
        wh_rows=wh_cmp,
        fifo=bundle["fifo"],
        dead_stock=_filter_rows(bundle["dead_stock"], warehouse_codes, categories, skus, suppliers, psmap),
        abc=bundle["abc"],
        trends=bundle["trends"],
        reord=bundle["reord_comp"],
        scorecard=bundle["scorecard"],
        overdue_pos=overdue_f,
    )

    return {
        "dataset_source": src,
        "availability": bundle["availability"],
        "as_of_date": resolved_date,
        "lookback_days": lookback_days,
        "kpis": {
            **scoped_ov,
            "cogs": bundle["comp_turn"]["cogs"],
            "avg_inventory_value": bundle["comp_turn"]["avg_inventory_value"],
            "period_turnover": bundle["comp_turn"]["period_turnover"],
            "annualized_turnover": bundle["comp_turn"]["annualized_turnover"],
            "dio_days": bundle["comp_turn"]["dio_days"],
            "reorder_alerts_count": sum(1 for r in reord_f if r["adv_needs_reorder"]),
            "expedite_alerts_count": sum(
                1 for r in reord_f if r["adv_action"] == "EXPEDITE_OVERDUE_PO"
            ),
            "overdue_po_count": len(overdue_f),
        },
        "valuation_trend": val_trend,
        "monthly_demand_trend": monthly_demand,
        "warehouse_comparison": wh_cmp,
        "abc_distribution": abc_dist,
        "stock_health": stock_health,
        "critical_alerts": alerts[:15],
        "executive_insights": insights[:4],
    }


def get_inventory_intelligence_payload(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
    abc_classes: list[str] | None = None,
    search: str | None = None,
    sort_by: str | None = "inventory_value",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 15,
) -> dict[str, Any]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    psmap = bundle["prod_sup_map"]
    unfiltered = not warehouse_codes and not categories and not skus and not suppliers

    detail_f = _filter_rows(bundle["inv_detail"], warehouse_codes, categories, skus, suppliers, psmap)
    wh_breakdown = (
        bundle["wh_overview"] if unfiltered else _aggregate_from_detail(detail_f, "warehouse_code")
    )
    cat_breakdown = (
        bundle["cat_overview"] if unfiltered else _aggregate_from_detail(detail_f, "category")
    )

    abc_by_sku = {r["sku"]: r for r in bundle["abc"]["items"]}
    turn_by_sku = {r["sku"]: r for r in bundle["prod_turn"]}
    trend_map = {(r["warehouse_code"], r["sku"]): r for r in bundle["trends"]["items"]}
    dead_map = {(r["warehouse_code"], r["sku"]): r for r in bundle["dead_stock"]}

    sku_rows: list[dict[str, Any]] = []
    q = (search or "").strip().lower()
    abc_set = set(abc_classes) if abc_classes else None
    for row in detail_f:
        abc_row = abc_by_sku.get(row["sku"], {})
        abc_cls = abc_row.get("abc_class", "C")
        if abc_set is not None and abc_cls not in abc_set:
            continue
        if q and q not in row["sku"].lower() and q not in row["product_name"].lower():
            continue
        t_row = trend_map.get((row["warehouse_code"], row["sku"]), {})
        d_row = dead_map.get((row["warehouse_code"], row["sku"]), {})
        pt_row = turn_by_sku.get(row["sku"], {})
        sku_rows.append(
            {
                "warehouse_code": row["warehouse_code"],
                "warehouse_name": row["warehouse_name"],
                "sku": row["sku"],
                "product_name": row["product_name"],
                "category": row["category"],
                "sub_category": row["sub_category"],
                "abc_class": abc_cls,
                "on_hand_units": row["on_hand_units"],
                "reserved_units": row["reserved_units"],
                "available_units": row["available_units"],
                "open_po_units": row["open_po_units"],
                "inventory_position_units": row["inventory_position_units"],
                "inventory_value": row["inventory_value"],
                "annualized_turnover": pt_row.get("annualized_turnover"),
                "dio_days": pt_row.get("dio_days"),
                "demand_classification": t_row.get("demand_classification", "NORMAL_OR_FAST"),
                "trend_classification": t_row.get("trend_classification", "STABLE"),
                "observed_demand_change_pct": t_row.get("observed_demand_change_pct"),
                "recent_unfulfilled_units": t_row.get("recent_unfulfilled_units", 0),
                "days_since_last_receipt": d_row.get("days_since_last_receipt"),
                "ageing_bucket_approx": d_row.get("ageing_bucket_approx", "—"),
                "potential_dead_stock": bool(d_row.get("potential_dead_stock", False)),
            }
        )

    paged = _paginate_and_sort(
        sku_rows, sort_by=sort_by, sort_dir=sort_dir, page=page, page_size=page_size
    )

    dead_f = _filter_rows(bundle["dead_stock"], warehouse_codes, categories, skus, suppliers, psmap)
    flagged_dead = [d for d in dead_f if d.get("potential_dead_stock")]
    trend_f = _filter_rows(bundle["trends"]["items"], warehouse_codes, categories, skus, suppliers, psmap)

    return {
        "dataset_source": src,
        "availability": bundle["availability"],
        "as_of_date": bundle["as_of_date"],
        "lookback_days": lookback_days,
        "ageing_limitation_note": AGEING_LIMITATION_NOTE,
        "summary": {
            "dead_stock_pairs": len(flagged_dead),
            "dead_stock_value": round(sum(float(d["stock_value"]) for d in flagged_dead), 2),
            "slow_moving_pairs": sum(
                1 for t in trend_f if t["demand_classification"] == "SLOW_MOVING"
            ),
            "stockout_constrained_pairs": sum(
                1
                for t in trend_f
                if t["demand_classification"] == "STOCKOUT_CONSTRAINED_LOW_SALES"
            ),
            "zero_demand_pairs": sum(
                1 for t in trend_f if t["demand_classification"] == "ZERO_DEMAND"
            ),
            "fifo_reconciled_pairs": bundle["fifo"]["reconciliation"]["reconciled_pairs"],
            "fifo_total_units": bundle["fifo"]["reconciliation"]["total_fifo_units"],
        },
        "abc_summary": bundle["abc"]["summary_by_class"],
        "abc_pareto": [
            r
            for r in bundle["abc"]["items"]
            if (not categories or r["category"] in categories)
            and (not skus or r["sku"] in skus)
            and r["abc_class"] != "ZERO_CONSUMPTION"
        ][:40],
        "ageing_comparison": bundle["fifo"]["comparison_vs_approximate"],
        "fifo_reconciliation": bundle["fifo"]["reconciliation"],
        "warehouse_breakdown": wh_breakdown,
        "category_breakdown": cat_breakdown,
        "sku_table": paged,
    }


def get_sku_detail_payload(
    sku: str,
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
) -> dict[str, Any] | None:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    wh_positions = [r for r in bundle["inv_detail"] if r["sku"] == sku]
    if not wh_positions:
        return None
    abc_row = next((r for r in bundle["abc"]["items"] if r["sku"] == sku), None)
    turn_row = next((r for r in bundle["prod_turn"] if r["sku"] == sku), None)
    reord_rows = [r for r in bundle["reord_comp"]["detail"] if r["sku"] == sku]
    dead_rows = [r for r in bundle["dead_stock"] if r["sku"] == sku]
    trend_rows = [r for r in bundle["trends"]["items"] if r["sku"] == sku]
    return {
        "sku": sku,
        "product_name": wh_positions[0]["product_name"],
        "category": wh_positions[0]["category"],
        "sub_category": wh_positions[0]["sub_category"],
        "as_of_date": bundle["as_of_date"],
        "abc": abc_row,
        "turnover": turn_row,
        "warehouse_positions": wh_positions,
        "replenishment": reord_rows,
        "ageing_candidates": dead_rows,
        "demand_trends": trend_rows,
    }


def get_replenishment_payload(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
    actions: list[str] | None = None,
    search: str | None = None,
    sort_by: str | None = "adv_estimated_order_cost",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 15,
) -> dict[str, Any]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    psmap = bundle["prod_sup_map"]
    adv_lookup = {(r["warehouse_code"], r["sku"]): r for r in bundle["adv_rows"]}

    detail_f = _filter_rows(
        bundle["reord_comp"]["detail"], warehouse_codes, categories, skus, suppliers, psmap
    )
    enriched: list[dict[str, Any]] = []
    q = (search or "").strip().lower()
    action_set = set(actions) if actions else None

    wh_agg: dict[str, dict[str, Any]] = {}
    action_counts: dict[str, int] = {}

    for r in detail_f:
        adv_meta = adv_lookup.get((r["warehouse_code"], r["sku"]), {})
        wh = r["warehouse_code"]
        wa = wh_agg.setdefault(
            wh,
            {
                "warehouse_code": wh,
                "mvp_reorder_count": 0,
                "adv_reorder_count": 0,
                "mvp_order_units": 0,
                "adv_order_units": 0,
                "mvp_order_cost": 0.0,
                "adv_order_cost": 0.0,
            },
        )
        if r["mvp_needs_reorder"]:
            wa["mvp_reorder_count"] += 1
        if r["adv_needs_reorder"]:
            wa["adv_reorder_count"] += 1
        wa["mvp_order_units"] += int(r["mvp_suggested_order_qty"])
        wa["adv_order_units"] += int(r["adv_suggested_order_qty"])
        wa["mvp_order_cost"] = round(wa["mvp_order_cost"] + float(r["mvp_estimated_order_cost"]), 2)
        wa["adv_order_cost"] = round(wa["adv_order_cost"] + float(r["adv_estimated_order_cost"]), 2)

        act = r["adv_action"]
        action_counts[act] = action_counts.get(act, 0) + 1

        if action_set is not None and act not in action_set:
            continue
        pname = str(adv_meta.get("product_name", ""))
        if q and q not in r["sku"].lower() and q not in pname.lower():
            continue

        enriched.append(
            {
                **r,
                "product_name": pname,
                "supplier_code": adv_meta.get("supplier_code"),
                "supplier_name": adv_meta.get("supplier_name"),
                "available_units": adv_meta.get("available_units"),
                "open_po_units": adv_meta.get("open_po_units"),
                "overdue_po_count": adv_meta.get("overdue_po_count", 0),
                "reason": _build_reorder_reason(r, adv_meta),
            }
        )

    paged = _paginate_and_sort(
        enriched, sort_by=sort_by, sort_dir=sort_dir, page=page, page_size=page_size
    )

    overdue_f = [
        p
        for p in bundle["overdue_pos"]
        if (not warehouse_codes or p["warehouse_code"] in warehouse_codes)
        and (not suppliers or p["supplier_code"] in suppliers)
    ]

    demand_vs_stock = sorted(
        [
            {
                "label": f"{r['sku']} ({r['warehouse_code']})",
                "sku": r["sku"],
                "warehouse_code": r["warehouse_code"],
                "avg_daily_demand": r["avg_daily_demand"],
                "lead_time_demand": round(
                    float(r["avg_daily_demand"]) * float(r["effective_lead_time_days"]), 2
                ),
                "available_units": adv_lookup.get((r["warehouse_code"], r["sku"]), {}).get(
                    "available_units", 0
                ),
                "adv_rop_units": r["adv_rop_units"],
                "adv_action": r["adv_action"],
            }
            for r in detail_f
            if float(r["avg_daily_demand"]) > 0
        ],
        key=lambda x: -x["lead_time_demand"],
    )[:20]

    scoped_summary = {
        "as_of_date": bundle["as_of_date"],
        "evaluated_pairs": len(detail_f),
        "mvp_reorder_count": sum(1 for r in detail_f if r["mvp_needs_reorder"]),
        "adv_reorder_count": sum(1 for r in detail_f if r["adv_needs_reorder"]),
        "mvp_total_order_units": sum(int(r["mvp_suggested_order_qty"]) for r in detail_f),
        "adv_total_order_units": sum(int(r["adv_suggested_order_qty"]) for r in detail_f),
        "mvp_total_order_cost": round(
            sum(float(r["mvp_estimated_order_cost"]) for r in detail_f), 2
        ),
        "adv_total_order_cost": round(
            sum(float(r["adv_estimated_order_cost"]) for r in detail_f), 2
        ),
        "mvp_total_safety_stock_units": round(
            sum(float(r["mvp_safety_stock_units"]) for r in detail_f), 2
        ),
        "adv_total_safety_stock_units": round(
            sum(float(r["adv_safety_stock_units"]) for r in detail_f), 2
        ),
        "overdue_open_po_count": len(overdue_f),
    }
    scoped_summary["order_cost_diff"] = round(
        scoped_summary["adv_total_order_cost"] - scoped_summary["mvp_total_order_cost"], 2
    )

    return {
        "dataset_source": src,
        "availability": bundle["availability"],
        "as_of_date": bundle["as_of_date"],
        "lookback_days": lookback_days,
        "methodology_disclosure": (
            "Recommendations represent suggested future replenishment orders derived from historical demand and lead times — "
            "distinct from already-placed Purchase Orders. A lower suggested order cost under statistical Z=1.65 indicates tighter "
            "buffers on low-variability SKUs, not automatically realized financial savings."
        ),
        "summary": scoped_summary,
        "by_warehouse": sorted(wh_agg.values(), key=lambda x: x["warehouse_code"]),
        "stockout_risk_distribution": [
            {"action": k, "pairs": v}
            for k, v in sorted(action_counts.items(), key=lambda kv: -kv[1])
        ],
        "demand_vs_available": demand_vs_stock,
        "overdue_purchase_orders": overdue_f,
        "recommendations_table": paged,
    }


def get_suppliers_payload(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    suppliers: list[str] | None = None,
    tiers: list[str] | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, 90, src)
    spend_map = {s["supplier_code"]: s for s in bundle["supplier_spend"]}

    rows: list[dict[str, Any]] = []
    tier_set = set(tiers) if tiers else None
    sup_set = set(suppliers) if suppliers else None
    q = (search or "").strip().lower()
    for s in bundle["scorecard"]:
        if sup_set is not None and s["supplier_code"] not in sup_set:
            continue
        sp = spend_map.get(s["supplier_code"], {})
        enriched = {
            **s,
            "total_po_spend": sp.get("total_po_spend", 0.0),
            "ordered_units": sp.get("ordered_units", 0),
        }
        if tier_set is not None and enriched["performance_tier"] not in tier_set:
            continue
        if q and q not in enriched["supplier_code"].lower() and q not in enriched["supplier_name"].lower():
            continue
        rows.append(enriched)

    scored = [s for s in rows if s["composite_score"] is not None]
    unscored = [s for s in rows if s["composite_score"] is None]
    avg_otd = round(sum(float(s["otd_rate_pct"]) for s in scored) / len(scored), 2) if scored else None
    avg_fill = round(sum(float(s["fill_rate_pct"]) for s in scored) / len(scored), 2) if scored else None
    avg_delay = round(sum(float(s["avg_delay_days"]) for s in scored) / len(scored), 2) if scored else None
    avg_score = round(sum(float(s["composite_score"]) for s in scored) / len(scored), 2) if scored else None

    return {
        "dataset_source": src,
        "availability": bundle["availability"],
        "as_of_date": bundle["as_of_date"],
        "insufficient_history_warning": (
            f"Suppliers with fewer than 3 completed POs ({', '.join(s['supplier_code'] for s in unscored) or 'None'}) "
            "are marked INSUFFICIENT_HISTORY with NULL score rather than assigned a misleading rating."
        ),
        "summary": {
            "total_suppliers": len(rows),
            "scored_suppliers": len(scored),
            "insufficient_history_suppliers": len(unscored),
            "avg_otd_rate_pct": avg_otd,
            "avg_fill_rate_pct": avg_fill,
            "avg_delay_days": avg_delay,
            "avg_composite_score": avg_score,
            "overdue_open_pos": sum(int(s["overdue_open_po_count"]) for s in rows),
        },
        "suppliers": rows,
    }


def get_insights_payload(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
) -> dict[str, Any]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    psmap = bundle["prod_sup_map"]
    scoped_ov = _compute_scoped_overview(bundle, warehouse_codes, categories, skus, suppliers)
    detail_f = _filter_rows(bundle["inv_detail"], warehouse_codes, categories, skus, suppliers, psmap)
    unfiltered = not warehouse_codes and not categories and not skus and not suppliers
    wh_rows = (
        bundle["wh_overview"] if unfiltered else _aggregate_from_detail(detail_f, "warehouse_code")
    )
    overdue_f = [
        p
        for p in bundle["overdue_pos"]
        if (not warehouse_codes or p["warehouse_code"] in warehouse_codes)
        and (not suppliers or p["supplier_code"] in suppliers)
    ]
    insights = build_business_insights(
        as_of_date=bundle["as_of_date"],
        lookback_days=lookback_days,
        scoped_overview=scoped_ov,
        wh_rows=wh_rows,
        fifo=bundle["fifo"],
        dead_stock=_filter_rows(bundle["dead_stock"], warehouse_codes, categories, skus, suppliers, psmap),
        abc=bundle["abc"],
        trends=bundle["trends"],
        reord=bundle["reord_comp"],
        scorecard=bundle["scorecard"],
        overdue_pos=overdue_f,
    )
    return {
        "dataset_source": src,
        "availability": bundle["availability"],
        "as_of_date": bundle["as_of_date"],
        "lookback_days": lookback_days,
        "methodology_label": "Deterministic Rule-Based Analytical Recommendations (Not AI Predictions)",
        "insights": insights,
    }


def build_csv_export(
    *,
    dataset: str,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
    warehouse_codes: list[str] | None = None,
    categories: list[str] | None = None,
    skus: list[str] | None = None,
    suppliers: list[str] | None = None,
) -> tuple[str, bytes]:
    src, target = resolve_dataset_db_path(dataset_source, db_path)
    bundle = _get_bundle(target, as_of_date, lookback_days, src)
    psmap = bundle["prod_sup_map"]
    if dataset == "replenishment":
        rows = _filter_rows(
            bundle["reord_comp"]["detail"], warehouse_codes, categories, skus, suppliers, psmap
        )
        fname = f"stockwise_{src}_replenishment_{bundle['as_of_date']}.csv"
    elif dataset == "suppliers":
        rows = _filter_rows(bundle["scorecard"], None, None, None, suppliers, psmap)
        fname = f"stockwise_{src}_suppliers_{bundle['as_of_date']}.csv"
    else:
        rows = _filter_rows(
            bundle["inv_detail"], warehouse_codes, categories, skus, suppliers, psmap
        )
        fname = f"stockwise_{src}_inventory_{bundle['as_of_date']}.csv"

    gen_ts = datetime.now().isoformat(timespec="seconds")
    filter_desc = (
        f"WH={','.join(warehouse_codes) if warehouse_codes else 'ALL'};"
        f"CAT={','.join(categories) if categories else 'ALL'};"
        f"SKU={','.join(skus) if skus else 'ALL'};"
        f"SUP={','.join(suppliers) if suppliers else 'ALL'}"
    )
    enriched = [
        {
            **r,
            "report_dataset": src.upper(),
            "report_as_of_date": bundle["as_of_date"],
            "report_lookback_days": lookback_days,
            "report_filters": filter_desc,
            "generated_at": gen_ts,
        }
        for r in rows
    ]

    buf = io.StringIO()
    if enriched:
        fieldnames = list(enriched[0].keys())
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(enriched)
    return fname, buf.getvalue().encode("utf-8")


def build_excel_export_bytes(
    *,
    dataset_source: str = "demo",
    db_path: Path | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 90,
    temp_dir: Path | None = None,
) -> tuple[str, bytes]:
    """Generate MIS Excel workbook into an isolated temp folder and return bytes safely."""
    import tempfile

    src, target = resolve_dataset_db_path(dataset_source, db_path)
    mtime_ns = target.stat().st_mtime_ns
    cache_key = (str(target), mtime_ns, as_of_date or "", lookback_days)
    with _CACHE_LOCK:
        if cache_key in _EXCEL_CACHE:
            return _EXCEL_CACHE[cache_key]

    prebuilt = settings.MIS_REPORTS_DIR / "stockwise_mis_report_2025-12-31.xlsx"
    if (
        src == "demo"
        and temp_dir is None
        and target.resolve() == settings.DATABASE_PATH.resolve()
        and as_of_date in (None, "2025-12-31")
        and lookback_days == 90
        and prebuilt.exists()
    ):
        result = (prebuilt.name, prebuilt.read_bytes())
        with _CACHE_LOCK:
            _EXCEL_CACHE[cache_key] = result
        return result

    if temp_dir is not None:
        res = export_mis_reports(
            db_path=target, output_dir=temp_dir, as_of_date=as_of_date, lookback_days=lookback_days
        )
        xlsx = Path(res["excel_path"])
        return f"{src}_{xlsx.name}", xlsx.read_bytes()

    with tempfile.TemporaryDirectory() as tmp:
        res = export_mis_reports(
            db_path=target,
            output_dir=Path(tmp),
            as_of_date=as_of_date,
            lookback_days=lookback_days,
        )
        xlsx = Path(res["excel_path"])
        result = (f"{src}_{xlsx.name}", xlsx.read_bytes())
        with _CACHE_LOCK:
            if len(_EXCEL_CACHE) > 8:
                _EXCEL_CACHE.clear()
            _EXCEL_CACHE[cache_key] = result
        return result
