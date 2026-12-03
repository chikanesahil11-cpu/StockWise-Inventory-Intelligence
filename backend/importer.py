"""Safe, transactional CSV/XLSX import, validation, template & dataset manager for StockWise.

Maintains strict isolation between:
- Original Demo Dataset (`config.settings.DATABASE_PATH`, never mutated by imports)
- User Imported Dataset (`data/imported/stockwise_imported.db`)
"""

from __future__ import annotations

import csv
from datetime import date, datetime
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Any
import uuid

from openpyxl import Workbook, load_workbook

import config.settings as settings
from src.database.connection import get_connection
from src.database.init_db import init_database

MAX_IMPORT_BYTES: int = 10 * 1024 * 1024  # 10 MB safety cap
ALLOWED_EXTENSIONS: tuple[str, ...] = (".csv", ".xlsx")

_IMPORT_LOCK = Lock()
_STAGED_UPLOADS: dict[str, dict[str, Any]] = {}
_VALIDATION_REPORTS: dict[str, list[dict[str, Any]]] = {}

FULFILLMENT_STATUSES = {
    "ALLOCATED",
    "SHIPPED",
    "PARTIAL_SHIPPED",
    "UNFULFILLED_STOCKOUT",
    "CANCELLED",
}
SALES_CHANNELS = {"ONLINE", "RETAIL_STORE", "B2B"}
PO_STATUSES = {"OPEN", "PARTIAL", "RECEIVED", "SHORT_CLOSED", "CANCELLED"}
MOVEMENT_TYPES = {
    "OPENING_BALANCE",
    "PO_RECEIPT",
    "SALE",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "RETURN_RESTOCKABLE",
    "ADJUSTMENT",
}


