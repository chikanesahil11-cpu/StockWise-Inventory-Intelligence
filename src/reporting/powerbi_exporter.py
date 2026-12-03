"""Power BI Star-Schema dataset & SQL view exporter for StockWise."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
import sqlite3

from config.settings import DATABASE_PATH, POWERBI_DATA_DIR, SQL_DIR
from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.advanced_reorder import generate_advanced_reorder_recommendations
from src.analytics.common import resolve_as_of_date
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.database.connection import get_connection
from src.utils.logger import get_logger

logger = get_logger(__name__)

STAR_SCHEMA_VIEWS_SQL: Path = SQL_DIR / "star_schema_views.sql"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict | tuple]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            if isinstance(row, dict):
                writer.writerow({k: row.get(k) for k in fieldnames})
            else:
                writer.writerow(dict(zip(fieldnames, row)))
    return len(rows)


def apply_star_schema_views(
    conn: sqlite3.Connection,
    views_sql_path: Path = STAR_SCHEMA_VIEWS_SQL,
) -> None:
    """Create or replace Power BI star-schema reporting views in SQLite."""
    if not views_sql_path.exists():
        raise FileNotFoundError(f"Star-schema views SQL file not found: {views_sql_path}")
    sql_text = views_sql_path.read_text(encoding="utf-8")
    conn.executescript(sql_text)
    conn.commit()
    logger.info("Applied Power BI star-schema views from %s", views_sql_path)


def export_powerbi_star_schema(
    db_path: Path | str = DATABASE_PATH,
    output_dir: Path | str = POWERBI_DATA_DIR,
    as_of_date: str | date | None = None,
) -> dict[str, int]:
    """Export Power BI-ready star-schema CSV tables and apply SQLite views.

    Returns:
        Dictionary mapping exported filename -> row count.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = get_connection(db_path)
    try:
        apply_star_schema_views(conn)
        target_date = resolve_as_of_date(conn, as_of_date)

        exported_counts: dict[str, int] = {}

        # 1. Dimensions directly from star-schema views + analytics enrichments
        dim_queries = {
            "dim_date.csv": "SELECT * FROM vw_dim_date ORDER BY date_key;",
            "dim_warehouse.csv": "SELECT * FROM vw_dim_warehouse ORDER BY warehouse_id;",
        }
        for fname, sql in dim_queries.items():
            cur = conn.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = [dict(r) for r in cur.fetchall()]
            exported_counts[fname] = _write_csv(out_dir / fname, cols, rows)

        # dim_product enriched with ABC classification
        abc = classify_abc_inventory(conn, end_date=target_date)
        abc_by_pid = {item["product_id"]: item for item in abc["items"]}
        prod_cur = conn.execute("SELECT * FROM vw_dim_product ORDER BY product_id;")
        prod_cols = [d[0] for d in prod_cur.description] + [
            "abc_class",
            "annual_consumption_units",
            "annual_consumption_value",
        ]
        prod_rows: list[dict] = []
        for r in prod_cur.fetchall():
            d = dict(r)
            abc_info = abc_by_pid.get(d["product_id"], {})
            d["abc_class"] = abc_info.get("abc_class", "ZERO_CONSUMPTION")
            d["annual_consumption_units"] = abc_info.get("consumption_units", 0)
            d["annual_consumption_value"] = abc_info.get("consumption_value", 0.0)
            prod_rows.append(d)
        exported_counts["dim_product.csv"] = _write_csv(out_dir / "dim_product.csv", prod_cols, prod_rows)

        # dim_supplier enriched with composite scorecard metrics
        scorecard = {s["supplier_id"]: s for s in get_supplier_scorecard(conn, as_of_date=target_date)}
        sup_cur = conn.execute("SELECT * FROM vw_dim_supplier ORDER BY supplier_id;")
        sup_cols = [d[0] for d in sup_cur.description] + [
            "completed_po_count",
            "otd_rate_pct",
            "fill_rate_pct",
            "avg_delay_days",
            "delay_penalty_score",
            "composite_score",
            "performance_tier",
        ]
        sup_rows: list[dict] = []
        for r in sup_cur.fetchall():
            d = dict(r)
            sc = scorecard.get(d["supplier_id"], {})
            d["completed_po_count"] = sc.get("completed_po_count", 0)
            d["otd_rate_pct"] = sc.get("otd_rate_pct")
            d["fill_rate_pct"] = sc.get("fill_rate_pct")
            d["avg_delay_days"] = sc.get("avg_delay_days")
            d["delay_penalty_score"] = sc.get("delay_penalty_score")
            d["composite_score"] = sc.get("composite_score")
            d["performance_tier"] = sc.get("performance_tier", "INSUFFICIENT_HISTORY")
            sup_rows.append(d)
        exported_counts["dim_supplier.csv"] = _write_csv(out_dir / "dim_supplier.csv", sup_cols, sup_rows)

        # 2. Core operational Fact tables
        fact_queries = {
            "fact_inventory_snapshots.csv": (
                "SELECT * FROM vw_fact_inventory_snapshots WHERE snapshot_date <= ? ORDER BY snapshot_date, warehouse_id, product_id;",
                (target_date,),
            ),
            "fact_sales.csv": (
                "SELECT * FROM vw_fact_sales WHERE sale_date <= ? ORDER BY sale_date, sale_id;",
                (target_date,),
            ),
            "fact_purchase_orders.csv": (
                "SELECT * FROM vw_fact_purchase_orders WHERE order_date <= ? ORDER BY order_date, po_item_id;",
                (target_date,),
            ),
        }
        for fname, (sql, params) in fact_queries.items():
            cur = conn.execute(sql, params)
            cols = [d[0] for d in cur.description]
            rows = [dict(r) for r in cur.fetchall()]
            exported_counts[fname] = _write_csv(out_dir / fname, cols, rows)

        # 3. Fact: Reorder Recommendations (combines MVP + Advanced comparison)
        adv_rows = generate_advanced_reorder_recommendations(conn, as_of_date=target_date)
        comp = compare_reorder_scenarios(conn, as_of_date=target_date)
        comp_by_pair = {(d["warehouse_code"], d["sku"]): d for d in comp["detail"]}
        date_key = int(target_date.replace("-", ""))

        reorder_fact_rows: list[dict] = []
        for a in adv_rows:
            c = comp_by_pair[(a["warehouse_code"], a["sku"])]
            reorder_fact_rows.append(
                {
                    "date_key": date_key,
                    "as_of_date": a["as_of_date"],
                    "warehouse_id": a["warehouse_id"],
                    "product_id": a["product_id"],
                    "primary_supplier_id": a["primary_supplier_id"],
                    "on_hand_units": a["on_hand_units"],
                    "reserved_units": a["reserved_units"],
                    "available_units": a["available_units"],
                    "open_po_units": a["open_po_units"],
                    "overdue_open_po_units": a["overdue_open_po_units"],
                    "inventory_position_units": a["inventory_position_units"],
                    "inventory_position_excl_overdue_units": a["inventory_position_excl_overdue_units"],
                    "avg_daily_demand": a["avg_daily_demand"],
                    "demand_std_dev": a["demand_std_dev"],
                    "effective_lead_time_days": a["effective_lead_time_days"],
                    "lead_time_std_dev": a["lead_time_std_dev"],
                    "mvp_safety_stock_units": c["mvp_safety_stock_units"],
                    "adv_safety_stock_units": a["statistical_safety_stock_units"],
                    "mvp_rop_units": c["mvp_rop_units"],
                    "adv_rop_units": a["reorder_point_units"],
                    "mvp_suggested_order_qty": c["mvp_suggested_order_qty"],
                    "adv_suggested_order_qty": a["suggested_order_qty"],
                    "mvp_estimated_order_cost": c["mvp_estimated_order_cost"],
                    "adv_estimated_order_cost": a["estimated_order_cost"],
                    "mvp_action": c["mvp_action"],
                    "adv_action": a["recommended_action"],
                    "difference_reason": c["difference_reason"],
                }
            )
        reorder_cols = list(reorder_fact_rows[0].keys()) if reorder_fact_rows else [
            "date_key", "as_of_date", "warehouse_id", "product_id", "primary_supplier_id"
        ]
        exported_counts["fact_reorder_recommendations.csv"] = _write_csv(
            out_dir / "fact_reorder_recommendations.csv", reorder_cols, reorder_fact_rows
        )

        logger.info("Power BI star-schema export complete to %s: %s", out_dir, exported_counts)
        return exported_counts
    finally:
        conn.close()


if __name__ == "__main__":
    counts = export_powerbi_star_schema()
    print("Exported Power BI Star-Schema tables:", counts)
