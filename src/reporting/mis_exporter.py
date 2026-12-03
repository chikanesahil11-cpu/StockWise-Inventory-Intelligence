"""Automated Excel (.xlsx) and CSV MIS Report Exporter for StockWise."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config.settings import DATABASE_PATH, DEFAULT_DEMAND_LOOKBACK_DAYS, MIS_REPORTS_DIR
from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.demand_trends import analyze_demand_trends
from src.analytics.fifo_ageing import compute_fifo_ageing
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
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.stock_ageing import get_potential_dead_stock
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.analytics.warehouse_performance import get_warehouse_performance
from src.database.connection import get_connection
from src.utils.logger import get_logger

logger = get_logger(__name__)

# Styling palette
HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
TOTAL_FILL = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
TOTAL_FONT = Font(color="1F4E78", bold=True, size=10)
TITLE_FONT = Font(color="1F4E78", bold=True, size=13)
NOTE_FONT = Font(italic=True, color="595959", size=9)
THIN_BORDER = Border(
    top=Side(style="thin", color="BFBFBF"),
    bottom=Side(style="double", color="1F4E78"),
)

# Conditional formatting fills/fonts
RED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
RED_FONT = Font(color="9C0006", bold=True)
AMBER_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
AMBER_FONT = Font(color="9C6500", bold=True)
GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
GREEN_FONT = Font(color="006100", bold=True)

# Business-friendly display labels
DISPLAY_LABELS: dict[str, str] = {
    "as_of_date": "As-Of Date",
    "start_date": "Period Start Date",
    "end_date": "Period End Date",
    "period_days": "Period Days",
    "snapshot_days": "Snapshot Days",
    "warehouse_id": "Warehouse ID",
    "warehouse_code": "Warehouse Code",
    "warehouse_name": "Warehouse Name",
    "region": "Region",
    "category": "Category",
    "sku": "SKU",
    "product_name": "Product Name",
    "rank": "Rank",
    "sku_count": "SKU Count",
    "active_sku_count": "Active SKUs",
    "warehouse_sku_pairs": "Warehouse-SKU Pairs",
    "on_hand_units": "On-Hand Units",
    "closing_on_hand_units": "Closing On-Hand Units",
    "reserved_units": "Reserved Units",
    "closing_reserved_units": "Closing Reserved Units",
    "available_units": "Available Units",
    "closing_available_units": "Closing Available Units",
    "open_po_units": "Open PO Units",
    "inventory_position_units": "Inventory Position Units",
    "inventory_value": "Inventory Value",
    "closing_inventory_value": "Closing Inventory Value",
    "stock_value": "Stock Value",
    "zero_available_pairs": "Zero-Available Pairs",
    "availability_stockout_rate_pct": "Availability Stockout Rate (%)",
    "physical_stockout_rate_pct": "Physical Stockout Rate (%)",
    "period_availability_stockout_rate_pct": "Period Availability Stockout (%)",
    "period_physical_stockout_rate_pct": "Period Physical Stockout (%)",
    "avg_daily_demand": "Avg Daily Demand (Units/Day)",
    "demand_std_dev": "Demand Std Dev",
    "effective_lead_time_days": "Effective Lead Time (Days)",
    "mvp_rop_units": "MVP Reorder Point",
    "adv_rop_units": "Advanced Reorder Point (Z=1.65)",
    "rop_diff_units": "ROP Diff (Adv - MVP)",
    "mvp_suggested_order_qty": "MVP Suggested Order Qty",
    "adv_suggested_order_qty": "Adv Suggested Order Qty",
    "order_qty_diff": "Order Qty Diff (Adv - MVP)",
    "mvp_estimated_order_cost": "MVP Est. Order Cost",
    "adv_estimated_order_cost": "Adv Est. Order Cost",
    "order_cost_diff": "Order Cost Diff (Adv - MVP)",
    "mvp_action": "MVP Action",
    "adv_action": "Advanced Action",
    "difference_reason": "Scenario Difference Reason",
    "ageing_bucket": "Ageing Bucket",
    "ageing_bucket_approx": "Approx. Ageing Bucket",
    "fifo_units": "FIFO Units",
    "approx_last_receipt_units": "Approx. Last-Receipt Units",
    "unit_diff_fifo_minus_approx": "Unit Diff (FIFO - Approx)",
    "fifo_value": "FIFO Value",
    "approx_last_receipt_value": "Approx. Last-Receipt Value",
    "value_diff_fifo_minus_approx": "Value Diff (FIFO - Approx)",
    "last_receipt_date": "Last Receipt Date",
    "days_since_last_receipt": "Days Since Last Receipt",
    "abc_class": "ABC Class",
    "sku_share_pct": "SKU Share (%)",
    "consumption_units": "Annual Consumption Units",
    "consumption_value": "Annual Consumption Value",
    "consumption_value_share_pct": "Consumption Value Share (%)",
    "inventory_value_share_pct": "Inventory Value Share (%)",
    "value_share_pct": "Value Share (%)",
    "cumulative_value_pct": "Cumulative Value Share (%)",
    "demand_classification": "Demand Classification",
    "trend_classification": "Trend Classification",
    "prior_observed_demand_units": "Prior Observed Demand (Units)",
    "recent_observed_demand_units": "Recent Observed Demand (Units)",
    "recent_shipped_units": "Recent Shipped Units",
    "recent_unfulfilled_units": "Recent Unfulfilled Units",
    "recent_avg_daily_shipped": "Recent Avg Daily Shipped",
    "recent_zero_available_days": "Recent Zero-Avail Days",
    "in_stock_daily_shipped_rate": "In-Stock Daily Shipped Rate",
    "observed_demand_change_pct": "Observed Demand Change (%)",
    "closing_stock_value": "Closing Stock Value",
    "pair_count": "Warehouse-SKU Pairs",
    "pair_share_pct": "Share of Pairs (%)",
    "supplier_code": "Supplier Code",
    "supplier_name": "Supplier Name",
    "country": "Country",
    "promised_lead_time_days": "Promised Lead Time (Days)",
    "completed_po_count": "Completed POs",
    "active_open_po_count": "Open POs",
    "overdue_open_po_count": "Overdue Open POs",
    "otd_rate_pct": "OTD Rate (%)",
    "fill_rate_pct": "Fill Rate (%)",
    "avg_delay_days": "Avg Delay (Days)",
    "delay_penalty_score": "Delay Penalty Score",
    "composite_score": "Composite Score (0-100)",
    "performance_tier": "Performance Tier",
    "shipped_units": "Shipped Units",
    "unfulfilled_units": "Unfulfilled Units",
    "unit_fill_rate_pct": "Unit Fill Rate (%)",
    "shipped_revenue": "Shipped Revenue",
    "shipped_cogs": "Shipped COGS",
    "cogs": "COGS",
    "avg_inventory_value": "Avg Daily Inventory Value",
    "period_turnover": "Period Turnover (x)",
    "annualized_turnover": "Annualized Turnover (x/yr)",
    "dio_days": "DIO (Days)",
}


def _col_format(col_name: str) -> str:
    """Return Excel number_format string for a given column key."""
    c = col_name.lower()
    if c.endswith("_pct") or "pct" in c:
        return "0.00%"
    if "date" in c:
        return "yyyy-mm-dd"
    if any(tok in c for tok in ("avg_daily", "std_dev", "turnover", "rate")):
        return "#,##0.0000" if "avg_daily" in c or "period_turnover" in c else "#,##0.00"
    if any(tok in c for tok in ("value", "cost", "cogs", "revenue", "score", "rop", "delay_days", "lead_time", "dio")):
        return "#,##0.00"
    if any(tok in c for tok in ("units", "qty", "count", "pairs", "skus", "rank", "days")):
        return "#,##0"
    return "General"


def _write_csv_rows(path: Path, rows: list[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return 0
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def _format_cell_value(val: Any, num_fmt: str) -> Any:
    """Normalize raw Python values for native Excel typing (dates, percentages, numbers)."""
    if val is None:
        return None
    if isinstance(val, str) and val.startswith("="):
        return val
    if num_fmt == "yyyy-mm-dd" and isinstance(val, str):
        try:
            return date.fromisoformat(val)
        except ValueError:
            return val
    if num_fmt == "0.00%" and isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val) / 100.0
    if isinstance(val, (dict, list)):
        return str(val)
    return val


def _append_table_to_sheet(
    ws: Any,
    title: str,
    rows: list[dict],
    columns: list[str] | None = None,
    start_row: int = 1,
    subtitle: str | None = None,
    freeze_header: bool = False,
    apply_autofilter: bool = False,
    sum_columns: set[str] | None = None,
    avg_columns: set[str] | None = None,
    formula_cells: dict[str, str] | None = None,
    custom_labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Write a titled, formatted table and return metadata (rows, column letters)."""
    ws.cell(row=start_row, column=1, value=title).font = TITLE_FONT
    cur_row = start_row + 1
    if subtitle:
        ws.cell(row=cur_row, column=1, value=subtitle).font = NOTE_FONT
        cur_row += 1

    if not rows:
        ws.cell(row=cur_row, column=1, value="No records.").font = NOTE_FONT
        return {
            "header_row": None,
            "data_start": None,
            "data_end": None,
            "total_row": None,
            "next_row": cur_row + 2,
            "col_letters": {},
        }

    cols = columns or list(rows[0].keys())
    labels = custom_labels or DISPLAY_LABELS
    col_letters = {c: get_column_letter(idx) for idx, c in enumerate(cols, start=1)}

    header_row = cur_row
    for idx, col_name in enumerate(cols, start=1):
        label = labels.get(col_name, col_name.replace("_", " ").title())
        cell = ws.cell(row=header_row, column=idx, value=label)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[header_row].height = 24
    cur_row += 1

    data_start = cur_row
    for row in rows:
        for idx, col_name in enumerate(cols, start=1):
            fmt = _col_format(col_name)
            raw_val = row.get(col_name)
            cell_val = _format_cell_value(raw_val, fmt)
            cell = ws.cell(row=cur_row, column=idx, value=cell_val)
            if isinstance(cell_val, str) and cell_val.startswith("="):
                cell.number_format = row.get("_formula_fmt", fmt)
            elif cell_val is not None and fmt != "General":
                cell.number_format = fmt
        cur_row += 1
    data_end = cur_row - 1

    total_row: int | None = None
    if sum_columns or avg_columns or formula_cells:
        total_row = cur_row
        ws.cell(row=total_row, column=1, value="Total / Summary").font = TOTAL_FONT
        for idx, col_name in enumerate(cols, start=1):
            cell = ws.cell(row=total_row, column=idx)
            cell.fill = TOTAL_FILL
            cell.font = TOTAL_FONT
            cell.border = THIN_BORDER
            col_ltr = col_letters[col_name]
            fmt = _col_format(col_name)
            if formula_cells and col_name in formula_cells:
                cell.value = formula_cells[col_name].format(r_start=data_start, r_end=data_end, r=total_row)
                cell.number_format = fmt
            elif sum_columns and col_name in sum_columns:
                cell.value = f"=SUM({col_ltr}{data_start}:{col_ltr}{data_end})"
                cell.number_format = fmt
            elif avg_columns and col_name in avg_columns:
                cell.value = f"=AVERAGE({col_ltr}{data_start}:{col_ltr}{data_end})"
                cell.number_format = fmt
        cur_row += 1

    if freeze_header:
        ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    if apply_autofilter:
        last_col_ltr = col_letters[cols[-1]]
        ws.auto_filter.ref = f"A{header_row}:{last_col_ltr}{data_end}"

    for idx, col_name in enumerate(cols, start=1):
        hdr_len = len(labels.get(col_name, col_name))
        sample_max = max(
            [hdr_len]
            + [len(str(r.get(col_name, ""))) for r in rows[:200] if not str(r.get(col_name, "")).startswith("=")]
        )
        cur_w = ws.column_dimensions[col_letters[col_name]].width or 0
        ws.column_dimensions[col_letters[col_name]].width = max(cur_w, min(max(sample_max + 4, 13), 38))

    return {
        "header_row": header_row,
        "data_start": data_start,
        "data_end": data_end,
        "total_row": total_row,
        "next_row": cur_row + 2,
        "col_letters": col_letters,
    }