IMPORT_SCHEMAS: dict[str, dict[str, Any]] = {
    "inventory": {
        "label": "Inventory / Stock Snapshots",
        "description": "Point-in-time warehouse-SKU stock balances, unit cost, and optional dimension metadata.",
        "required": ["snapshot_date", "warehouse_code", "sku", "quantity_on_hand", "unit_cost"],
        "optional": [
            "quantity_reserved",
            "quantity_on_order",
            "warehouse_name",
            "region",
            "city",
            "product_name",
            "category",
            "sub_category",
            "unit_price",
            "supplier_code",
            "min_order_qty",
            "reorder_multiple",
            "last_receipt_date",
            "last_sale_date",
        ],
        "types": {
            "snapshot_date": "date (YYYY-MM-DD)",
            "warehouse_code": "string",
            "sku": "string",
            "quantity_on_hand": "integer >= 0",
            "unit_cost": "number >= 0",
            "quantity_reserved": "integer (0..quantity_on_hand)",
            "quantity_on_order": "integer >= 0",
            "unit_price": "number >= unit_cost",
            "min_order_qty": "integer >= 1",
            "reorder_multiple": "integer >= 1",
            "last_receipt_date": "date (YYYY-MM-DD)",
            "last_sale_date": "date (YYYY-MM-DD)",
        },
        "aliases": {
            "date": "snapshot_date",
            "as_of_date": "snapshot_date",
            "wh_code": "warehouse_code",
            "warehouse": "warehouse_code",
            "product_code": "sku",
            "item_code": "sku",
            "on_hand": "quantity_on_hand",
            "on_hand_units": "quantity_on_hand",
            "reserved": "quantity_reserved",
            "reserved_units": "quantity_reserved",
            "on_order": "quantity_on_order",
            "open_po_units": "quantity_on_order",
            "cost": "unit_cost",
            "price": "unit_price",
        },
        "sample_rows": [
            {
                "snapshot_date": "2026-01-15",
                "warehouse_code": "WH-EAST",
                "warehouse_name": "East Regional Hub",
                "region": "East",
                "city": "Kolkata",
                "sku": "IMP-SKU-101",
                "product_name": "Industrial Barcode Scanner",
                "category": "Electronics",
                "sub_category": "Peripherals",
                "quantity_on_hand": 120,
                "quantity_reserved": 10,
                "quantity_on_order": 40,
                "unit_cost": 450.0,
                "unit_price": 799.0,
                "last_receipt_date": "2026-01-05",
                "last_sale_date": "2026-01-14",
            },
            {
                "snapshot_date": "2026-01-15",
                "warehouse_code": "WH-EAST",
                "warehouse_name": "East Regional Hub",
                "region": "East",
                "city": "Kolkata",
                "sku": "IMP-SKU-102",
                "product_name": "Thermal Label Printer",
                "category": "Electronics",
                "sub_category": "Printing",
                "quantity_on_hand": 18,
                "quantity_reserved": 2,
                "quantity_on_order": 0,
                "unit_cost": 1200.0,
                "unit_price": 1899.0,
                "last_receipt_date": "2025-06-10",
                "last_sale_date": "2025-07-01",
            },
        ],
    },
    "sales": {
        "label": "Sales / Demand Transactions",
        "description": "Fulfillment-level demand lines distinguishing requested, shipped, and unfulfilled quantities.",
        "required": [
            "transaction_ref",
            "sale_date",
            "warehouse_code",
            "sku",
            "requested_qty",
            "shipped_qty",
            "unfulfilled_qty",
            "unit_price",
            "unit_cost",
            "fulfillment_status",
        ],
        "optional": ["sales_channel"],
        "types": {
            "transaction_ref": "string (unique)",
            "sale_date": "date (YYYY-MM-DD)",
            "warehouse_code": "string (existing warehouse)",
            "sku": "string (existing SKU)",
            "requested_qty": "integer > 0",
            "shipped_qty": "integer >= 0",
            "unfulfilled_qty": "integer >= 0",
            "unit_price": "number >= 0",
            "unit_cost": "number >= 0",
            "fulfillment_status": "SHIPPED | PARTIAL_SHIPPED | UNFULFILLED_STOCKOUT | ALLOCATED | CANCELLED",
            "sales_channel": "ONLINE | RETAIL_STORE | B2B",
        },
        "aliases": {
            "order_id": "transaction_ref",
            "order_ref": "transaction_ref",
            "date": "sale_date",
            "wh_code": "warehouse_code",
            "status": "fulfillment_status",
            "channel": "sales_channel",
        },
        "sample_rows": [
            {
                "transaction_ref": "IMP-SALE-0001",
                "sale_date": "2026-01-14",
                "warehouse_code": "WH-EAST",
                "sku": "IMP-SKU-101",
                "requested_qty": 12,
                "shipped_qty": 12,
                "unfulfilled_qty": 0,
                "unit_price": 799.0,
                "unit_cost": 450.0,
                "fulfillment_status": "SHIPPED",
                "sales_channel": "B2B",
            },
            {
                "transaction_ref": "IMP-SALE-0002",
                "sale_date": "2026-01-14",
                "warehouse_code": "WH-EAST",
                "sku": "IMP-SKU-102",
                "requested_qty": 5,
                "shipped_qty": 3,
                "unfulfilled_qty": 2,
                "unit_price": 1899.0,
                "unit_cost": 1200.0,
                "fulfillment_status": "PARTIAL_SHIPPED",
                "sales_channel": "ONLINE",
            },
        ],
    },
    "purchase_orders": {
        "label": "Purchase Orders & Receipts",
        "description": "Supplier purchase order headers, line quantities, expected delivery dates, and optional receipts.",
        "required": [
            "po_number",
            "supplier_code",
            "warehouse_code",
            "sku",
            "order_date",
            "expected_delivery_date",
            "status",
            "ordered_qty",
            "unit_cost",
        ],
        "optional": ["received_qty", "receipt_date"],
        "types": {
            "po_number": "string (unique)",
            "supplier_code": "string (existing supplier)",
            "warehouse_code": "string (existing warehouse)",
            "sku": "string (existing SKU)",
            "order_date": "date (YYYY-MM-DD)",
            "expected_delivery_date": "date (>= order_date)",
            "status": "OPEN | PARTIAL | RECEIVED | SHORT_CLOSED | CANCELLED",
            "ordered_qty": "integer > 0",
            "unit_cost": "number >= 0",
            "received_qty": "integer (0..ordered_qty)",
            "receipt_date": "date (>= order_date, required if received_qty > 0)",
        },
        "aliases": {
            "po_no": "po_number",
            "wh_code": "warehouse_code",
            "qty": "ordered_qty",
        },
        "sample_rows": [
            {
                "po_number": "IMP-PO-1001",
                "supplier_code": "IMP-SUP-01",
                "warehouse_code": "WH-EAST",
                "sku": "IMP-SKU-101",
                "order_date": "2026-01-01",
                "expected_delivery_date": "2026-01-06",
                "status": "RECEIVED",
                "ordered_qty": 50,
                "unit_cost": 450.0,
                "received_qty": 50,
                "receipt_date": "2026-01-05",
            },
        ],
    },
    "suppliers": {
        "label": "Supplier Master Directory",
        "description": "Supplier master records with country, promised lead times, and payment terms.",
        "required": ["supplier_code", "supplier_name", "country", "promised_lead_time_days"],
        "optional": ["payment_terms_days", "contact_email"],
        "types": {
            "supplier_code": "string (unique)",
            "supplier_name": "string",
            "country": "string",
            "promised_lead_time_days": "integer > 0",
            "payment_terms_days": "integer >= 0",
            "contact_email": "string (optional)",
        },
        "aliases": {
            "code": "supplier_code",
            "name": "supplier_name",
            "lead_time_days": "promised_lead_time_days",
        },
        "sample_rows": [
            {
                "supplier_code": "IMP-SUP-01",
                "supplier_name": "Meridian Hardware Supply",
                "country": "India",
                "promised_lead_time_days": 5,
                "payment_terms_days": 30,
                "contact_email": "ops@meridian-example.invalid",
            },
        ],
    },
    "stock_movements": {
        "label": "Stock Movements Ledger",
        "description": "Ledger inflow/outflow events enabling FIFO batch-level ageing replay.",
        "required": [
            "movement_date",
            "warehouse_code",
            "sku",
            "movement_type",
            "quantity_delta",
            "unit_cost",
        ],
        "optional": ["reference_type", "reference_id", "notes"],
        "types": {
            "movement_date": "date (YYYY-MM-DD)",
            "warehouse_code": "string (existing warehouse)",
            "sku": "string (existing SKU)",
            "movement_type": "OPENING_BALANCE | PO_RECEIPT | SALE | TRANSFER_IN | TRANSFER_OUT | RETURN_RESTOCKABLE | ADJUSTMENT",
            "quantity_delta": "integer != 0",
            "unit_cost": "number >= 0",
            "reference_type": "string (default IMPORT)",
            "reference_id": "integer (optional)",
            "notes": "string (optional)",
        },
        "aliases": {
            "date": "movement_date",
            "wh_code": "warehouse_code",
            "delta": "quantity_delta",
            "qty": "quantity_delta",
        },
        "sample_rows": [
            {
                "movement_date": "2026-01-05",
                "warehouse_code": "WH-EAST",
                "sku": "IMP-SKU-101",
                "movement_type": "OPENING_BALANCE",
                "quantity_delta": 120,
                "unit_cost": 450.0,
                "reference_type": "IMPORT",
                "reference_id": 1,
                "notes": "Initial imported opening balance",
            },
        ],
    },
}


def get_imported_dir() -> Path:
    return settings.DATA_DIR / "imported"


def get_imported_db_path() -> Path:
    return get_imported_dir() / "stockwise_imported.db"


def get_import_history_path() -> Path:
    return get_imported_dir() / "import_history.json"


