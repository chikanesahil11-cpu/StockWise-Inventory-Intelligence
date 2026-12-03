"""FastAPI server exposing StockWise BI, Import Data, Exports & built React SPA."""

from __future__ import annotations

import io
from pathlib import Path
import sys
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.importer import (  # noqa: E402
    IMPORT_SCHEMAS,
    MAX_IMPORT_BYTES,
    build_validation_error_csv,
    commit_staged_import,
    generate_data_dictionary,
    generate_template_bytes,
    get_dataset_status,
    reset_imported_dataset,
    stage_uploaded_file,
    validate_staged_import,
)
from backend.services import (  # noqa: E402
    build_csv_export,
    build_excel_export_bytes,
    get_executive_overview_payload,
    get_insights_payload,
    get_inventory_intelligence_payload,
    get_replenishment_payload,
    get_sku_detail_payload,
    get_suppliers_payload,
    invalidate_analytics_cache,
    load_filter_metadata,
)

app = FastAPI(
    title="StockWise — Inventory & Supply Chain Intelligence API",
    version="2.0.0",
    description="Decision Intelligence API backed strictly by validated SQLite & Python analytics.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ValidateImportRequest(BaseModel):
    stage_id: str = Field(..., min_length=1)
    dataset_type: str = Field(..., min_length=1)
    sheet_name: str | None = None
    mapping: dict[str, str] = Field(default_factory=dict)


class CommitImportRequest(BaseModel):
    stage_id: str = Field(..., min_length=1)
    validation_id: str = Field(..., min_length=1)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


_DEMO_USERS: dict[str, dict[str, str]] = {
    "analyst@stockwise.demo": {
        "password": "StockWise2025!",
        "name": "Demo Analyst",
        "email": "analyst@stockwise.demo",
        "role": "Inventory & BI Analyst",
        "initials": "DA",
    },
    "lead@stockwise.demo": {
        "password": "StockWise2025!",
        "name": "Supply Chain Lead",
        "email": "lead@stockwise.demo",
        "role": "Supply Chain Manager",
        "initials": "SC",
    },
}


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
def api_health() -> dict[str, Any]:
    meta = load_filter_metadata(dataset_source="demo")
    return {
        "status": "ok",
        "product": "StockWise — Inventory & Supply Chain Intelligence",
        "min_date": meta["min_date"],
        "max_date": meta["max_date"],
        "dataset_scale": meta["dataset_scale"],
        "synthetic_notice": meta["synthetic_notice"],
        "datasets": get_dataset_status(),
    }


@app.post("/api/auth/login")
def api_auth_login(body: LoginRequest):
    email_key = body.email.strip().lower()
    record = _DEMO_USERS.get(email_key)
    if not record or body.password != record["password"]:
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Invalid email or password. Use analyst@stockwise.demo / StockWise2025! or click Demo Workspace Access."
            },
        )
    return {
        "authenticated": True,
        "user": {
            "name": record["name"],
            "email": record["email"],
            "role": record["role"],
            "initials": record["initials"],
        },
    }


@app.get("/api/datasets")
def api_datasets() -> dict[str, Any]:
    return get_dataset_status()


@app.post("/api/datasets/reset")
def api_datasets_reset() -> dict[str, Any]:
    res = reset_imported_dataset()
    invalidate_analytics_cache()
    return res


@app.get("/api/filters")
def api_filters(dataset: str = "demo") -> dict[str, Any]:
    return load_filter_metadata(dataset_source=dataset)


@app.get("/api/executive-overview")
def api_executive_overview(
    dataset: str = "demo",
    as_of_date: str | None = None,
    start_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    skus: str | None = None,
    suppliers: str | None = None,
) -> dict[str, Any]:
    return get_executive_overview_payload(
        dataset_source=dataset,
        as_of_date=as_of_date,
        start_date=start_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        skus=_split_csv_param(skus),
        suppliers=_split_csv_param(suppliers),
    )


@app.get("/api/inventory-intelligence")
def api_inventory_intelligence(
    dataset: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    skus: str | None = None,
    suppliers: str | None = None,
    abc_classes: str | None = None,
    search: str | None = None,
    sort_by: str | None = "inventory_value",
    sort_dir: str = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=250)] = 15,
) -> dict[str, Any]:
    return get_inventory_intelligence_payload(
        dataset_source=dataset,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        skus=_split_csv_param(skus),
        suppliers=_split_csv_param(suppliers),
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
    dataset: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
) -> dict[str, Any]:
    payload = get_sku_detail_payload(
        sku=sku,
        dataset_source=dataset,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )
    if payload is None:
        raise HTTPException(status_code=404, detail=f"SKU '{sku}' not found in active catalog.")
    return payload