def _apply_status_cf(ws: Any, cell_range: str, rules: list[tuple[str, PatternFill, Font]]) -> None:
    """Attach equality-based conditional formatting rules to a target cell range."""
    for target_text, fill, font in rules:
        ws.conditional_formatting.add(
            cell_range,
            CellIsRule(operator="equal", formula=[f'"{target_text}"'], fill=fill, font=font),
        )


def export_mis_reports(
    db_path: Path | str = DATABASE_PATH,
    output_dir: Path | str = MIS_REPORTS_DIR,
    as_of_date: str | date | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
) -> dict[str, Any]:
    """Generate formatted Excel (.xlsx) workbook and CSV MIS exports."""
    out_dir = Path(output_dir)
    csv_dir = out_dir / "csv"
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_dir.mkdir(parents=True, exist_ok=True)

    conn = get_connection(db_path)
    try:
        overview = get_inventory_overview_summary(conn, as_of_date=as_of_date)
        wh_overview = get_inventory_by_warehouse(conn, as_of_date=overview.as_of_date)
        cat_overview = get_inventory_by_category(conn, as_of_date=overview.as_of_date)
        fifo = compute_fifo_ageing(conn, as_of_date=overview.as_of_date)
        dead_stock = get_potential_dead_stock(conn, as_of_date=overview.as_of_date, lookback_days=lookback_days)
        comp_turn = get_company_turnover(conn, end_date=overview.as_of_date, lookback_days=lookback_days)
        wh_turn = get_turnover_by_warehouse(conn, end_date=overview.as_of_date, lookback_days=lookback_days)
        cat_turn = get_turnover_by_category(conn, end_date=overview.as_of_date, lookback_days=lookback_days)
        abc = classify_abc_inventory(conn, end_date=overview.as_of_date)
        trends = analyze_demand_trends(conn, as_of_date=overview.as_of_date, window_days=lookback_days)
        scorecard = get_supplier_scorecard(conn, as_of_date=overview.as_of_date)
        wh_perf = get_warehouse_performance(conn, end_date=overview.as_of_date, lookback_days=lookback_days)
        reorder_comp = compare_reorder_scenarios(conn, as_of_date=overview.as_of_date, lookback_days=lookback_days)
    finally:
        conn.close()

    as_of = overview.as_of_date
    csum = reorder_comp["summary"]
    fifo_rec = fifo["reconciliation"]
    p_days = comp_turn["period_days"]

    # Export raw CSV tables
    csv_counts = {
        "inventory_by_warehouse.csv": _write_csv_rows(csv_dir / "inventory_by_warehouse.csv", wh_overview),
        "inventory_by_category.csv": _write_csv_rows(csv_dir / "inventory_by_category.csv", cat_overview),
        "ageing_fifo_vs_approx.csv": _write_csv_rows(csv_dir / "ageing_fifo_vs_approx.csv", fifo["comparison_vs_approximate"]),
        "potential_dead_stock.csv": _write_csv_rows(csv_dir / "potential_dead_stock.csv", dead_stock),
        "turnover_by_warehouse.csv": _write_csv_rows(csv_dir / "turnover_by_warehouse.csv", wh_turn),
        "turnover_by_category.csv": _write_csv_rows(csv_dir / "turnover_by_category.csv", cat_turn),
        "abc_classification.csv": _write_csv_rows(csv_dir / "abc_classification.csv", abc["items"]),
        "demand_trends.csv": _write_csv_rows(csv_dir / "demand_trends.csv", trends["items"]),
        "supplier_scorecard.csv": _write_csv_rows(csv_dir / "supplier_scorecard.csv", scorecard),
        "warehouse_performance.csv": _write_csv_rows(csv_dir / "warehouse_performance.csv", wh_perf),
        "reorder_scenario_comparison.csv": _write_csv_rows(csv_dir / "reorder_scenario_comparison.csv", reorder_comp["detail"]),
    }

    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: Executive Summary (formulas + Category chart)
    # ------------------------------------------------------------------
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"

    kpi_rows = [
        {"Metric": "As-Of Snapshot Date", "Value": date.fromisoformat(as_of), "Notes": "100% Synthetic Dataset (seed=42)", "_formula_fmt": "yyyy-mm-dd"},
        {"Metric": "Active (Warehouse, SKU) Pairs", "Value": overview.active_warehouse_sku_pairs, "Notes": "3 warehouses x 90 SKUs"},
        {"Metric": "Total On-Hand Units", "Value": overview.total_on_hand_units, "Notes": "Reconciled to stock_movements ledger"},
        {"Metric": "Total Reserved Units", "Value": overview.total_reserved_units, "Notes": "Active order allocations"},
        {"Metric": "Total Available-to-Sell Units", "Value": "=B6-B7", "Notes": "Formula: On-Hand minus Reserved", "_formula_fmt": "#,##0"},
        {"Metric": "Remaining Open PO Units", "Value": overview.total_open_po_units, "Notes": "OPEN + PARTIAL PO balances"},
        {"Metric": "Inventory Position Units", "Value": "=B6+B9-B7", "Notes": "Formula: On-Hand + Open PO - Reserved", "_formula_fmt": "#,##0"},
        {"Metric": "Total Inventory Valuation", "Value": overview.total_inventory_value, "Notes": "Fixed unit_cost basis"},
        {"Metric": "Zero-Available Pairs", "Value": overview.zero_available_pairs, "Notes": "Pairs with available_units = 0"},
        {"Metric": "Zero-On-Hand Pairs", "Value": overview.zero_on_hand_pairs, "Notes": "Pairs with physical on_hand_units = 0"},
        {"Metric": "Availability Stockout Rate (%)", "Value": "=IF(B5>0,B12/B5,\"\")", "Notes": "Formula: Zero-Available Pairs / Active Pairs", "_formula_fmt": "0.00%"},
        {"Metric": "Physical Stockout Rate (%)", "Value": "=IF(B5>0,B13/B5,\"\")", "Notes": "Formula: Zero-On-Hand Pairs / Active Pairs", "_formula_fmt": "0.00%"},
        {"Metric": f"COGS ({lookback_days}d)", "Value": comp_turn["cogs"], "Notes": "Shipped quantities only"},
        {"Metric": f"Average Daily Inventory ({lookback_days}d)", "Value": comp_turn["avg_inventory_value"], "Notes": "Mean of daily snapshots"},
        {"Metric": f"Period Inventory Turnover ({lookback_days}d)", "Value": "=IF(B17>0,B16/B17,\"\")", "Notes": "Formula: COGS / Average Daily Inventory", "_formula_fmt": "0.0000"},
        {"Metric": f"Annualized Turnover ({lookback_days}d)", "Value": f"=IF(B18<>\"\",B18*(365/{p_days}),\"\")", "Notes": "Formula: Period ITR * (365 / Period Days)", "_formula_fmt": "0.00"},
        {"Metric": f"DIO (Days, {lookback_days}d)", "Value": f"=IF(AND(B18<>\"\",B18>0),{p_days}/B18,\"\")", "Notes": "Formula: Period Days / Period ITR", "_formula_fmt": "#,##0.00"},
        {"Metric": "FIFO Ledger Reconciliation Passed", "Value": str(fifo_rec["reconciliation_passed"]), "Notes": f"Reconciled {fifo_rec['reconciled_pairs']} pairs"},
        {"Metric": "MVP Reorder Count / Order Cost", "Value": f"{csum['mvp_reorder_count']} pairs / {csum['mvp_total_order_cost']:,.2f}", "Notes": "7-day deterministic safety buffer"},
        {"Metric": "Advanced Reorder Count / Order Cost", "Value": f"{csum['adv_reorder_count']} pairs / {csum['adv_total_order_cost']:,.2f}", "Notes": "Statistical safety stock (Z=1.65)"},
    ]
    exec_meta = _append_table_to_sheet(
        ws_exec,
        title="StockWise — Executive MIS Summary",
        subtitle="SYNTHETIC DATA NOTICE: All metrics below are calculated strictly from synthetic data (seed=42).",
        rows=kpi_rows,
        columns=["Metric", "Value", "Notes"],
        start_row=1,
        freeze_header=True,
    )
    for r_idx in range(exec_meta["data_start"], exec_meta["data_end"] + 1):
        val = ws_exec.cell(r_idx, 2).value
        if isinstance(val, date):
            ws_exec.cell(r_idx, 2).number_format = "yyyy-mm-dd"
        elif isinstance(val, int) and not isinstance(val, bool):
            ws_exec.cell(r_idx, 2).number_format = "#,##0"
        elif isinstance(val, float):
            ws_exec.cell(r_idx, 2).number_format = "#,##0.00"

    cat_meta = _append_table_to_sheet(
        ws_exec,
        title="Inventory Overview by Category",
        rows=cat_overview,
        columns=[
            "as_of_date", "category", "sku_count", "warehouse_sku_pairs",
            "on_hand_units", "reserved_units", "available_units",
            "open_po_units", "inventory_position_units", "inventory_value", "zero_available_pairs",
        ],
        start_row=exec_meta["next_row"],
        apply_autofilter=True,
        sum_columns={
            "sku_count", "warehouse_sku_pairs", "on_hand_units", "reserved_units",
            "available_units", "open_po_units", "inventory_position_units",
            "inventory_value", "zero_available_pairs",
        },
    )

    if cat_meta["data_start"] is not None:
        chart_cat = BarChart()
        chart_cat.title = "Closing Inventory Value by Category"
        chart_cat.y_axis.title = "Inventory Value"
        chart_cat.legend = None
        val_col = list(cat_meta["col_letters"].keys()).index("inventory_value") + 1
        cat_col = list(cat_meta["col_letters"].keys()).index("category") + 1
        data_ref = Reference(ws_exec, min_col=val_col, min_row=cat_meta["header_row"], max_row=cat_meta["data_end"])
        cats_ref = Reference(ws_exec, min_col=cat_col, min_row=cat_meta["data_start"], max_row=cat_meta["data_end"])
        chart_cat.add_data(data_ref, titles_from_data=True)
        chart_cat.set_categories(cats_ref)
        chart_cat.width = 16
        chart_cat.height = 10
        ws_exec.add_chart(chart_cat, "E3")

    # ------------------------------------------------------------------
    # Sheet 2: Reorder Action Plan (formulas + AutoFilter + CF)
    # ------------------------------------------------------------------
    ws_reorder = wb.create_sheet("Reorder Action Plan")
    action_rows_src = [
        r for r in reorder_comp["detail"]
        if r["mvp_needs_reorder"]
        or r["adv_needs_reorder"]
        or r["mvp_action"] == "EXPEDITE_OVERDUE_PO"
        or r["adv_action"] == "EXPEDITE_OVERDUE_PO"
    ]
    selected_reorder_rows = action_rows_src or reorder_comp["detail"][:25]
    reorder_cols = [
        "warehouse_code", "sku", "category", "avg_daily_demand", "demand_std_dev",
        "effective_lead_time_days", "inventory_position_units",
        "mvp_rop_units", "adv_rop_units", "rop_diff_units",
        "mvp_suggested_order_qty", "adv_suggested_order_qty", "order_qty_diff",
        "mvp_estimated_order_cost", "adv_estimated_order_cost", "order_cost_diff",
        "mvp_action", "adv_action", "difference_reason",
    ]
    re_rows_with_formulas: list[dict] = []
    for idx_r, row in enumerate(selected_reorder_rows, start=4):
        d = dict(row)
        d["rop_diff_units"] = f"=I{idx_r}-H{idx_r}"
        d["order_qty_diff"] = f"=L{idx_r}-K{idx_r}"
        d["order_cost_diff"] = f"=O{idx_r}-N{idx_r}"
        re_rows_with_formulas.append(d)

    re_meta = _append_table_to_sheet(
        ws_reorder,
        title="Replenishment Action Plan (MVP vs. Statistical Z=1.65)",
        subtitle="Includes items needing reorder or overdue PO expedition; variance columns and totals use Excel formulas.",
        rows=re_rows_with_formulas,
        columns=reorder_cols,
        freeze_header=True,
        apply_autofilter=True,
        sum_columns={
            "mvp_suggested_order_qty", "adv_suggested_order_qty", "order_qty_diff",
            "mvp_estimated_order_cost", "adv_estimated_order_cost", "order_cost_diff",
        },
    )
    if re_meta["data_start"] is not None:
        for col_key in ("mvp_action", "adv_action"):
            ltr = re_meta["col_letters"][col_key]
            _apply_status_cf(
                ws_reorder,
                f"{ltr}{re_meta['data_start']}:{ltr}{re_meta['data_end']}",
                [
                    ("REORDER_URGENT_STOCKOUT", RED_FILL, RED_FONT),
                    ("REORDER_URGENT_BELOW_SAFETY", RED_FILL, RED_FONT),
                    ("EXPEDITE_OVERDUE_PO", AMBER_FILL, AMBER_FONT),
                    ("REORDER_STANDARD", GREEN_FILL, GREEN_FONT),
                ],
            )

    # ------------------------------------------------------------------
    # Sheet 3: Stock Ageing (FIFO vs Approx + Dead Stock + CF + Chart)
    # ------------------------------------------------------------------
    ws_age = wb.create_sheet("Stock Ageing")
    age_rows_with_formulas: list[dict] = []
    for idx_r, row in enumerate(fifo["comparison_vs_approximate"], start=4):
        d = dict(row)
        d["unit_diff_fifo_minus_approx"] = f"=B{idx_r}-C{idx_r}"
        d["value_diff_fifo_minus_approx"] = f"=E{idx_r}-F{idx_r}"
        age_rows_with_formulas.append(d)

    age_meta = _append_table_to_sheet(
        ws_age,
        title="FIFO Batch Ageing vs. Approximate Last-Receipt Ageing",
        subtitle=(
            f"FIFO proxy units: {fifo_rec['proxy_source_units']}. "
            "Approximate method resets age on newest receipt and is not FIFO."
        ),
        rows=age_rows_with_formulas,
        columns=[
            "ageing_bucket", "fifo_units", "approx_last_receipt_units", "unit_diff_fifo_minus_approx",
            "fifo_value", "approx_last_receipt_value", "value_diff_fifo_minus_approx",
        ],
        freeze_header=True,
        apply_autofilter=not bool(dead_stock),
        sum_columns={
            "fifo_units", "approx_last_receipt_units", "unit_diff_fifo_minus_approx",
            "fifo_value", "approx_last_receipt_value", "value_diff_fifo_minus_approx",
        },
    )
    if age_meta["data_start"] is not None:
        ltr_b = age_meta["col_letters"]["ageing_bucket"]
        _apply_status_cf(
            ws_age,
            f"{ltr_b}{age_meta['data_start']}:{ltr_b}{age_meta['data_end']}",
            [
                ("180+ Days (Critical)", RED_FILL, RED_FONT),
                ("91-180 Days (High Risk)", AMBER_FILL, AMBER_FONT),
            ],
        )
        chart_age = BarChart()
        chart_age.title = "Stock Valuation: FIFO vs. Approximate Ageing"
        chart_age.y_axis.title = "Stock Value"
        val_ref = Reference(ws_age, min_col=5, max_col=6, min_row=age_meta["header_row"], max_row=age_meta["data_end"])
        cats_ref = Reference(ws_age, min_col=1, min_row=age_meta["data_start"], max_row=age_meta["data_end"])
        chart_age.add_data(val_ref, titles_from_data=True)
        chart_age.set_categories(cats_ref)
        chart_age.width = 16
        chart_age.height = 10
        ws_age.add_chart(chart_age, "I3")

    dead_meta = _append_table_to_sheet(
        ws_age,
        title="Potential Dead Stock Candidates (Zero Shipped in Lookback & >=90d Age)",
        rows=dead_stock,
        columns=[
            "warehouse_code", "sku", "product_name", "category", "on_hand_units",
            "stock_value", "last_receipt_date", "days_since_last_receipt", "ageing_bucket_approx",
        ],
        start_row=age_meta["next_row"],
        apply_autofilter=bool(dead_stock),
        sum_columns={"on_hand_units", "stock_value"},
    )
    if dead_meta["data_start"] is not None:
        ltr_ab = dead_meta["col_letters"]["ageing_bucket_approx"]
        _apply_status_cf(
            ws_age,
            f"{ltr_ab}{dead_meta['data_start']}:{ltr_ab}{dead_meta['data_end']}",
            [
                ("180+ Days (Critical)", RED_FILL, RED_FONT),
                ("91-180 Days (High Risk)", AMBER_FILL, AMBER_FONT),
            ],
        )

    # ------------------------------------------------------------------
    # Sheet 4: ABC & Demand Trends (ABC Summary + Demand Summary + Demand Detail + ABC Detail)
    # ------------------------------------------------------------------
    ws_abc = wb.create_sheet("ABC & Demand Trends")
    abc_sum_meta = _append_table_to_sheet(
        ws_abc,
        title="ABC Classification Summary (Annual Consumption Value)",
        rows=abc["summary_by_class"],
        columns=[
            "abc_class", "sku_count", "sku_share_pct", "consumption_units",
            "consumption_value", "consumption_value_share_pct",
            "closing_inventory_value", "inventory_value_share_pct",
        ],
        freeze_header=True,
        sum_columns={"sku_count", "consumption_units", "consumption_value", "closing_inventory_value"},
        formula_cells={
            "sku_share_pct": "=SUM(C{r_start}:C{r_end})",
            "consumption_value_share_pct": "=SUM(F{r_start}:F{r_end})",
            "inventory_value_share_pct": "=SUM(H{r_start}:H{r_end})",
        },
    )

    demand_val_by_cls: dict[str, float] = {}
    for item in trends["items"]:
        dc = item["demand_classification"]
        demand_val_by_cls[dc] = demand_val_by_cls.get(dc, 0.0) + float(item["closing_stock_value"])
    total_pairs_trends = len(trends["items"])
    demand_summary_rows: list[dict] = []
    for cls_name, cnt in trends["demand_classification_counts"].items():
        demand_summary_rows.append(
            {
                "Metric Group": "Demand Classification",
                "Classification": cls_name,
                "pair_count": cnt,
                "pair_share_pct": round(cnt * 100.0 / total_pairs_trends, 2) if total_pairs_trends else 0.0,
                "closing_stock_value": round(demand_val_by_cls.get(cls_name, 0.0), 2),
            }
        )
    trend_val_by_cls: dict[str, float] = {}
    for item in trends["items"]:
        tc = item["trend_classification"]
        trend_val_by_cls[tc] = trend_val_by_cls.get(tc, 0.0) + float(item["closing_stock_value"])
    for cls_name, cnt in trends["trend_classification_counts"].items():
        demand_summary_rows.append(
            {
                "Metric Group": "Trend Classification (90d vs Prior 90d)",
                "Classification": cls_name,
                "pair_count": cnt,
                "pair_share_pct": round(cnt * 100.0 / total_pairs_trends, 2) if total_pairs_trends else 0.0,
                "closing_stock_value": round(trend_val_by_cls.get(cls_name, 0.0), 2),
            }
        )

    dt_sum_meta = _append_table_to_sheet(
        ws_abc,
        title=f"Demand Trends & Slow-Moving Summary ({trends['prior_window']} vs {trends['recent_window']})",
        subtitle=trends["methodology_note"],
        rows=demand_summary_rows,
        columns=["Metric Group", "Classification", "pair_count", "pair_share_pct", "closing_stock_value"],
        start_row=abc_sum_meta["next_row"],
    )

    if abc_sum_meta["data_start"] is not None:
        chart_abc = BarChart()
        chart_abc.title = "ABC Consumption Value vs. Closing Inventory Value"
        chart_abc.y_axis.title = "Currency Value"
        data_ref = Reference(ws_abc, min_col=5, max_col=5, min_row=abc_sum_meta["header_row"], max_row=abc_sum_meta["data_end"])
        inv_ref = Reference(ws_abc, min_col=7, max_col=7, min_row=abc_sum_meta["header_row"], max_row=abc_sum_meta["data_end"])
        cats_ref = Reference(ws_abc, min_col=1, min_row=abc_sum_meta["data_start"], max_row=abc_sum_meta["data_end"])
        chart_abc.add_data(data_ref, titles_from_data=True)
        chart_abc.add_data(inv_ref, titles_from_data=True)
        chart_abc.set_categories(cats_ref)
        chart_abc.width = 16
        chart_abc.height = 10
        ws_abc.add_chart(chart_abc, "J2")

    demand_priority = {
        "STOCKOUT_CONSTRAINED_LOW_SALES": 0,
        "SLOW_MOVING": 1,
        "ZERO_DEMAND": 2,
        "NORMAL_OR_FAST": 3,
    }
    trend_priority = {
        "DECLINING": 0,
        "GROWING": 1,
        "STABLE": 2,
        "INSUFFICIENT_OBSERVATIONS": 3,
    }
    sorted_trends = sorted(
        trends["items"],
        key=lambda x: (
            trend_priority.get(x["trend_classification"], 9),
            demand_priority.get(x["demand_classification"], 9),
            -float(x["closing_stock_value"]),
            x["warehouse_code"],
            x["sku"],
        ),
    )
    dt_detail_meta = _append_table_to_sheet(
        ws_abc,
        title="Demand Trends & Slow-Moving Detail (All Warehouse-SKU Pairs)",
        rows=sorted_trends,
        columns=[
            "warehouse_code", "sku", "product_name", "category",
            "demand_classification", "trend_classification",
            "prior_observed_demand_units", "recent_observed_demand_units",
            "recent_shipped_units", "recent_unfulfilled_units",
            "recent_avg_daily_shipped", "recent_zero_available_days",
            "in_stock_daily_shipped_rate", "observed_demand_change_pct",
            "closing_on_hand_units", "closing_stock_value",
        ],
        start_row=dt_sum_meta["next_row"],
        apply_autofilter=True,
        sum_columns={
            "prior_observed_demand_units", "recent_observed_demand_units",
            "recent_shipped_units", "recent_unfulfilled_units",
            "closing_on_hand_units", "closing_stock_value",
        },
    )
    if dt_detail_meta["data_start"] is not None:
        dc_ltr = dt_detail_meta["col_letters"]["demand_classification"]
        tc_ltr = dt_detail_meta["col_letters"]["trend_classification"]
        _apply_status_cf(
            ws_abc,
            f"{dc_ltr}{dt_detail_meta['data_start']}:{dc_ltr}{dt_detail_meta['data_end']}",
            [
                ("STOCKOUT_CONSTRAINED_LOW_SALES", AMBER_FILL, AMBER_FONT),
                ("SLOW_MOVING", AMBER_FILL, AMBER_FONT),
                ("ZERO_DEMAND", RED_FILL, RED_FONT),
            ],
        )
        _apply_status_cf(
            ws_abc,
            f"{tc_ltr}{dt_detail_meta['data_start']}:{tc_ltr}{dt_detail_meta['data_end']}",
            [
                ("DECLINING", RED_FILL, RED_FONT),
                ("GROWING", GREEN_FILL, GREEN_FONT),
            ],
        )

    _append_table_to_sheet(
        ws_abc,
        title="SKU ABC Classification Detail",
        rows=abc["items"],
        columns=[
            "rank", "sku", "product_name", "category", "consumption_units",
            "consumption_value", "value_share_pct", "cumulative_value_pct",
            "abc_class", "closing_on_hand_units", "closing_inventory_value",
        ],
        start_row=dt_detail_meta["next_row"],
        sum_columns={"consumption_units", "consumption_value", "closing_on_hand_units", "closing_inventory_value"},
    )

    # ------------------------------------------------------------------
    # Sheet 5: Supplier Scorecard (formulas + AutoFilter + CF + Chart)
    # ------------------------------------------------------------------
    ws_sup = wb.create_sheet("Supplier Scorecard")
    sup_meta = _append_table_to_sheet(
        ws_sup,
        title="Supplier Composite Scorecard (50% OTD + 35% Fill Rate + 15% Delay Penalty)",
        subtitle="Suppliers with < 3 completed POs remain unscored (INSUFFICIENT_HISTORY).",
        rows=scorecard,
        columns=[
            "supplier_code", "supplier_name", "country", "promised_lead_time_days",
            "completed_po_count", "active_open_po_count", "overdue_open_po_count",
            "otd_rate_pct", "fill_rate_pct", "avg_delay_days",
            "delay_penalty_score", "composite_score", "performance_tier",
        ],
        freeze_header=True,
        apply_autofilter=True,
        sum_columns={"completed_po_count", "active_open_po_count", "overdue_open_po_count"},
        avg_columns={"otd_rate_pct", "fill_rate_pct", "avg_delay_days", "delay_penalty_score", "composite_score"},
    )
    if sup_meta["data_start"] is not None:
        tier_ltr = sup_meta["col_letters"]["performance_tier"]
        _apply_status_cf(
            ws_sup,
            f"{tier_ltr}{sup_meta['data_start']}:{tier_ltr}{sup_meta['data_end']}",
            [
                ("HIGH_RISK", RED_FILL, RED_FONT),
                ("WATCHLIST", AMBER_FILL, AMBER_FONT),
                ("INSUFFICIENT_HISTORY", AMBER_FILL, AMBER_FONT),
                ("EXCELLENT", GREEN_FILL, GREEN_FONT),
            ],
        )
        chart_sup = BarChart()
        chart_sup.title = "Supplier Composite Score (0-100)"
        chart_sup.y_axis.title = "Score"
        chart_sup.legend = None
        sc_col = list(sup_meta["col_letters"].keys()).index("composite_score") + 1
        data_ref = Reference(ws_sup, min_col=sc_col, min_row=sup_meta["header_row"], max_row=sup_meta["data_end"])
        cats_ref = Reference(ws_sup, min_col=1, min_row=sup_meta["data_start"], max_row=sup_meta["data_end"])
        chart_sup.add_data(data_ref, titles_from_data=True)
        chart_sup.set_categories(cats_ref)
        chart_sup.width = 16
        chart_sup.height = 10
        ws_sup.add_chart(chart_sup, f"A{sup_meta['next_row']}")

    # ------------------------------------------------------------------
    # Sheet 6: Warehouse & Turnover (Totals formulas + AutoFilter + Chart)
    # ------------------------------------------------------------------
    ws_wh = wb.create_sheet("Warehouse & Turnover")
    wh_meta = _append_table_to_sheet(
        ws_wh,
        title=f"Warehouse Performance ({lookback_days}d Window)",
        rows=wh_perf,
        columns=[
            "warehouse_code", "warehouse_name", "region", "active_sku_count",
            "closing_on_hand_units", "closing_reserved_units", "closing_available_units",
            "closing_inventory_value", "availability_stockout_rate_pct", "physical_stockout_rate_pct",
            "period_availability_stockout_rate_pct", "period_physical_stockout_rate_pct",
            "shipped_units", "unfulfilled_units", "unit_fill_rate_pct",
            "shipped_revenue", "shipped_cogs",
        ],
        freeze_header=True,
        apply_autofilter=True,
        sum_columns={
            "active_sku_count", "closing_on_hand_units", "closing_reserved_units",
            "closing_available_units", "closing_inventory_value",
            "shipped_units", "unfulfilled_units", "shipped_revenue", "shipped_cogs",
        },
        formula_cells={
            "unit_fill_rate_pct": "=IF((M{r}+N{r})>0,M{r}/(M{r}+N{r}),\"\")",
        },
    )
    wh_turn_meta = _append_table_to_sheet(
        ws_wh,
        title=f"Inventory Turnover by Warehouse ({lookback_days}d)",
        rows=wh_turn,
        columns=[
            "start_date", "end_date", "period_days", "warehouse_code", "warehouse_name",
            "snapshot_days", "shipped_units", "cogs", "avg_inventory_value",
            "period_turnover", "annualized_turnover", "dio_days",
        ],
        start_row=wh_meta["next_row"],
        sum_columns={"shipped_units", "cogs", "avg_inventory_value"},
        formula_cells={
            "period_turnover": "=IF(I{r}>0,H{r}/I{r},\"\")",
            "annualized_turnover": f"=IF(J{{r}}<>\"\",J{{r}}*(365/{p_days}),\"\")",
            "dio_days": f"=IF(AND(J{{r}}<>\"\",J{{r}}>0),{p_days}/J{{r}},\"\")",
        },
    )
    cat_turn_meta = _append_table_to_sheet(
        ws_wh,
        title=f"Inventory Turnover by Category ({lookback_days}d)",
        rows=cat_turn,
        columns=[
            "start_date", "end_date", "period_days", "category",
            "snapshot_days", "shipped_units", "cogs", "avg_inventory_value",
            "period_turnover", "annualized_turnover", "dio_days",
        ],
        start_row=wh_turn_meta["next_row"],
        sum_columns={"shipped_units", "cogs", "avg_inventory_value"},
        formula_cells={
            "period_turnover": "=IF(H{r}>0,G{r}/H{r},\"\")",
            "annualized_turnover": f"=IF(I{{r}}<>\"\",I{{r}}*(365/{p_days}),\"\")",
            "dio_days": f"=IF(AND(I{{r}}<>\"\",I{{r}}>0),{p_days}/I{{r}},\"\")",
        },
    )
    if cat_turn_meta["data_start"] is not None:
        chart_turn = BarChart()
        chart_turn.title = f"Annualized Inventory Turnover ({lookback_days}d) by Category"
        chart_turn.y_axis.title = "Turns / Year"
        chart_turn.legend = None
        t_col = list(cat_turn_meta["col_letters"].keys()).index("annualized_turnover") + 1
        c_col = list(cat_turn_meta["col_letters"].keys()).index("category") + 1
        data_ref = Reference(ws_wh, min_col=t_col, min_row=cat_turn_meta["header_row"], max_row=cat_turn_meta["data_end"])
        cats_ref = Reference(ws_wh, min_col=c_col, min_row=cat_turn_meta["data_start"], max_row=cat_turn_meta["data_end"])
        chart_turn.add_data(data_ref, titles_from_data=True)
        chart_turn.set_categories(cats_ref)
        chart_turn.width = 16
        chart_turn.height = 10
        ws_wh.add_chart(chart_turn, f"A{cat_turn_meta['next_row']}")

    xlsx_path = out_dir / f"stockwise_mis_report_{as_of}.xlsx"
    wb.save(xlsx_path)

    logger.info("MIS Excel report saved to %s and %d CSV files to %s", xlsx_path, len(csv_counts), csv_dir)
    return {
        "as_of_date": as_of,
        "excel_path": xlsx_path,
        "csv_dir": csv_dir,
        "csv_counts": csv_counts,
    }


if __name__ == "__main__":
    result = export_mis_reports()
    print(f"Excel MIS saved: {result['excel_path']}")
    print(f"CSV exports ({len(result['csv_counts'])}): {result['csv_counts']}")