def _read_history() -> list[dict[str, Any]]:
    hp = get_import_history_path()
    if not hp.exists():
        return []
    try:
        data = json.loads(hp.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _append_history(entry: dict[str, Any]) -> None:
    d = get_imported_dir()
    d.mkdir(parents=True, exist_ok=True)
    hist = _read_history()
    hist.insert(0, entry)
    get_import_history_path().write_text(json.dumps(hist[:50], indent=2), encoding="utf-8")


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    # Neutralize CSV/Excel formula injection prefixes when treated as text
    if len(s) > 1 and s[0] in ("=", "+", "@"):
        return s.lstrip("=+@").strip()
    return s


def _parse_iso_date(val: Any) -> str | None:
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    s = _safe_str(val)
    if not s:
        return None
    # Strip time component if present
    if "T" in s:
        s = s.split("T", 1)[0]
    elif " " in s and len(s.split(" ")[0]) == 10:
        s = s.split(" ", 1)[0]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def _parse_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if val.is_integer():
            return int(val)
        return None
    s = _safe_str(val).replace(",", "")
    try:
        f = float(s)
        if f.is_integer():
            return int(f)
    except ValueError:
        pass
    return None


def _parse_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = _safe_str(val).replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def get_dataset_status() -> dict[str, Any]:
    """Return status, counts, module completeness & import history for Demo vs Imported."""
    demo_exists = settings.DATABASE_PATH.exists()
    imp_path = get_imported_db_path()
    imp_exists = imp_path.exists()

    imp_counts: dict[str, int] = {
        "warehouses": 0,
        "suppliers": 0,
        "products": 0,
        "inventory_snapshots": 0,
        "sales_transactions": 0,
        "purchase_orders": 0,
        "stock_movements": 0,
    }
    imp_dates: dict[str, str | None] = {"min_date": None, "max_date": None}

    if imp_exists:
        conn = get_connection(imp_path)
        try:
            for tbl in list(imp_counts.keys()):
                imp_counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0])
            row = conn.execute(
                "SELECT MIN(snapshot_date) AS mn, MAX(snapshot_date) AS mx FROM inventory_snapshots;"
            ).fetchone()
            if row:
                imp_dates["min_date"] = row["mn"]
                imp_dates["max_date"] = row["mx"]
        finally:
            conn.close()

    availability = {
        "inventory": imp_counts["inventory_snapshots"] > 0,
        "sales": imp_counts["sales_transactions"] > 0,
        "purchase_orders": imp_counts["purchase_orders"] > 0,
        "suppliers": imp_counts["suppliers"] > 0,
        "stock_movements": imp_counts["stock_movements"] > 0,
    }

    return {
        "demo": {
            "available": demo_exists,
            "label": "Original Demo Dataset (Synthetic seed=42)",
        },
        "imported": {
            "available": imp_exists and any(v > 0 for v in imp_counts.values()),
            "label": "User Imported Dataset",
            "counts": imp_counts,
            "availability": availability,
            "min_date": imp_dates["min_date"],
            "max_date": imp_dates["max_date"],
        },
        "history": _read_history(),
    }


def reset_imported_dataset() -> dict[str, Any]:
    """Safely delete ONLY user-imported database & history. Demo DB is never touched."""
    with _IMPORT_LOCK:
        imp_path = get_imported_db_path()
        hist_path = get_import_history_path()
        if imp_path.exists():
            imp_path.unlink()
        if hist_path.exists():
            hist_path.unlink()
        _VALIDATION_REPORTS.clear()
        _STAGED_UPLOADS.clear()
    return {"reset": True, "status": get_dataset_status()}


def generate_template_bytes(dataset_type: str, fmt: str = "csv") -> tuple[str, str, bytes]:
    if dataset_type not in IMPORT_SCHEMAS:
        raise ValueError(f"Unsupported dataset_type '{dataset_type}'.")
    schema = IMPORT_SCHEMAS[dataset_type]
    columns = schema["required"] + schema["optional"]
    samples = schema["sample_rows"]

    if fmt.lower() == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = dataset_type[:31]
        ws.append(columns)
        for srow in samples:
            ws.append([srow.get(col, "") for col in columns])
        buf = io.BytesIO()
        wb.save(buf)
        return (
            f"stockwise_template_{dataset_type}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            buf.getvalue(),
        )

    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    for srow in samples:
        writer.writerow({col: srow.get(col, "") for col in columns})
    return f"stockwise_template_{dataset_type}.csv", "text/csv; charset=utf-8", out.getvalue().encode("utf-8")


def generate_data_dictionary(fmt: str = "json") -> tuple[str, str, bytes] | dict[str, Any]:
    entries = []
    for ds_key, meta in IMPORT_SCHEMAS.items():
        for col in meta["required"]:
            entries.append(
                {
                    "dataset_type": ds_key,
                    "column_name": col,
                    "requirement": "REQUIRED",
                    "expected_type_and_rules": meta["types"].get(col, "string"),
                    "aliases": ", ".join(k for k, v in meta["aliases"].items() if v == col),
                }
            )
        for col in meta["optional"]:
            entries.append(
                {
                    "dataset_type": ds_key,
                    "column_name": col,
                    "requirement": "OPTIONAL",
                    "expected_type_and_rules": meta["types"].get(col, "string"),
                    "aliases": ", ".join(k for k, v in meta["aliases"].items() if v == col),
                }
            )

    if fmt.lower() == "csv":
        out = io.StringIO()
        writer = csv.DictWriter(
            out,
            fieldnames=["dataset_type", "column_name", "requirement", "expected_type_and_rules", "aliases"],
        )
        writer.writeheader()
        writer.writerows(entries)
        return (
            "stockwise_data_dictionary.csv",
            "text/csv; charset=utf-8",
            out.getvalue().encode("utf-8"),
        )
    return {
        "max_file_size_mb": MAX_IMPORT_BYTES // (1024 * 1024),
        "supported_formats": [".csv", ".xlsx"],
        "relationships": [
            "suppliers.supplier_code -> purchase_orders.supplier_code / products.primary_supplier_id",
            "warehouses.warehouse_code -> inventory.warehouse_code, sales.warehouse_code, purchase_orders.warehouse_code, stock_movements.warehouse_code",
            "products.sku -> inventory.sku, sales.sku, purchase_orders.sku, stock_movements.sku",
        ],
        "fields": entries,
    }


def _parse_csv_bytes(raw: bytes) -> list[dict[str, Any]]:
    text = raw.decode("utf-8-sig", errors="strict")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows or not any(cell.strip() for cell in rows[0]):
        raise ValueError("Uploaded CSV file contains no header row.")
    headers = [h.strip() for h in rows[0]]
    if len(headers) != len(set(headers)):
        raise ValueError("Uploaded CSV contains duplicate column header names.")
    out: list[dict[str, Any]] = []
    for raw_row in rows[1:]:
        if not any(str(c).strip() for c in raw_row):
            continue
        padded = list(raw_row) + [""] * max(0, len(headers) - len(raw_row))
        out.append({headers[i]: padded[i] for i in range(len(headers))})
    if not out:
        raise ValueError("Uploaded CSV contains headers but zero data rows.")
    return out