@app.get("/api/replenishment")
def api_replenishment(
    dataset: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    skus: str | None = None,
    suppliers: str | None = None,
    actions: str | None = None,
    search: str | None = None,
    sort_by: str | None = "adv_estimated_order_cost",
    sort_dir: str = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=5, le=250)] = 15,
) -> dict[str, Any]:
    return get_replenishment_payload(
        dataset_source=dataset,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        skus=_split_csv_param(skus),
        suppliers=_split_csv_param(suppliers),
        actions=_split_csv_param(actions),
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@app.get("/api/suppliers")
def api_suppliers(
    dataset: str = "demo",
    as_of_date: str | None = None,
    suppliers: str | None = None,
    tiers: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    return get_suppliers_payload(
        dataset_source=dataset,
        as_of_date=as_of_date,
        suppliers=_split_csv_param(suppliers),
        tiers=_split_csv_param(tiers),
        search=search,
    )


@app.get("/api/insights")
def api_insights(
    dataset: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    skus: str | None = None,
    suppliers: str | None = None,
) -> dict[str, Any]:
    return get_insights_payload(
        dataset_source=dataset,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        skus=_split_csv_param(skus),
        suppliers=_split_csv_param(suppliers),
    )


# ── Import Data Endpoints ─────────────────────────────────────────────────────


@app.get("/api/import/schema")
def api_import_schema() -> dict[str, Any]:
    return {
        "max_file_size_bytes": MAX_IMPORT_BYTES,
        "supported_extensions": [".csv", ".xlsx"],
        "dataset_types": {
            k: {
                "label": v["label"],
                "description": v["description"],
                "required": v["required"],
                "optional": v["optional"],
                "types": v["types"],
            }
            for k, v in IMPORT_SCHEMAS.items()
        },
    }


@app.get("/api/import/template/{dataset_type}")
def api_import_template(dataset_type: str, fmt: str = "csv"):
    fname, media, payload = generate_template_bytes(dataset_type, fmt=fmt)
    return StreamingResponse(
        io.BytesIO(payload),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/import/data-dictionary")
def api_data_dictionary(fmt: str = "json"):
    res = generate_data_dictionary(fmt=fmt)
    if isinstance(res, dict):
        return res
    fname, media, payload = res
    return StreamingResponse(
        io.BytesIO(payload),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.post("/api/import/stage")
async def api_import_stage(
    file: UploadFile = File(...),
    dataset_type: str = Form("inventory"),
) -> dict[str, Any]:
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError(
            f"Uploaded file exceeds maximum allowed size ({MAX_IMPORT_BYTES // (1024 * 1024)} MB)."
        )
    return stage_uploaded_file(
        filename=file.filename or "upload.csv",
        raw_bytes=raw,
        dataset_type=dataset_type,
    )


@app.post("/api/import/validate")
def api_import_validate(body: ValidateImportRequest) -> dict[str, Any]:
    return validate_staged_import(
        stage_id=body.stage_id,
        dataset_type=body.dataset_type,
        sheet_name=body.sheet_name,
        mapping=body.mapping,
    )


@app.get("/api/import/errors/{validation_id}")
def api_import_errors(validation_id: str):
    payload = build_validation_error_csv(validation_id)
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="import_errors_{validation_id[:8]}.csv"'},
    )


@app.post("/api/import/commit")
def api_import_commit(body: CommitImportRequest) -> dict[str, Any]:
    res = commit_staged_import(stage_id=body.stage_id, validation_id=body.validation_id)
    invalidate_analytics_cache()
    return res


# ── Report Exports ────────────────────────────────────────────────────────────


@app.get("/api/exports/csv")
def api_export_csv(
    dataset: str = "inventory",
    dataset_source: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
    warehouses: str | None = None,
    categories: str | None = None,
    skus: str | None = None,
    suppliers: str | None = None,
):
    fname, payload = build_csv_export(
        dataset=dataset,
        dataset_source=dataset_source,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
        warehouse_codes=_split_csv_param(warehouses),
        categories=_split_csv_param(categories),
        skus=_split_csv_param(skus),
        suppliers=_split_csv_param(suppliers),
    )
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/exports/excel")
def api_export_excel(
    dataset_source: str = "demo",
    as_of_date: str | None = None,
    lookback_days: Annotated[int, Query(ge=7, le=365)] = 90,
):
    fname, payload = build_excel_export_bytes(
        dataset_source=dataset_source,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )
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
