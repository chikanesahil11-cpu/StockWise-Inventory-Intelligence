"""FastAPI server exposing StockWise BI & Decision Intelligence endpoints and built SPA."""

from __future__ import annotations

import io
from pathlib import Path
import sys
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.services import (  # noqa: E402
    build_csv_export,
    build_excel_export_bytes,
    get_executive_overview_payload,
    get_insights_payload,
    get_inventory_intelligence_payload,
    get_replenishment_payload,
    get_sku_detail_payload,
    get_suppliers_payload,
    load_filter_metadata,
)

app = FastAPI(
    title="StockWise — Inventory & Supply Chain Intelligence API",
    version="1.0.0",
    description="Decision Intelligence API backed strictly by validated SQLite & Python analytics.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _split_csv_param(value: str | None) -> list[str] | None:
    if not value:
        return None
    parts = [p.strip() for p in value.split(",") if p.strip()]
    return parts or None


@app.exception_handler(FileNotFoundError)
async def _missing_db_handler(_request, exc: FileNotFoundError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def _value_error_handler(_request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/api/health")
def api_health() -> dict:
    meta = load_filter_metadata()
    return {
        "status": "ok",
        "product": "StockWise — Inventory & Supply Chain Intelligence",
        "min_date": meta["min_date"],
        "max_date": meta["max_date"],
        "dataset_scale": meta["dataset_scale"],
        "synthetic_notice": meta["synthetic_notice"],
    }


@app.get("/api/filters")
def api_filters() -> dict:
    return load_filter_metadata()


@app.get("/api/executive-overview")
def api_executive_overview(
    as_of_date: str | None = None,
    start_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
) -> dict:
    return get_executive_overview_payload(
        as_of_date=as_of_date,
        start_date=start_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
    )


@app.get("/api/inventory-intelligence")
def api_inventory_intelligence(
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    abc_classes: str | None = None,
    search: str | None = None,
    sort_by: str | None = "inventory_value",
    sort_dir: str = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=250)] = 15,
) -> dict:
    return get_inventory_intelligence_payload(
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        abc_classes=_split_csv_param(abc_classes),
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@app.get("/api/inventory-intelligence/sku/{sku}")
def api_sku_detail(
    sku: str,
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
) -> dict:
    payload = get_sku_detail_payload(
        sku=sku,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )
    if payload is None:
        raise HTTPException(status_code=404, detail=f"SKU '{sku}' not found in active catalog.")
    return payload


@app.get("/api/replenishment")
def api_replenishment(
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    actions: str | None = None,
    search: str | None = None,
    sort_by: str | None = "adv_estimated_order_cost",
    sort_dir: str = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=250)] = 15,
) -> dict:
    return get_replenishment_payload(
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        actions=_split_csv_param(actions),
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@app.get("/api/suppliers")
def api_suppliers(
    as_of_date: str | None = None,
    tiers: str | None = None,
    search: str | None = None,
) -> dict:
    return get_suppliers_payload(
        as_of_date=as_of_date,
        tiers=_split_csv_param(tiers),
        search=search,
    )


@app.get("/api/insights")
def api_insights(
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
) -> dict:
    return get_insights_payload(
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
    )


@app.get("/api/exports/csv")
def api_export_csv(
    dataset: str = "inventory",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
):
    fname, payload = build_csv_export(
        dataset=dataset,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
    )
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/exports/excel")
def api_export_excel(
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
):
    fname, payload = build_excel_export_bytes(as_of_date=as_of_date, lookback_days=lookback_days)
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/exports/pdf")
def api_export_pdf():
    pdf_path = _REPO_ROOT / "docs" / "StockWise_Executive_Report.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Executive PDF report not found.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename="StockWise_Executive_Report.pdf",
    )


# Serve built React production bundle when available
_DIST_DIR = _REPO_ROOT / "frontend" / "dist"
if _DIST_DIR.exists():
    assets_dir = _DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")
        candidate = _DIST_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST_DIR / "index.html")