def _parse_xlsx_sheets(raw: bytes) -> dict[str, list[dict[str, Any]]]:
    if not raw.startswith(b"PK"):
        raise ValueError("Invalid .xlsx file signature. Only genuine OpenXML .xlsx workbooks are accepted.")
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        sheets: dict[str, list[dict[str, Any]]] = {}
        for name in wb.sheetnames:
            ws = wb[name]
            iter_rows = ws.iter_rows(values_only=True)
            header_row = next(iter_rows, None)
            if not header_row:
                continue
            headers = [str(h).strip() if h is not None else f"col_{idx}" for idx, h in enumerate(header_row)]
            if not any(headers):
                continue
            parsed_rows: list[dict[str, Any]] = []
            for rvals in iter_rows:
                if rvals is None or not any(v is not None and str(v).strip() != "" for v in rvals):
                    continue
                padded = list(rvals) + [None] * max(0, len(headers) - len(rvals))
                parsed_rows.append({headers[i]: padded[i] for i in range(len(headers))})
            if parsed_rows:
                sheets[name] = parsed_rows
        if not sheets:
            raise ValueError("Uploaded Excel workbook contains no readable non-empty sheets.")
        return sheets
    finally:
        wb.close()


def _auto_map_columns(headers: list[str], dataset_type: str) -> dict[str, str]:
    schema = IMPORT_SCHEMAS[dataset_type]
    canonical = schema["required"] + schema["optional"]
    aliases = schema["aliases"]
    norm_lookup = {c.lower(): c for c in canonical}
    for alias, target in aliases.items():
        norm_lookup[alias.lower()] = target

    mapping: dict[str, str] = {}
    used_targets: set[str] = set()
    for hdr in headers:
        norm = hdr.strip().lower().replace(" ", "_").replace("-", "_")
        target = norm_lookup.get(norm)
        if target and target not in used_targets:
            mapping[hdr] = target
            used_targets.add(target)
    return mapping


