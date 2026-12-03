"""StockWise Executive Web Application (Streamlit + Plotly).

Designed in the Midnight Obsidian + Champagne Gold palette (#0B0F14 / #131A22 / #D6B875).
Consumes the exact same src/analytics/ modules as Excel MIS and Power BI Star Schema
with zero duplicated business logic.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

# Ensure repository root is importable when hosted on Streamlit Community Cloud
# (where sys.path defaults to dashboard/ rather than the repo root).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config.settings as settings
from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.demand_trends import analyze_demand_trends
from src.analytics.fifo_ageing import compute_fifo_ageing
from src.analytics.inventory_overview import (
    get_inventory_by_category,
    get_inventory_by_warehouse,
    get_inventory_detail,
    get_inventory_overview_summary,
)
from src.analytics.inventory_turnover import (
    get_company_turnover,
    get_turnover_by_category,
    get_turnover_by_warehouse,
)
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.stock_ageing import AGEING_LIMITATION_NOTE, get_potential_dead_stock
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.analytics.warehouse_performance import get_warehouse_performance
from src.data_generation.synthetic_generator import generate_synthetic_data
from src.database.connection import get_connection
from src.reporting.mis_exporter import export_mis_reports
from src.reporting.powerbi_exporter import export_powerbi_star_schema

PALETTE: dict[str, str] = {
    "bg_main": "#0B0F14",
    "surface": "#131A22",
    "surface_elevated": "#1A232D",
    "gold": "#D6B875",
    "steel": "#8FA9C4",
    "text_primary": "#F3F1EB",
    "text_secondary": "#A5ADB7",
    "success": "#6EAD8A",
    "warning": "#D9A65A",
    "critical": "#D97979",
    "border": "#293440",
}

CHART_COLORWAY: list[str] = [
    PALETTE["gold"],
    PALETTE["steel"],
    PALETTE["success"],
    PALETTE["warning"],
    PALETTE["critical"],
]

TIER_COLORS: dict[str, str] = {
    "EXCELLENT": PALETTE["success"],
    "GOOD": PALETTE["steel"],
    "WATCHLIST": PALETTE["warning"],
    "HIGH_RISK": PALETTE["critical"],
}

ABC_COLORS: dict[str, str] = {
    "A": PALETTE["gold"],
    "B": PALETTE["steel"],
    "C": PALETTE["success"],
    "ZERO_CONSUMPTION": PALETTE["critical"],
}

DEMAND_COLORS: dict[str, str] = {
    "NORMAL_OR_FAST": PALETTE["success"],
    "SLOW_MOVING": PALETTE["warning"],
    "STOCKOUT_CONSTRAINED_LOW_SALES": PALETTE["steel"],
    "DECLINING": PALETTE["critical"],
    "ZERO_DEMAND": "#6E7781",
}

COLUMN_LABELS: dict[str, str] = {
    "warehouse_code": "Warehouse Code",
    "warehouse_name": "Warehouse Name",
    "region": "Region",
    "category": "Category",
    "sub_category": "Sub-Category",
    "sku": "SKU",
    "product_name": "Product Name",
    "rank": "Rank",
    "active_sku_count": "Active SKUs",
    "sku_count": "SKU Count",
    "sku_share_pct": "SKU Share (%)",
    "on_hand_units": "On-Hand Units",
    "closing_on_hand_units": "Closing On-Hand Units",
    "reserved_units": "Reserved Units",
    "available_units": "Available Units",
    "open_po_units": "Open PO Units",
    "inventory_position_units": "Inventory Position",
    "inventory_value": "Inventory Value",
    "closing_inventory_value": "Closing Inventory Value",
    "stock_value": "Stock Value",
    "closing_stock_value": "Closing Stock Value",
    "zero_on_hand_skus": "Zero On-Hand SKUs",
    "zero_available_skus": "Zero Available SKUs",
    "availability_stockout_rate_pct": "Availability Stockout (%)",
    "physical_stockout_rate_pct": "Physical Stockout (%)",
    "period_availability_stockout_rate_pct": "Period Avail. Stockout (%)",
    "period_physical_stockout_rate_pct": "Period Phys. Stockout (%)",
    "shipped_units": "Shipped Units",
    "shipped_units_lookback": "Shipped Units (Window)",
    "unfulfilled_units": "Unfulfilled Units",
    "evaluated_orders": "Evaluated Orders",
    "unit_fill_rate_pct": "Unit Fill Rate (%)",
    "full_order_availability_pct": "Full Order Avail. (%)",
    "shipped_revenue": "Shipped Revenue",
    "shipped_cogs": "Shipped COGS",
    "cogs": "COGS",
    "avg_inventory_value": "Avg Daily Inventory Value",
    "period_turnover": "Period Turnover (x)",
    "annualized_turnover": "Annualized Turnover (x/yr)",
    "dio_days": "DIO (Days)",
    "turnover_status": "Turnover Status",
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
    "last_sale_date": "Last Sale Date",
    "potential_dead_stock": "Potential Dead Stock",
    "avg_daily_demand": "Avg Daily Demand",
    "mvp_rop_units": "MVP ROP",
    "adv_rop_units": "Advanced ROP (Z=1.65)",
    "mvp_suggested_order_qty": "MVP Order Qty",
    "adv_suggested_order_qty": "Adv Order Qty",
    "order_cost_diff": "Order Cost Diff (Adv - MVP)",
    "mvp_action": "MVP Action",
    "adv_action": "Advanced Action",
    "difference_reason": "Scenario Difference Reason",
    "abc_class": "ABC Class",
    "consumption_units": "Annual Consumption Units",
    "consumption_value": "Annual Consumption Value",
    "consumption_value_share_pct": "Consumption Share (%)",
    "value_share_pct": "Value Share (%)",
    "cumulative_value_pct": "Cumulative Share (%)",
    "inventory_value_share_pct": "Inventory Share (%)",
    "demand_classification": "Demand Classification",
    "trend_classification": "Trend Classification",
    "prior_observed_demand_units": "Prior Observed Demand",
    "recent_observed_demand_units": "Recent Observed Demand",
    "recent_shipped_units": "Recent Shipped Units",
    "recent_unfulfilled_units": "Recent Unfulfilled Units",
    "recent_zero_available_days": "Recent Zero-Avail Days",
    "in_stock_daily_shipped_rate": "In-Stock Daily Rate",
    "observed_demand_change_pct": "Observed Demand Change (%)",
    "stockout_constrained": "Stockout Constrained",
    "supplier_code": "Supplier Code",
    "supplier_name": "Supplier Name",
    "country": "Country",
    "promised_lead_time_days": "Promised Lead Time (d)",
    "completed_po_count": "Completed POs",
    "active_open_po_count": "Open POs",
    "overdue_open_po_count": "Overdue Open POs",
    "otd_rate_pct": "OTD Rate (%)",
    "fill_rate_pct": "Fill Rate (%)",
    "avg_delay_days": "Avg Delay (Days)",
    "delay_penalty_score": "Delay Penalty Score",
    "composite_score": "Composite Score (0-100)",
    "performance_tier": "Performance Tier",
    "otd_history_status": "History Status",
}


def _inject_theme_css() -> None:
    """Inject Midnight Obsidian + Champagne Gold styling tokens."""
    st.markdown(
        f"""
        <style>
            .stApp {{
                background-color: {PALETTE["bg_main"]};
                color: {PALETTE["text_primary"]};
            }}
            [data-testid="stHeader"] {{
                background-color: rgba(11, 15, 20, 0.85);
                border-bottom: 1px solid {PALETTE["border"]};
            }}
            [data-testid="stSidebar"] {{
                background-color: {PALETTE["surface"]};
                border-right: 1px solid {PALETTE["border"]};
            }}
            [data-testid="stSidebar"] .stMarkdown h1,
            [data-testid="stSidebar"] .stMarkdown h2,
            [data-testid="stSidebar"] .stMarkdown h3 {{
                color: {PALETTE["gold"]};
                letter-spacing: 0.02em;
            }}
            .block-container {{
                padding-top: 1.4rem;
                padding-bottom: 2.2rem;
                max-width: 1460px;
            }}
            .stockwise-hero {{
                background-color: {PALETTE["surface"]};
                border: 1px solid {PALETTE["border"]};
                border-top: 3px solid {PALETTE["gold"]};
                border-radius: 10px;
                padding: 1.1rem 1.35rem;
                margin-bottom: 0.85rem;
            }}
            .stockwise-kicker {{
                display: inline-block;
                color: {PALETTE["gold"]};
                font-size: 0.72rem;
                font-weight: 600;
                letter-spacing: 0.12em;
                text-transform: uppercase;
                margin-bottom: 0.25rem;
            }}
            .stockwise-title {{
                color: {PALETTE["text_primary"]};
                font-size: 1.65rem;
                font-weight: 650;
                margin: 0;
                line-height: 1.25;
            }}
            .stockwise-subtitle {{
                color: {PALETTE["text_secondary"]};
                font-size: 0.9rem;
                margin-top: 0.35rem;
                margin-bottom: 0;
            }}
            .stockwise-pill-row {{
                display: flex;
                flex-wrap: wrap;
                gap: 0.5rem;
                margin-top: 0.75rem;
            }}
            .stockwise-pill {{
                background-color: {PALETTE["surface_elevated"]};
                border: 1px solid {PALETTE["border"]};
                border-radius: 6px;
                color: {PALETTE["text_secondary"]};
                font-size: 0.78rem;
                padding: 0.24rem 0.62rem;
            }}
            .stockwise-pill strong {{
                color: {PALETTE["text_primary"]};
                font-weight: 600;
            }}
            .stockwise-strip {{
                background-color: {PALETTE["surface"]};
                border: 1px solid {PALETTE["border"]};
                border-radius: 8px;
                color: {PALETTE["text_secondary"]};
                font-size: 0.86rem;
                padding: 0.65rem 1rem;
                margin: 0.35rem 0 1rem 0;
            }}
            .stockwise-strip strong {{
                color: {PALETTE["gold"]};
                font-weight: 600;
            }}
            [data-testid="stMetric"] {{
                background-color: {PALETTE["surface"]};
                border: 1px solid {PALETTE["border"]};
                border-radius: 8px;
                padding: 0.85rem 1rem;
                min-height: 118px;
                display: flex;
                flex-direction: column;
                justify-content: center;
            }}
            [data-testid="stMetricLabel"] {{
                color: {PALETTE["text_secondary"]};
                font-size: 0.72rem;
                text-transform: uppercase;
                letter-spacing: 0.04em;
            }}
            [data-testid="stMetricValue"] {{
                color: {PALETTE["text_primary"]};
                font-size: 1.45rem;
                font-weight: 650;
                font-variant-numeric: tabular-nums;
            }}
            [data-testid="stMetricDelta"] {{
                font-size: 0.78rem;
                font-variant-numeric: tabular-nums;
            }}
            [data-baseweb="tab-list"] {{
                gap: 0.25rem;
                border-bottom: 1px solid {PALETTE["border"]};
                margin-bottom: 0.9rem;
            }}
            [data-baseweb="tab"] {{
                background-color: transparent;
                border-radius: 6px 6px 0 0;
                color: {PALETTE["text_secondary"]};
                padding: 0.48rem 0.72rem;
                font-size: 0.85rem;
                font-weight: 500;
            }}
            [data-baseweb="tab"][aria-selected="true"] {{
                background-color: {PALETTE["surface"]};
                color: {PALETTE["gold"]};
                border-bottom: 2px solid {PALETTE["gold"]};
            }}
            [data-testid="stDataFrame"] {{
                border: 1px solid {PALETTE["border"]};
                border-radius: 8px;
            }}
            [data-testid="stAlert"] > div {{
                background-color: {PALETTE["surface"]} !important;
                border: 1px solid {PALETTE["border"]} !important;
                border-left: 3px solid {PALETTE["gold"]} !important;
                color: {PALETTE["text_primary"]} !important;
                border-radius: 8px !important;
            }}
            span[data-baseweb="tag"] {{
                background-color: {PALETTE["surface_elevated"]} !important;
                border: 1px solid {PALETTE["gold"]} !important;
                color: {PALETTE["text_primary"]} !important;
            }}
            span[data-baseweb="tag"] span,
            span[data-baseweb="tag"] svg {{
                color: {PALETTE["text_primary"]} !important;
                fill: {PALETTE["gold"]} !important;
            }}
            .stButton > button,
            .stDownloadButton > button {{
                background-color: {PALETTE["surface_elevated"]};
                color: {PALETTE["text_primary"]};
                border: 1px solid {PALETTE["gold"]};
                border-radius: 6px;
                font-weight: 500;
                width: 100%;
            }}
            .stButton > button:hover,
            .stDownloadButton > button:hover {{
                background-color: {PALETTE["gold"]};
                color: {PALETTE["bg_main"]};
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _style_plotly_fig(
    fig: go.Figure,
    *,
    height: int = 370,
    x_title: str = "",
    y_title: str = "",
    show_legend: bool = True,
) -> go.Figure:
    """Apply consistent Midnight Obsidian + Champagne Gold layout to Plotly charts."""
    fig.update_layout(
        height=height,
        paper_bgcolor=PALETTE["surface"],
        plot_bgcolor=PALETTE["surface"],
        font=dict(color=PALETTE["text_primary"], size=12, family="sans-serif"),
        title=dict(font=dict(color=PALETTE["gold"], size=14), x=0.02, xanchor="left"),
        colorway=CHART_COLORWAY,
        margin=dict(l=44, r=24, t=56, b=42),
        showlegend=show_legend,
        legend=dict(
            bgcolor="rgba(19, 26, 34, 0.9)",
            bordercolor=PALETTE["border"],
            borderwidth=1,
            font=dict(color=PALETTE["text_secondary"], size=11),
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            title_text="",
        ),
        hoverlabel=dict(
            bgcolor=PALETTE["surface_elevated"],
            bordercolor=PALETTE["gold"],
            font_color=PALETTE["text_primary"],
        ),
    )
    fig.update_xaxes(
        title_text=x_title,
        showgrid=False,
        linecolor=PALETTE["border"],
        tickfont=dict(color=PALETTE["text_secondary"], size=11),
        title_font=dict(color=PALETTE["text_secondary"], size=11),
    )
    fig.update_yaxes(
        title_text=y_title,
        gridcolor="#202A36",
        zerolinecolor=PALETTE["border"],
        linecolor=PALETTE["border"],
        tickfont=dict(color=PALETTE["text_secondary"], size=11),
        title_font=dict(color=PALETTE["text_secondary"], size=11),
    )
    return fig


def _build_column_config(columns: list[str]) -> dict[str, Any]:
    """Return Streamlit column_config formatting rules for known business columns."""
    config: dict[str, Any] = {}
    for col in columns:
        label = COLUMN_LABELS.get(col, col.replace("_", " ").title())
        c = col.lower()
        if c.endswith("_pct") or "pct" in c:
            config[col] = st.column_config.NumberColumn(label, format="%.2f%%")
        elif any(tok in c for tok in ("avg_daily", "daily_shipped_rate", "turnover")):
            config[col] = st.column_config.NumberColumn(label, format="%.2f")
        elif any(
            tok in c
            for tok in ("value", "cost", "cogs", "revenue", "score", "rop", "delay_days", "dio")
        ):
            config[col] = st.column_config.NumberColumn(label, format="%,.2f")
        elif any(
            tok in c
            for tok in ("units", "qty", "count", "skus", "orders", "rank", "days", "pairs")
        ):
            config[col] = st.column_config.NumberColumn(label, format="%d")
        else:
            config[col] = st.column_config.Column(label)
    return config


def _render_table(
    df: pd.DataFrame,
    columns: list[str] | None = None,
    empty_message: str = "No matching records for the current scope or lookback window.",
) -> None:
    """Display a dataframe with consistent business labels, numeric formatting, and width."""
    if df.empty:
        selected_cols = columns if columns else list(df.columns)
        view_df = pd.DataFrame(columns=selected_cols)
        st.caption(empty_message)
    else:
        selected_cols = [c for c in columns if c in df.columns] if columns else list(df.columns)
        view_df = df[selected_cols].copy()
    st.dataframe(
        view_df,
        width="stretch",
        hide_index=True,
        column_config=_build_column_config(list(view_df.columns)),
    )


def _filter_df(
    df: pd.DataFrame,
    selected_warehouses: list[str],
    selected_categories: list[str],
) -> pd.DataFrame:
    """Apply active global warehouse and category filters when matching columns exist."""
    filtered = df
    if not filtered.empty and "warehouse_code" in filtered.columns and selected_warehouses:
        filtered = filtered[filtered["warehouse_code"].isin(selected_warehouses)]
    if not filtered.empty and "category" in filtered.columns and selected_categories:
        filtered = filtered[filtered["category"].isin(selected_categories)]
    return filtered


def _ensure_database(db_path: Path) -> bool:
    """Verify local SQLite DB exists, or bootstrap synthetic data cleanly in cloud runs."""
    if db_path.exists():
        return True

    require_local = os.environ.get("STOCKWISE_REQUIRE_LOCAL_DB", "0") == "1"
    if require_local:
        st.error(
            f"SQLite database not found at `{db_path}`. "
            "Run `python main.py` first to generate data and initialize the database."
        )
        return False

    try:
        with st.spinner("First-run setup: generating deterministic synthetic database (seed=42)..."):
            generate_synthetic_data(db_path=db_path, overwrite=False)
        return db_path.exists()
    except Exception as exc:  # pragma: no cover - defensive cloud/filesystem fallback
        st.error(
            f"SQLite database not found at `{db_path}`, and automatic initialization failed: {exc}. "
            "Run `python main.py` locally to initialize the dataset."
        )
        return False


@st.cache_data(show_spinner=False)
def _load_snapshot_dates(db_path_str: str, db_mtime_ns: int) -> list[str]:
    """Load available snapshot dates descending from SQLite."""
    _ = db_mtime_ns
    conn = get_connection(Path(db_path_str))
    try:
        rows = conn.execute(
            "SELECT DISTINCT snapshot_date FROM inventory_snapshots ORDER BY snapshot_date DESC;"
        ).fetchall()
        return [str(r[0]) for r in rows]
    finally:
        conn.close()


@st.cache_data(show_spinner="Computing StockWise analytics...")
def _load_analytics_bundle(
    db_path_str: str,
    db_mtime_ns: int,
    as_of_date: str,
    lookback_days: int,
) -> dict[str, Any]:
    """Run and cache all read-only Phase 4 & 5 analytics calls for the selected date & window."""
    _ = db_mtime_ns
    conn = get_connection(Path(db_path_str))
    try:
        overview = get_inventory_overview_summary(conn, as_of_date=as_of_date)
        resolved_date = overview.as_of_date
        return {
            "overview": overview,
            "inv_detail": pd.DataFrame(get_inventory_detail(conn, as_of_date=resolved_date)),
            "wh_overview": pd.DataFrame(get_inventory_by_warehouse(conn, as_of_date=resolved_date)),
            "cat_overview": pd.DataFrame(get_inventory_by_category(conn, as_of_date=resolved_date)),
            "fifo": compute_fifo_ageing(conn, as_of_date=resolved_date),
            "dead_stock": pd.DataFrame(
                get_potential_dead_stock(conn, as_of_date=resolved_date, lookback_days=lookback_days)
            ),
            "comp_turn": get_company_turnover(conn, end_date=resolved_date, lookback_days=lookback_days),
            "wh_turn": pd.DataFrame(
                get_turnover_by_warehouse(conn, end_date=resolved_date, lookback_days=lookback_days)
            ),
            "cat_turn": pd.DataFrame(
                get_turnover_by_category(conn, end_date=resolved_date, lookback_days=lookback_days)
            ),
            "abc": classify_abc_inventory(conn, end_date=resolved_date),
            "trends": analyze_demand_trends(
                conn, as_of_date=resolved_date, window_days=lookback_days
            ),
            "scorecard": pd.DataFrame(get_supplier_scorecard(conn, as_of_date=resolved_date)),
            "wh_perf": pd.DataFrame(
                get_warehouse_performance(conn, end_date=resolved_date, lookback_days=lookback_days)
            ),
            "reorder_comp": compare_reorder_scenarios(
                conn, as_of_date=resolved_date, lookback_days=lookback_days
            ),
        }
    finally:
        conn.close()


def _compute_scoped_overview(
    overview: Any,
    inv_detail_f: pd.DataFrame,
    is_full_scope: bool,
) -> dict[str, Any]:
    """Return exact company overview metrics when unfiltered, or scoped sums from detail rows."""
    if is_full_scope or inv_detail_f.empty:
        if is_full_scope:
            return {
                "inventory_value": overview.total_inventory_value,
                "on_hand": overview.total_on_hand_units,
                "reserved": overview.total_reserved_units,
                "available": overview.total_available_units,
                "open_po": overview.total_open_po_units,
                "inventory_position": overview.total_inventory_position_units,
                "avail_stockout_pct": overview.availability_stockout_rate_pct or 0.0,
                "phys_stockout_pct": overview.physical_stockout_rate_pct or 0.0,
            }
        return {
            "inventory_value": 0.0,
            "on_hand": 0,
            "reserved": 0,
            "available": 0,
            "open_po": 0,
            "inventory_position": 0,
            "avail_stockout_pct": 0.0,
            "phys_stockout_pct": 0.0,
        }

    pairs = len(inv_detail_f)
    zero_avail = int((inv_detail_f["available_units"] == 0).sum())
    zero_oh = int((inv_detail_f["on_hand_units"] == 0).sum())
    return {
        "inventory_value": round(float(inv_detail_f["inventory_value"].sum()), 2),
        "on_hand": int(inv_detail_f["on_hand_units"].sum()),
        "reserved": int(inv_detail_f["reserved_units"].sum()),
        "available": int(inv_detail_f["available_units"].sum()),
        "open_po": int(inv_detail_f["open_po_units"].sum()),
        "inventory_position": int(inv_detail_f["inventory_position_units"].sum()),
        "avail_stockout_pct": (zero_avail / pairs * 100.0) if pairs else 0.0,
        "phys_stockout_pct": (zero_oh / pairs * 100.0) if pairs else 0.0,
    }


def _aggregate_scoped_dimension(
    inv_detail_f: pd.DataFrame,
    group_col: str,
) -> pd.DataFrame:
    """Aggregate filtered warehouse-SKU detail rows cleanly by warehouse or category."""
    if inv_detail_f.empty:
        return pd.DataFrame()
    group_cols = [group_col]
    if group_col == "warehouse_code" and "warehouse_name" in inv_detail_f.columns:
        group_cols.append("warehouse_name")

    agg = (
        inv_detail_f.groupby(group_cols, as_index=False)
        .agg(
            active_sku_count=("sku", "nunique"),
            on_hand_units=("on_hand_units", "sum"),
            reserved_units=("reserved_units", "sum"),
            available_units=("available_units", "sum"),
            open_po_units=("open_po_units", "sum"),
            inventory_position_units=("inventory_position_units", "sum"),
            inventory_value=("inventory_value", "sum"),
            zero_avail=("available_units", lambda s: int((s == 0).sum())),
            zero_oh=("on_hand_units", lambda s: int((s == 0).sum())),
            pairs=("sku", "count"),
        )
    )
    agg["inventory_value"] = agg["inventory_value"].round(2)
    agg["availability_stockout_rate_pct"] = (agg["zero_avail"] / agg["pairs"] * 100.0).round(2)
    agg["physical_stockout_rate_pct"] = (agg["zero_oh"] / agg["pairs"] * 100.0).round(2)
    return agg.sort_values("inventory_value", ascending=False).reset_index(drop=True)


def main() -> None:
    st.set_page_config(
        page_title="StockWise — Inventory Intelligence & Replenishment",
        page_icon=":bar_chart:",
        layout="wide",
    )
    _inject_theme_css()

    db_path = settings.DATABASE_PATH
    if not _ensure_database(db_path):
        st.stop()

    db_mtime_ns = db_path.stat().st_mtime_ns
    snapshot_dates = _load_snapshot_dates(str(db_path), db_mtime_ns)
    if not snapshot_dates:
        st.error("No inventory snapshot dates found in SQLite database.")
        st.stop()

    st.sidebar.markdown("## StockWise Controls")
    selected_date = st.sidebar.selectbox(
        "As-Of Snapshot Date",
        options=snapshot_dates,
        index=0,
        help="Anchor point-in-time inventory balances and rolling analytics windows.",
    )
    lookback_days = st.sidebar.slider(
        "Rolling Lookback Window (Days)",
        min_value=30,
        max_value=180,
        value=settings.DEFAULT_DEMAND_LOOKBACK_DAYS,
        step=15,
    )

    bundle = _load_analytics_bundle(
        str(db_path),
        db_mtime_ns,
        selected_date,
        lookback_days,
    )

    overview = bundle["overview"]
    inv_detail = bundle["inv_detail"]
    wh_overview = bundle["wh_overview"]
    cat_overview = bundle["cat_overview"]
    fifo = bundle["fifo"]
    dead_stock = bundle["dead_stock"]
    comp_turn = bundle["comp_turn"]
    wh_turn = bundle["wh_turn"]
    cat_turn = bundle["cat_turn"]
    abc = bundle["abc"]
    trends = bundle["trends"]
    scorecard = bundle["scorecard"]
    wh_perf = bundle["wh_perf"]
    reorder_comp = bundle["reorder_comp"]

    all_warehouses = sorted(wh_overview["warehouse_code"].unique().tolist())
    all_categories = sorted(cat_overview["category"].unique().tolist())

    st.sidebar.markdown("### Scope Filters")
    selected_warehouses = st.sidebar.multiselect(
        "Warehouses",
        options=all_warehouses,
        default=all_warehouses,
    )
    selected_categories = st.sidebar.multiselect(
        "Categories",
        options=all_categories,
        default=all_categories,
    )

    active_whs = selected_warehouses or all_warehouses
    active_cats = selected_categories or all_categories
    is_full_scope = (
        set(active_whs) == set(all_warehouses) and set(active_cats) == set(all_categories)
    )
    wh_badge = "All (3)" if set(active_whs) == set(all_warehouses) else ", ".join(active_whs)
    cat_badge = "All (5)" if set(active_cats) == set(all_categories) else ", ".join(active_cats)

    st.markdown(
        f"""
        <div class="stockwise-hero">
            <div class="stockwise-kicker">Enterprise Inventory Intelligence &amp; Replenishment</div>
            <h1 class="stockwise-title">StockWise Executive Control Tower</h1>
            <p class="stockwise-subtitle">
                Ledger-reconciled inventory valuation, statistical safety-stock optimization,
                FIFO batch ageing diagnostics, and supplier reliability scoring.
            </p>
            <div class="stockwise-pill-row">
                <span class="stockwise-pill">As-Of Date: <strong>{overview.as_of_date}</strong></span>
                <span class="stockwise-pill">Lookback: <strong>{lookback_days} Days</strong></span>
                <span class="stockwise-pill">Warehouses: <strong>{wh_badge}</strong></span>
                <span class="stockwise-pill">Categories: <strong>{cat_badge}</strong></span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.info(
        "SYNTHETIC DATA NOTICE: All metrics below are computed directly from the "
        "deterministic synthetic SQLite database (seed=42, 365 days). Primary BI deliverable is "
        "powerbi/stockwise_dashboard.pbix (4-page Power BI Desktop report backed by outputs/powerbi_data/)."
    )

    st.sidebar.divider()
    st.sidebar.markdown("### Reporting Deliverables")
    if st.sidebar.button("Export Excel/CSV MIS & Power BI Data"):
        try:
            pbi_counts = export_powerbi_star_schema(db_path=db_path, as_of_date=selected_date)
            mis_res = export_mis_reports(
                db_path=db_path,
                as_of_date=selected_date,
                lookback_days=lookback_days,
            )
            st.sidebar.success(
                f"Exported MIS ({mis_res['excel_path'].name}) & {len(pbi_counts)} Power BI tables."
            )
        except Exception as exc:  # pragma: no cover - defensive read-only filesystem guard
            st.sidebar.error(f"Export failed: {exc}")
    pdf_report_path = _REPO_ROOT / "docs" / "StockWise_Executive_Report.pdf"
    if pdf_report_path.exists():
        st.sidebar.download_button(
            label="Download Executive Report (PDF)",
            data=pdf_report_path.read_bytes(),
            file_name="StockWise_Executive_Report.pdf",
            mime="application/pdf",
        )
    st.sidebar.caption("100% Synthetic Retail Dataset · Seed 42")

    tabs = st.tabs(
        [
            "1. Overview & Turnover",
            "2. Stock Ageing",
            "3. Reorder Engine",
            "4. ABC & Demand Trends",
            "5. Supplier Scorecard",
            "6. Warehouse Performance",
        ]
    )

    with tabs[0]:
        st.subheader(f"Company Inventory Overview (As of {overview.as_of_date})")
        inv_detail_f = _filter_df(inv_detail, active_whs, active_cats)
        scoped = _compute_scoped_overview(overview, inv_detail_f, is_full_scope)

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Inventory Value", f"{scoped['inventory_value']:,.2f}")
        c2.metric("On-Hand Units", f"{scoped['on_hand']:,}")
        c3.metric(
            "Available Units",
            f"{scoped['available']:,}",
            f"Reserved: {scoped['reserved']:,}",
        )
        c4.metric(
            "Inventory Position",
            f"{scoped['inventory_position']:,}",
            f"Open PO: {scoped['open_po']:,}",
        )
        c5.metric(
            "Avail. Stockout %",
            f"{scoped['avail_stockout_pct']:.2f}%",
            f"Physical: {scoped['phys_stockout_pct']:.2f}%",
        )

        cat_ov_f = (
            _filter_df(cat_overview, active_whs, active_cats)
            if is_full_scope
            else _aggregate_scoped_dimension(inv_detail_f, "category")
        )
        cat_tu_f = _filter_df(cat_turn, active_whs, active_cats)

        col_a, col_b = st.columns(2)
        with col_a:
            fig_cat = px.bar(
                cat_ov_f,
                x="category",
                y="inventory_value",
                title="Closing Inventory Value by Category",
                text_auto=".2s",
                color_discrete_sequence=[PALETTE["gold"]],
            )
            fig_cat.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_cat, y_title="Inventory Value", show_legend=False)
            st.plotly_chart(fig_cat, width="stretch")
        with col_b:
            fig_turn = px.bar(
                cat_tu_f,
                x="category",
                y="annualized_turnover",
                title=f"Annualized Turnover ({lookback_days}d Window) by Category",
                text_auto=".2f",
                color_discrete_sequence=[PALETTE["steel"]],
            )
            fig_turn.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_turn, y_title="Turns / Year (x)", show_legend=False)
            st.plotly_chart(fig_turn, width="stretch")

        st.markdown(
            f"""
            <div class="stockwise-strip">
                <strong>Company {lookback_days}d Turnover Benchmark:</strong>
                COGS: <strong>{comp_turn['cogs']:,.2f}</strong> &nbsp;|&nbsp;
                Avg Daily Inventory: <strong>{comp_turn['avg_inventory_value']:,.2f}</strong> &nbsp;|&nbsp;
                Period Turnover: <strong>{comp_turn['period_turnover']}x</strong> &nbsp;|&nbsp;
                Annualized ITR: <strong>{comp_turn['annualized_turnover']}x</strong> &nbsp;|&nbsp;
                DIO: <strong>{comp_turn['dio_days']} days</strong>
            </div>
            """,
            unsafe_allow_html=True,
        )

        wh_ov_f = (
            _filter_df(wh_overview, active_whs, active_cats)
            if is_full_scope
            else _aggregate_scoped_dimension(inv_detail_f, "warehouse_code")
        )
        wh_tu_f = _filter_df(wh_turn, active_whs, active_cats)
        st.markdown("**Warehouse Closing Position**")
        _render_table(
            wh_ov_f,
            columns=[
                "warehouse_code",
                "warehouse_name",
                "active_sku_count",
                "on_hand_units",
                "reserved_units",
                "available_units",
                "open_po_units",
                "inventory_position_units",
                "inventory_value",
                "availability_stockout_rate_pct",
                "physical_stockout_rate_pct",
            ],
        )
        st.markdown(f"**Warehouse Inventory Turnover ({lookback_days}d Window)**")
        _render_table(
            wh_tu_f,
            columns=[
                "warehouse_code",
                "warehouse_name",
                "shipped_units",
                "cogs",
                "avg_inventory_value",
                "period_turnover",
                "annualized_turnover",
                "dio_days",
                "turnover_status",
            ],
        )

    with tabs[1]:
        st.subheader("Stock Ageing: Exact Ledger FIFO vs. Approximate Last-Receipt")
        st.warning(AGEING_LIMITATION_NOTE)
        rec = fifo["reconciliation"]
        proxy = rec.get("proxy_source_units", {})
        st.success(
            f"FIFO Reconciliation Passed: {rec['reconciliation_passed']} | "
            f"Reconciled Pairs: {rec['reconciled_pairs']} | Total Units: {rec['total_fifo_units']:,} | "
            f"Proxy Units: Returns={proxy.get('RETURN_RESTOCKABLE_PROXY', 0)}, "
            f"Adjustments={proxy.get('ADJUSTMENT_IN_PROXY', 0)}"
        )
        age_df = pd.DataFrame(fifo["comparison_vs_approximate"])
        melted = age_df.melt(
            id_vars="ageing_bucket",
            value_vars=["fifo_value", "approx_last_receipt_value"],
            var_name="Method",
            value_name="Value",
        )
        melted["Method"] = melted["Method"].replace(
            {
                "fifo_value": "FIFO Batch Value",
                "approx_last_receipt_value": "Approx. Last-Receipt Value",
            }
        )
        fig_age = px.bar(
            melted,
            x="ageing_bucket",
            y="Value",
            color="Method",
            barmode="group",
            title="FIFO Value vs. Approximate Last-Receipt Value by Bucket",
            color_discrete_map={
                "FIFO Batch Value": PALETTE["gold"],
                "Approx. Last-Receipt Value": PALETTE["steel"],
            },
        )
        _style_plotly_fig(fig_age, y_title="Inventory Value")
        st.plotly_chart(fig_age, width="stretch")
        _render_table(age_df)

        st.markdown("**Potential Dead Stock & Zero-Demand Candidates**")
        dead_f = _filter_df(dead_stock, active_whs, active_cats)
        dead_only = st.checkbox("Show only flagged potential dead stock", value=False)
        if dead_only and not dead_f.empty:
            dead_f = dead_f[dead_f["potential_dead_stock"] == True]  # noqa: E712
        _render_table(
            dead_f.sort_values("stock_value", ascending=False) if not dead_f.empty else dead_f,
            columns=[
                "warehouse_code",
                "sku",
                "product_name",
                "category",
                "on_hand_units",
                "stock_value",
                "last_receipt_date",
                "days_since_last_receipt",
                "ageing_bucket_approx",
                "last_sale_date",
                "shipped_units_lookback",
                "potential_dead_stock",
            ],
        )

    with tabs[2]:
        st.subheader("Reorder Scenario Comparison (MVP 7d Buffer vs. Statistical Z=1.65)")
        csum = reorder_comp["summary"]
        r1, r2, r3, r4 = st.columns(4)
        r1.metric(
            "MVP Reorders / Cost",
            f"{csum['mvp_reorder_count']} / {csum['mvp_total_order_cost']:,.2f}",
        )
        r2.metric(
            "Adv Reorders / Cost",
            f"{csum['adv_reorder_count']} / {csum['adv_total_order_cost']:,.2f}",
            f"Delta: {csum['order_cost_diff']:+,.2f}",
        )
        r3.metric(
            "New Triggered / Avoided",
            f"+{csum['new_reorders_triggered']} / -{csum['reorders_avoided']}",
        )
        r4.metric(
            "Safety Stock (MVP vs Adv)",
            f"{csum['mvp_total_safety_stock_units']:,.0f} vs {csum['adv_total_safety_stock_units']:,.0f}",
        )

        comp_df = _filter_df(
            pd.DataFrame(reorder_comp["detail"]),
            active_whs,
            active_cats,
        )
        if not comp_df.empty:
            wh_reord = (
                comp_df.groupby("warehouse_code", as_index=False)[
                    ["mvp_suggested_order_qty", "adv_suggested_order_qty"]
                ]
                .sum()
                .melt(
                    id_vars="warehouse_code",
                    value_vars=["mvp_suggested_order_qty", "adv_suggested_order_qty"],
                    var_name="Model",
                    value_name="Units",
                )
            )
            wh_reord["Model"] = wh_reord["Model"].replace(
                {
                    "mvp_suggested_order_qty": "MVP (7d Buffer) Units",
                    "adv_suggested_order_qty": "Statistical (Z=1.65) Units",
                }
            )
            fig_reord = px.bar(
                wh_reord,
                x="warehouse_code",
                y="Units",
                color="Model",
                barmode="group",
                title="Suggested Reorder Units by Warehouse (MVP vs. Statistical Z=1.65)",
                text_auto=",.0f",
                color_discrete_map={
                    "MVP (7d Buffer) Units": PALETTE["steel"],
                    "Statistical (Z=1.65) Units": PALETTE["gold"],
                },
            )
            fig_reord.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_reord, height=340, y_title="Order Quantity (Units)")
            st.plotly_chart(fig_reord, width="stretch")

        action_options = sorted(comp_df["adv_action"].unique()) if not comp_df.empty else []
        default_actions = [a for a in action_options if a not in ("OK", "NO_REORDER_ZERO_DEMAND")]
        action_filter = st.multiselect(
            "Filter by Advanced Action",
            options=action_options,
            default=default_actions,
        )
        filtered_comp = (
            comp_df[comp_df["adv_action"].isin(action_filter)] if action_filter else comp_df
        )
        _render_table(
            filtered_comp,
            columns=[
                "warehouse_code",
                "sku",
                "category",
                "avg_daily_demand",
                "inventory_position_units",
                "mvp_rop_units",
                "adv_rop_units",
                "mvp_suggested_order_qty",
                "adv_suggested_order_qty",
                "order_cost_diff",
                "mvp_action",
                "adv_action",
                "difference_reason",
            ],
        )

    with tabs[3]:
        st.subheader("ABC Classification & Demand Trends")
        abc_sum_df = pd.DataFrame(abc["summary_by_class"])
        trend_counts = pd.DataFrame(
            [
                {"classification": k, "pairs": v}
                for k, v in trends["demand_classification_counts"].items()
            ]
        )
        col_abc1, col_abc2 = st.columns(2)
        with col_abc1:
            fig_abc = px.bar(
                abc_sum_df,
                x="abc_class",
                y="consumption_value",
                color="abc_class",
                color_discrete_map=ABC_COLORS,
                title="Annual Consumption Value by ABC Class",
                text_auto=".2s",
            )
            fig_abc.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_abc, y_title="Annual Consumption Value", show_legend=False)
            st.plotly_chart(fig_abc, width="stretch")
        with col_abc2:
            fig_tr = px.pie(
                trend_counts,
                names="classification",
                values="pairs",
                hole=0.52,
                color="classification",
                color_discrete_map=DEMAND_COLORS,
                title=f"Demand Classification Breakdown ({lookback_days}d Window)",
            )
            fig_tr.update_traces(
                textinfo="percent+label",
                textfont=dict(color=PALETTE["text_primary"], size=11),
                marker=dict(line=dict(color=PALETTE["surface"], width=2)),
            )
            _style_plotly_fig(fig_tr, show_legend=False)
            st.plotly_chart(fig_tr, width="stretch")

        st.markdown("**ABC Summary by Class**")
        _render_table(abc_sum_df)

        st.markdown("**ABC Item Classification Detail**")
        abc_items_df = _filter_df(pd.DataFrame(abc["items"]), [], active_cats)
        abc_classes = sorted(abc_items_df["abc_class"].unique()) if not abc_items_df.empty else []
        selected_classes = st.multiselect(
            "Filter ABC Class", options=abc_classes, default=abc_classes
        )
        if selected_classes and not abc_items_df.empty:
            abc_items_df = abc_items_df[abc_items_df["abc_class"].isin(selected_classes)]
        _render_table(
            abc_items_df,
            columns=[
                "rank",
                "sku",
                "product_name",
                "category",
                "abc_class",
                "consumption_units",
                "consumption_value",
                "value_share_pct",
                "cumulative_value_pct",
                "closing_on_hand_units",
                "closing_inventory_value",
            ],
        )

        st.markdown(
            f"**Demand Trends & Stockout-Constrained SKUs ({lookback_days}d vs Prior {lookback_days}d)**"
        )
        trends_df = _filter_df(pd.DataFrame(trends["items"]), active_whs, active_cats)
        demand_classes = (
            sorted(trends_df["demand_classification"].unique()) if not trends_df.empty else []
        )
        default_demand = [d for d in demand_classes if d != "NORMAL_OR_FAST"] or demand_classes
        selected_demand = st.multiselect(
            "Filter Demand Classification", options=demand_classes, default=default_demand
        )
        if selected_demand and not trends_df.empty:
            trends_df = trends_df[trends_df["demand_classification"].isin(selected_demand)]
        _render_table(
            trends_df,
            columns=[
                "warehouse_code",
                "sku",
                "product_name",
                "category",
                "prior_observed_demand_units",
                "recent_observed_demand_units",
                "recent_shipped_units",
                "recent_unfulfilled_units",
                "recent_zero_available_days",
                "observed_demand_change_pct",
                "demand_classification",
                "trend_classification",
                "closing_stock_value",
            ],
        )

    with tabs[4]:
        st.subheader("Supplier Composite Scorecard (50% OTD + 35% Fill Rate + 15% Delay Penalty)")
        unscored = scorecard[scorecard["composite_score"].isna()]
        if not unscored.empty:
            codes = ", ".join(unscored["supplier_code"].tolist())
            st.info(
                f"Insufficient PO history for scoring: **{codes}** (< 3 completed POs; "
                "excluded from composite chart rather than assigned a misleading score)."
            )
        scored_only = scorecard.dropna(subset=["composite_score"])
        fig_sup = px.bar(
            scored_only,
            x="supplier_code",
            y="composite_score",
            color="performance_tier",
            color_discrete_map=TIER_COLORS,
            title="Supplier Composite Score (Unscored Suppliers Excluded from Chart)",
            text_auto=".1f",
        )
        fig_sup.update_traces(textposition="outside", cliponaxis=False)
        _style_plotly_fig(fig_sup, y_title="Composite Score (0-100)")
        fig_sup.update_yaxes(range=[0, 108])
        st.plotly_chart(fig_sup, width="stretch")
        _render_table(
            scorecard,
            columns=[
                "supplier_code",
                "supplier_name",
                "country",
                "promised_lead_time_days",
                "completed_po_count",
                "active_open_po_count",
                "overdue_open_po_count",
                "otd_rate_pct",
                "fill_rate_pct",
                "avg_delay_days",
                "delay_penalty_score",
                "composite_score",
                "performance_tier",
                "otd_history_status",
            ],
        )

    with tabs[5]:
        st.subheader(f"Warehouse Performance ({lookback_days}d Window)")
        wh_perf_f = _filter_df(wh_perf, active_whs, [])
        col_w1, col_w2 = st.columns(2)
        with col_w1:
            fig_wh = px.bar(
                wh_perf_f,
                x="warehouse_code",
                y="closing_inventory_value",
                color="region",
                color_discrete_sequence=[PALETTE["gold"], PALETTE["steel"], PALETTE["success"]],
                title="Closing Inventory Value by Warehouse",
                text_auto=".2s",
            )
            fig_wh.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_wh, y_title="Closing Inventory Value")
            st.plotly_chart(fig_wh, width="stretch")
        with col_w2:
            stockout_melt = wh_perf_f.melt(
                id_vars="warehouse_code",
                value_vars=[
                    "availability_stockout_rate_pct",
                    "physical_stockout_rate_pct",
                    "unit_fill_rate_pct",
                ],
                var_name="Metric",
                value_name="Rate (%)",
            )
            stockout_melt["Metric"] = stockout_melt["Metric"].replace(
                {
                    "availability_stockout_rate_pct": "Availability Stockout (%)",
                    "physical_stockout_rate_pct": "Physical Stockout (%)",
                    "unit_fill_rate_pct": "Unit Fill Rate (%)",
                }
            )
            fig_wh_rates = px.bar(
                stockout_melt,
                x="warehouse_code",
                y="Rate (%)",
                color="Metric",
                barmode="group",
                color_discrete_map={
                    "Availability Stockout (%)": PALETTE["warning"],
                    "Physical Stockout (%)": PALETTE["critical"],
                    "Unit Fill Rate (%)": PALETTE["success"],
                },
                title="Stockout Rates vs. Unit Fill Rate by Warehouse",
                text_auto=".1f",
            )
            fig_wh_rates.update_traces(textposition="outside", cliponaxis=False)
            _style_plotly_fig(fig_wh_rates, y_title="Rate (%)")
            fig_wh_rates.update_yaxes(range=[0, 112])
            st.plotly_chart(fig_wh_rates, width="stretch")

        _render_table(
            wh_perf_f,
            columns=[
                "warehouse_code",
                "warehouse_name",
                "region",
                "closing_inventory_value",
                "availability_stockout_rate_pct",
                "physical_stockout_rate_pct",
                "period_availability_stockout_rate_pct",
                "period_physical_stockout_rate_pct",
                "evaluated_orders",
                "shipped_units",
                "unfulfilled_units",
                "unit_fill_rate_pct",
                "full_order_availability_pct",
                "shipped_revenue",
                "shipped_cogs",
            ],
        )


if __name__ == "__main__":
    main()