def stage_uploaded_file(
    *,
    filename: str,
    raw_bytes: bytes,
    dataset_type: str = "inventory",
) -> dict[str, Any]:
    if dataset_type not in IMPORT_SCHEMAS:
        raise ValueError(f"Unsupported dataset_type '{dataset_type}'.")
    if len(raw_bytes) == 0:
        raise ValueError("Uploaded file is empty (0 bytes).")
    if len(raw_bytes) > MAX_IMPORT_BYTES:
        raise ValueError(
            f"File exceeds maximum allowed size of {MAX_IMPORT_BYTES // (1024 * 1024)} MB."
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported file extension. Upload only .csv or .xlsx files.")

    file_hash = hashlib.sha256(raw_bytes).hexdigest()
    if ext == ".csv":
        try:
            sheets = {"CSV": _parse_csv_bytes(raw_bytes)}
        except UnicodeDecodeError as exc:
            raise ValueError("CSV file is not valid UTF-8 text.") from exc
    else:
        sheets = _parse_xlsx_sheets(raw_bytes)

    sheet_names = list(sheets.keys())
    active_sheet = sheet_names[0]
    rows = sheets[active_sheet]
    headers = list(rows[0].keys())
    suggested_mapping = _auto_map_columns(headers, dataset_type)

    stage_id = str(uuid.uuid4())
    with _IMPORT_LOCK:
        if len(_STAGED_UPLOADS) > 15:
            oldest = next(iter(_STAGED_UPLOADS))
            _STAGED_UPLOADS.pop(oldest, None)
        _STAGED_UPLOADS[stage_id] = {
            "filename": Path(filename).name,
            "ext": ext,
            "file_hash": file_hash,
            "sheets": sheets,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }

    schema = IMPORT_SCHEMAS[dataset_type]
    return {
        "stage_id": stage_id,
        "filename": Path(filename).name,
        "file_hash": file_hash,
        "sheet_names": sheet_names,
        "active_sheet": active_sheet,
        "total_rows": len(rows),
        "detected_columns": headers,
        "suggested_mapping": suggested_mapping,
        "required_fields": schema["required"],
        "optional_fields": schema["optional"],
        "preview_rows": [{k: _safe_str(v) for k, v in r.items()} for r in rows[:8]],
    }


def _existing_refs_in_imported_db() -> dict[str, set[Any]]:
    imp_path = get_imported_db_path()
    refs: dict[str, set[Any]] = {
        "warehouses": set(),
        "skus": set(),
        "suppliers": set(),
        "po_numbers": set(),
        "transaction_refs": set(),
        "snapshots": set(),
    }
    if not imp_path.exists():
        return refs
    conn = get_connection(imp_path)
    try:
        refs["warehouses"] = {r[0] for r in conn.execute("SELECT warehouse_code FROM warehouses;").fetchall()}
        refs["skus"] = {r[0] for r in conn.execute("SELECT sku FROM products;").fetchall()}
        refs["suppliers"] = {r[0] for r in conn.execute("SELECT supplier_code FROM suppliers;").fetchall()}
        refs["po_numbers"] = {r[0] for r in conn.execute("SELECT po_number FROM purchase_orders;").fetchall()}
        refs["transaction_refs"] = {r[0] for r in conn.execute("SELECT transaction_ref FROM sales_transactions;").fetchall()}
        refs["snapshots"] = {
            (r[0], r[1], r[2])
            for r in conn.execute(
                """
                SELECT s.snapshot_date, w.warehouse_code, p.sku
                FROM inventory_snapshots s
                JOIN warehouses w ON s.warehouse_id = w.warehouse_id
                JOIN products p ON s.product_id = p.product_id;
                """
            ).fetchall()
        }
    finally:
        conn.close()
    return refs


def validate_staged_import(
    *,
    stage_id: str,
    dataset_type: str,
    sheet_name: str | None,
    mapping: dict[str, str],
) -> dict[str, Any]:
    if dataset_type not in IMPORT_SCHEMAS:
        raise ValueError(f"Unsupported dataset_type '{dataset_type}'.")
    with _IMPORT_LOCK:
        staged = _STAGED_UPLOADS.get(stage_id)
    if not staged:
        raise ValueError("Staged upload session expired or not found. Please re-upload your file.")

    sheets = staged["sheets"]
    chosen_sheet = sheet_name if sheet_name in sheets else list(sheets.keys())[0]
    raw_rows = sheets[chosen_sheet]
    schema = IMPORT_SCHEMAS[dataset_type]
    required = schema["required"]

    # Clean reverse mapping: target_field -> source_column
    rev_map: dict[str, str] = {}
    for src_col, target_field in mapping.items():
        if target_field and target_field != "__ignore__":
            rev_map[target_field] = src_col

    missing_required_cols = [req for req in required if req not in rev_map]
    unmapped_columns = [h for h in raw_rows[0].keys() if not mapping.get(h) or mapping.get(h) == "__ignore__"]

    refs = _existing_refs_in_imported_db()
    seen_keys: set[Any] = set()
    valid_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    missing_values_count = 0
    duplicates_count = 0

    # Duplicate-file detection against history
    hist = _read_history()
    if any(
        h.get("file_hash") == staged["file_hash"]
        and h.get("dataset_type") == dataset_type
        and h.get("status") == "COMMITTED"
        for h in hist
    ):
        warnings.append(
            "An identical file for this dataset type was already imported previously; duplicate identifiers will be rejected."
        )

    if missing_required_cols:
        warnings.append(
            f"Missing required column mappings: {', '.join(missing_required_cols)}"
        )

    for idx, raw_r in enumerate(raw_rows, start=2):  # 1-based header = row 1, data starts row 2
        mapped = {tgt: raw_r.get(src) for tgt, src in rev_map.items()}
        row_errs: list[str] = []
        if missing_required_cols:
            row_errs.append(f"Unmapped required columns: {', '.join(missing_required_cols)}")

        for req in required:
            if req in rev_map and _safe_str(mapped.get(req)) == "":
                missing_values_count += 1
                row_errs.append(f"Missing required value for '{req}'")

        cleaned: dict[str, Any] = {}
        if not row_errs:
            if dataset_type == "suppliers":
                code = _safe_str(mapped["supplier_code"])
                name = _safe_str(mapped["supplier_name"])
                country = _safe_str(mapped["country"])
                lt = _parse_int(mapped["promised_lead_time_days"])
                terms = _parse_int(mapped.get("payment_terms_days"))
                if terms is None and _safe_str(mapped.get("payment_terms_days")) == "":
                    terms = 30
                if lt is None or lt <= 0:
                    row_errs.append("promised_lead_time_days must be an integer > 0")
                if terms is None or terms < 0:
                    row_errs.append("payment_terms_days must be an integer >= 0")
                if code in seen_keys or code in refs["suppliers"]:
                    duplicates_count += 1
                    row_errs.append(f"Duplicate supplier_code '{code}'")
                else:
                    seen_keys.add(code)
                cleaned = {
                    "supplier_code": code,
                    "supplier_name": name,
                    "country": country,
                    "promised_lead_time_days": lt,
                    "payment_terms_days": terms,
                    "contact_email": _safe_str(mapped.get("contact_email")) or None,
                }

            elif dataset_type == "inventory":
                sdate = _parse_iso_date(mapped["snapshot_date"])
                wh = _safe_str(mapped["warehouse_code"])
                sku = _safe_str(mapped["sku"])
                qoh = _parse_int(mapped["quantity_on_hand"])
                ucost = _parse_float(mapped["unit_cost"])
                qres = _parse_int(mapped.get("quantity_reserved"))
                if qres is None and _safe_str(mapped.get("quantity_reserved")) == "":
                    qres = 0
                qord = _parse_int(mapped.get("quantity_on_order"))
                if qord is None and _safe_str(mapped.get("quantity_on_order")) == "":
                    qord = 0
                uprice = _parse_float(mapped.get("unit_price"))
                if uprice is None and _safe_str(mapped.get("unit_price")) == "" and ucost is not None:
                    uprice = round(ucost * 1.4, 2)
                moq = _parse_int(mapped.get("min_order_qty"))
                if moq is None and _safe_str(mapped.get("min_order_qty")) == "":
                    moq = 1
                mult = _parse_int(mapped.get("reorder_multiple"))
                if mult is None and _safe_str(mapped.get("reorder_multiple")) == "":
                    mult = 1
                lrec = _parse_iso_date(mapped.get("last_receipt_date"))
                if _safe_str(mapped.get("last_receipt_date")) and lrec is None:
                    row_errs.append("last_receipt_date must be YYYY-MM-DD")
                lsale = _parse_iso_date(mapped.get("last_sale_date"))
                if _safe_str(mapped.get("last_sale_date")) and lsale is None:
                    row_errs.append("last_sale_date must be YYYY-MM-DD")

                if sdate is None:
                    row_errs.append("snapshot_date must be a valid YYYY-MM-DD date")
                if qoh is None or qoh < 0:
                    row_errs.append("quantity_on_hand must be an integer >= 0")
                if ucost is None or ucost < 0:
                    row_errs.append("unit_cost must be a number >= 0")
                if qres is None or qres < 0 or (qoh is not None and qres > qoh):
                    row_errs.append("quantity_reserved must satisfy 0 <= quantity_reserved <= quantity_on_hand")
                if qord is None or qord < 0:
                    row_errs.append("quantity_on_order must be an integer >= 0")
                if uprice is None or (ucost is not None and uprice < ucost):
                    row_errs.append("unit_price must be >= unit_cost")
                if moq is None or moq < 1 or mult is None or mult < 1:
                    row_errs.append("min_order_qty and reorder_multiple must be integers >= 1")

                sup_code = _safe_str(mapped.get("supplier_code"))
                if sup_code and sup_code not in refs["suppliers"]:
                    row_errs.append(f"Unknown supplier_code '{sup_code}'. Import suppliers first or leave blank.")

                k = (sdate, wh, sku)
                if k in seen_keys or k in refs["snapshots"]:
                    duplicates_count += 1
                    row_errs.append(f"Duplicate snapshot key ({sdate}, {wh}, {sku})")
                else:
                    seen_keys.add(k)

                cleaned = {
                    "snapshot_date": sdate,
                    "warehouse_code": wh,
                    "warehouse_name": _safe_str(mapped.get("warehouse_name")) or f"Warehouse {wh}",
                    "region": _safe_str(mapped.get("region")) or "Imported",
                    "city": _safe_str(mapped.get("city")) or "Imported",
                    "sku": sku,
                    "product_name": _safe_str(mapped.get("product_name")) or f"Product {sku}",
                    "category": _safe_str(mapped.get("category")) or "Uncategorized",
                    "sub_category": _safe_str(mapped.get("sub_category")) or "General",
                    "supplier_code": sup_code or None,
                    "quantity_on_hand": qoh,
                    "quantity_reserved": qres,
                    "quantity_on_order": qord,
                    "unit_cost": ucost,
                    "unit_price": uprice,
                    "min_order_qty": moq,
                    "reorder_multiple": mult,
                    "last_receipt_date": lrec,
                    "last_sale_date": lsale,
                }

            elif dataset_type == "sales":
                tref = _safe_str(mapped["transaction_ref"])
                sdate = _parse_iso_date(mapped["sale_date"])
                wh = _safe_str(mapped["warehouse_code"])
                sku = _safe_str(mapped["sku"])
                req_q = _parse_int(mapped["requested_qty"])
                ship_q = _parse_int(mapped["shipped_qty"])
                unful_q = _parse_int(mapped["unfulfilled_qty"])
                uprice = _parse_float(mapped["unit_price"])
                ucost = _parse_float(mapped["unit_cost"])
                status = _safe_str(mapped["fulfillment_status"]).upper()
                chan = _safe_str(mapped.get("sales_channel")).upper() or "ONLINE"

                if sdate is None:
                    row_errs.append("sale_date must be YYYY-MM-DD")
                if wh not in refs["warehouses"]:
                    row_errs.append(f"Unknown warehouse_code '{wh}' (import inventory/warehouses first)")
                if sku not in refs["skus"]:
                    row_errs.append(f"Unknown sku '{sku}' (import inventory/products first)")
                if req_q is None or req_q <= 0 or ship_q is None or ship_q < 0 or unful_q is None or unful_q < 0:
                    row_errs.append("Quantities must satisfy requested_qty > 0, shipped_qty >= 0, unfulfilled_qty >= 0")
                if uprice is None or uprice < 0 or ucost is None or ucost < 0:
                    row_errs.append("unit_price and unit_cost must be >= 0")
                if status not in FULFILLMENT_STATUSES:
                    row_errs.append(f"Unsupported fulfillment_status '{status}'")
                elif req_q is not None and ship_q is not None and unful_q is not None:
                    if status == "SHIPPED" and (ship_q != req_q or unful_q != 0):
                        row_errs.append("SHIPPED requires shipped_qty == requested_qty and unfulfilled_qty == 0")
                    elif status == "PARTIAL_SHIPPED" and (ship_q <= 0 or ship_q >= req_q or ship_q + unful_q != req_q):
                        row_errs.append("PARTIAL_SHIPPED requires 0 < shipped_qty < requested_qty and shipped+unfulfilled=requested")
                    elif status == "UNFULFILLED_STOCKOUT" and (ship_q != 0 or unful_q != req_q):
                        row_errs.append("UNFULFILLED_STOCKOUT requires shipped_qty == 0 and unfulfilled_qty == requested_qty")
                    elif status in {"ALLOCATED", "CANCELLED"} and (ship_q != 0 or unful_q != 0):
                        row_errs.append(f"{status} requires shipped_qty == 0 and unfulfilled_qty == 0")
                if chan not in SALES_CHANNELS:
                    row_errs.append(f"Unsupported sales_channel '{chan}'")
                if tref in seen_keys or tref in refs["transaction_refs"]:
                    duplicates_count += 1
                    row_errs.append(f"Duplicate transaction_ref '{tref}'")
                else:
                    seen_keys.add(tref)

                cleaned = {
                    "transaction_ref": tref,
                    "sale_date": sdate,
                    "warehouse_code": wh,
                    "sku": sku,
                    "requested_qty": req_q,
                    "shipped_qty": ship_q,
                    "unfulfilled_qty": unful_q,
                    "unit_price": uprice,
                    "unit_cost": ucost,
                    "sales_channel": chan,
                    "fulfillment_status": status,
                }

            elif dataset_type == "purchase_orders":
                po_num = _safe_str(mapped["po_number"])
                sup = _safe_str(mapped["supplier_code"])
                wh = _safe_str(mapped["warehouse_code"])
                sku = _safe_str(mapped["sku"])
                odate = _parse_iso_date(mapped["order_date"])
                edate = _parse_iso_date(mapped["expected_delivery_date"])
                status = _safe_str(mapped["status"]).upper()
                oqty = _parse_int(mapped["ordered_qty"])
                ucost = _parse_float(mapped["unit_cost"])
                rqty = _parse_int(mapped.get("received_qty"))
                if rqty is None and _safe_str(mapped.get("received_qty")) == "":
                    rqty = 0
                rdate = _parse_iso_date(mapped.get("receipt_date"))

                if odate is None or edate is None:
                    row_errs.append("order_date and expected_delivery_date must be YYYY-MM-DD")
                elif edate < odate:
                    row_errs.append("expected_delivery_date cannot be before order_date")
                if sup not in refs["suppliers"]:
                    row_errs.append(f"Unknown supplier_code '{sup}' (import suppliers first)")
                if wh not in refs["warehouses"]:
                    row_errs.append(f"Unknown warehouse_code '{wh}' (import inventory first)")
                if sku not in refs["skus"]:
                    row_errs.append(f"Unknown sku '{sku}' (import inventory first)")
                if status not in PO_STATUSES:
                    row_errs.append(f"Unsupported status '{status}'")
                if oqty is None or oqty <= 0 or ucost is None or ucost < 0:
                    row_errs.append("ordered_qty must be > 0 and unit_cost >= 0")
                if rqty is None or rqty < 0 or (oqty is not None and rqty > oqty):
                    row_errs.append("received_qty must satisfy 0 <= received_qty <= ordered_qty")
                if rqty and rqty > 0:
                    if rdate is None:
                        row_errs.append("receipt_date (YYYY-MM-DD) is required when received_qty > 0")
                    elif odate and rdate < odate:
                        row_errs.append("receipt_date cannot be before order_date")
                if po_num in seen_keys or po_num in refs["po_numbers"]:
                    duplicates_count += 1
                    row_errs.append(f"Duplicate po_number '{po_num}'")
                else:
                    seen_keys.add(po_num)

                cleaned = {
                    "po_number": po_num,
                    "supplier_code": sup,
                    "warehouse_code": wh,
                    "sku": sku,
                    "order_date": odate,
                    "expected_delivery_date": edate,
                    "status": status,
                    "ordered_qty": oqty,
                    "unit_cost": ucost,
                    "received_qty": rqty,
                    "receipt_date": rdate,
                }

            elif dataset_type == "stock_movements":
                mdate = _parse_iso_date(mapped["movement_date"])
                wh = _safe_str(mapped["warehouse_code"])
                sku = _safe_str(mapped["sku"])
                mtype = _safe_str(mapped["movement_type"]).upper()
                delta = _parse_int(mapped["quantity_delta"])
                ucost = _parse_float(mapped["unit_cost"])
                ref_type = _safe_str(mapped.get("reference_type")) or "IMPORT"
                ref_id = _parse_int(mapped.get("reference_id"))

                if mdate is None:
                    row_errs.append("movement_date must be YYYY-MM-DD")
                if wh not in refs["warehouses"]:
                    row_errs.append(f"Unknown warehouse_code '{wh}' (import inventory first)")
                if sku not in refs["skus"]:
                    row_errs.append(f"Unknown sku '{sku}' (import inventory first)")
                if mtype not in MOVEMENT_TYPES:
                    row_errs.append(f"Unsupported movement_type '{mtype}'")
                if delta is None or delta == 0:
                    row_errs.append("quantity_delta must be a non-zero integer")
                if ucost is None or ucost < 0:
                    row_errs.append("unit_cost must be >= 0")

                cleaned = {
                    "movement_date": mdate,
                    "warehouse_code": wh,
                    "sku": sku,
                    "movement_type": mtype,
                    "quantity_delta": delta,
                    "unit_cost": ucost,
                    "reference_type": ref_type,
                    "reference_id": ref_id,
                    "notes": _safe_str(mapped.get("notes")) or None,
                }

        if row_errs:
            errors.append({"row_number": idx, "errors": row_errs, "raw": {k: _safe_str(v) for k, v in mapped.items()}})
        else:
            valid_rows.append(cleaned)

    validation_id = str(uuid.uuid4())
    with _IMPORT_LOCK:
        _VALIDATION_REPORTS[validation_id] = errors
        staged["last_validation"] = {
            "validation_id": validation_id,
            "dataset_type": dataset_type,
            "sheet_name": chosen_sheet,
            "valid_rows": valid_rows,
            "rejected_count": len(errors),
        }

    return {
        "validation_id": validation_id,
        "stage_id": stage_id,
        "filename": staged["filename"],
        "dataset_type": dataset_type,
        "sheet_name": chosen_sheet,
        "total_rows": len(raw_rows),
        "valid_rows": len(valid_rows),
        "rejected_rows": len(errors),
        "duplicates_count": duplicates_count,
        "missing_values_count": missing_values_count,
        "unmapped_columns": unmapped_columns,
        "warnings": warnings,
        "preview_valid_rows": valid_rows[:8],
        "errors_preview": errors[:30],
    }


def build_validation_error_csv(validation_id: str) -> bytes:
    with _IMPORT_LOCK:
        errors = _VALIDATION_REPORTS.get(validation_id)
    if errors is None:
        raise ValueError("Validation report not found or expired.")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["row_number", "errors", "row_data"])
    writer.writeheader()
    for err in errors:
        writer.writerow(
            {
                "row_number": err["row_number"],
                "errors": " | ".join(err["errors"]),
                "row_data": json.dumps(err["raw"]),
            }
        )
    return buf.getvalue().encode("utf-8")


def commit_staged_import(
    *,
    stage_id: str,
    validation_id: str,
) -> dict[str, Any]:
    """Commit validated rows atomically into data/imported/stockwise_imported.db."""
    with _IMPORT_LOCK:
        staged = _STAGED_UPLOADS.get(stage_id)
        if not staged or "last_validation" not in staged:
            raise ValueError("Validated session not found. Run validation before committing.")
        val_meta = staged["last_validation"]
        if val_meta["validation_id"] != validation_id:
            raise ValueError("Validation ID mismatch. Please re-validate before importing.")
        valid_rows: list[dict[str, Any]] = val_meta["valid_rows"]
        rejected_count: int = int(val_meta["rejected_count"])
        dataset_type: str = val_meta["dataset_type"]
        if not valid_rows:
            raise ValueError("Zero valid rows to import. Resolve validation errors first.")

        imp_path = get_imported_db_path()
        imp_path.parent.mkdir(parents=True, exist_ok=True)
        if not imp_path.exists():
            init_database(db_path=imp_path, reset=False)

        conn = get_connection(imp_path)
        try:
            conn.execute("BEGIN")
            if dataset_type == "suppliers":
                for r in valid_rows:
                    conn.execute(
                        """
                        INSERT INTO suppliers (
                            supplier_code, supplier_name, country, contact_email,
                            promised_lead_time_days, payment_terms_days, is_active
                        ) VALUES (?, ?, ?, ?, ?, ?, 1);
                        """,
                        (
                            r["supplier_code"],
                            r["supplier_name"],
                            r["country"],
                            r["contact_email"],
                            r["promised_lead_time_days"],
                            r["payment_terms_days"],
                        ),
                    )

            elif dataset_type == "inventory":
                # Ensure a default placeholder supplier exists for ad-hoc catalog items without explicit supplier
                default_sup_id = conn.execute(
                    "SELECT supplier_id FROM suppliers WHERE supplier_code = 'SUP-IMPORT';"
                ).fetchone()
                if default_sup_id is None:
                    cur = conn.execute(
                        """
                        INSERT INTO suppliers (
                            supplier_code, supplier_name, country, promised_lead_time_days, payment_terms_days, is_active
                        ) VALUES ('SUP-IMPORT', 'Imported Default Supplier', 'Unspecified', 7, 30, 1);
                        """
                    )
                    default_sup_id_val = int(cur.lastrowid)
                else:
                    default_sup_id_val = int(default_sup_id[0])

                for r in valid_rows:
                    wh_row = conn.execute(
                        "SELECT warehouse_id FROM warehouses WHERE warehouse_code = ?;",
                        (r["warehouse_code"],),
                    ).fetchone()
                    if wh_row is None:
                        wh_cur = conn.execute(
                            """
                            INSERT INTO warehouses (warehouse_code, warehouse_name, city, region, is_active)
                            VALUES (?, ?, ?, ?, 1);
                            """,
                            (r["warehouse_code"], r["warehouse_name"], r["city"], r["region"]),
                        )
                        wh_id = int(wh_cur.lastrowid)
                    else:
                        wh_id = int(wh_row[0])

                    if r["supplier_code"]:
                        sup_id_row = conn.execute(
                            "SELECT supplier_id FROM suppliers WHERE supplier_code = ?;",
                            (r["supplier_code"],),
                        ).fetchone()
                        sup_id = int(sup_id_row[0])
                    else:
                        sup_id = default_sup_id_val

                    prod_row = conn.execute(
                        "SELECT product_id FROM products WHERE sku = ?;", (r["sku"],)
                    ).fetchone()
                    if prod_row is None:
                        p_cur = conn.execute(
                            """
                            INSERT INTO products (
                                sku, product_name, category, sub_category, primary_supplier_id,
                                unit_cost, unit_price, min_order_qty, reorder_multiple, is_active
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
                            """,
                            (
                                r["sku"],
                                r["product_name"],
                                r["category"],
                                r["sub_category"],
                                sup_id,
                                r["unit_cost"],
                                r["unit_price"],
                                r["min_order_qty"],
                                r["reorder_multiple"],
                            ),
                        )
                        prod_id = int(p_cur.lastrowid)
                    else:
                        prod_id = int(prod_row[0])

                    stock_val = round(r["quantity_on_hand"] * r["unit_cost"], 2)
                    conn.execute(
                        """
                        INSERT INTO inventory_snapshots (
                            snapshot_date, warehouse_id, product_id, quantity_on_hand,
                            quantity_reserved, quantity_on_order, unit_cost, stock_value,
                            last_receipt_date, last_sale_date
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            r["snapshot_date"],
                            wh_id,
                            prod_id,
                            r["quantity_on_hand"],
                            r["quantity_reserved"],
                            r["quantity_on_order"],
                            r["unit_cost"],
                            stock_val,
                            r["last_receipt_date"],
                            r["last_sale_date"],
                        ),
                    )

            elif dataset_type == "sales":
                wh_map = {r[0]: int(r[1]) for r in conn.execute("SELECT warehouse_code, warehouse_id FROM warehouses;")}
                sku_map = {r[0]: int(r[1]) for r in conn.execute("SELECT sku, product_id FROM products;")}
                for r in valid_rows:
                    conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty, unit_price,
                            unit_cost, sales_channel, fulfillment_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            r["transaction_ref"],
                            r["sale_date"],
                            wh_map[r["warehouse_code"]],
                            sku_map[r["sku"]],
                            r["requested_qty"],
                            r["shipped_qty"],
                            r["unfulfilled_qty"],
                            r["unit_price"],
                            r["unit_cost"],
                            r["sales_channel"],
                            r["fulfillment_status"],
                        ),
                    )

            elif dataset_type == "purchase_orders":
                wh_map = {r[0]: int(r[1]) for r in conn.execute("SELECT warehouse_code, warehouse_id FROM warehouses;")}
                sku_map = {r[0]: int(r[1]) for r in conn.execute("SELECT sku, product_id FROM products;")}
                sup_map = {r[0]: int(r[1]) for r in conn.execute("SELECT supplier_code, supplier_id FROM suppliers;")}
                for r in valid_rows:
                    po_cur = conn.execute(
                        """
                        INSERT INTO purchase_orders (
                            po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status
                        ) VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (
                            r["po_number"],
                            sup_map[r["supplier_code"]],
                            wh_map[r["warehouse_code"]],
                            r["order_date"],
                            r["expected_delivery_date"],
                            r["status"],
                        ),
                    )
                    po_id = int(po_cur.lastrowid)
                    poi_cur = conn.execute(
                        """
                        INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost)
                        VALUES (?, ?, ?, ?);
                        """,
                        (po_id, sku_map[r["sku"]], r["ordered_qty"], r["unit_cost"]),
                    )
                    po_item_id = int(poi_cur.lastrowid)
                    if r["received_qty"] and r["received_qty"] > 0:
                        pr_cur = conn.execute(
                            """
                            INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date, notes)
                            VALUES (?, ?, ?, 'Imported receipt');
                            """,
                            (f"REC-{r['po_number']}", po_id, r["receipt_date"]),
                        )
                        conn.execute(
                            """
                            INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost)
                            VALUES (?, ?, ?, ?);
                            """,
                            (int(pr_cur.lastrowid), po_item_id, r["received_qty"], r["unit_cost"]),
                        )

            elif dataset_type == "stock_movements":
                wh_map = {r[0]: int(r[1]) for r in conn.execute("SELECT warehouse_code, warehouse_id FROM warehouses;")}
                sku_map = {r[0]: int(r[1]) for r in conn.execute("SELECT sku, product_id FROM products;")}
                for r in valid_rows:
                    conn.execute(
                        """
                        INSERT INTO stock_movements (
                            movement_date, warehouse_id, product_id, movement_type,
                            quantity_delta, unit_cost, reference_type, reference_id, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            r["movement_date"],
                            wh_map[r["warehouse_code"]],
                            sku_map[r["sku"]],
                            r["movement_type"],
                            r["quantity_delta"],
                            r["unit_cost"],
                            r["reference_type"],
                            r["reference_id"],
                            r["notes"],
                        ),
                    )

            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise ValueError(f"Transactional import rolled back: {exc}") from exc
        finally:
            conn.close()

        history_entry = {
            "id": validation_id,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "filename": staged["filename"],
            "dataset_type": dataset_type,
            "sheet_name": val_meta["sheet_name"],
            "imported_rows": len(valid_rows),
            "rejected_rows": rejected_count,
            "file_hash": staged["file_hash"],
            "status": "COMMITTED",
        }
        _append_history(history_entry)

    return {
        "status": "COMMITTED",
        "imported_rows": len(valid_rows),
        "rejected_rows": rejected_count,
        "dataset_type": dataset_type,
        "filename": staged["filename"],
        "validation_id": validation_id,
        "dataset_status": get_dataset_status(),
    }
