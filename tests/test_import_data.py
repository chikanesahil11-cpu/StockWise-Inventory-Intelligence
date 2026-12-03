"""Comprehensive QA tests for StockWise CSV/XLSX Import Data & Dataset Isolation."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook

import config.settings as settings
from backend.importer import (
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
from backend.services import (
    build_csv_export,
    build_excel_export_bytes,
    get_executive_overview_payload,
    get_inventory_intelligence_payload,
    get_suppliers_payload,
    invalidate_analytics_cache,
)


class TestImportDataAndIsolation(unittest.TestCase):
    """Verifies templates, validation, transactional commit, isolation & exports."""

    tmpdir: tempfile.TemporaryDirectory[str]
    temp_data_dir: Path
    demo_sha_before: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.temp_data_dir = Path(cls.tmpdir.name) / "data"
        cls.temp_data_dir.mkdir(parents=True, exist_ok=True)
        cls.demo_sha_before = (
            hashlib.sha256(settings.DATABASE_PATH.read_bytes()).hexdigest()
            if settings.DATABASE_PATH.exists()
            else ""
        )

    @classmethod
    def tearDownClass(cls) -> None:
        invalidate_analytics_cache()
        cls.tmpdir.cleanup()

    def setUp(self) -> None:
        self.patcher = patch.object(settings, "DATA_DIR", self.temp_data_dir)
        self.patcher.start()
        reset_imported_dataset()
        invalidate_analytics_cache()

    def tearDown(self) -> None:
        reset_imported_dataset()
        invalidate_analytics_cache()
        self.patcher.stop()
        if self.demo_sha_before:
            demo_sha_after = hashlib.sha256(settings.DATABASE_PATH.read_bytes()).hexdigest()
            self.assertEqual(
                self.demo_sha_before, demo_sha_after, "Import tests mutated production Demo DB!"
            )

    def test_01_templates_and_data_dictionary(self) -> None:
        for dtype in ("inventory", "sales", "purchase_orders", "suppliers", "stock_movements"):
            fname_csv, _, raw_csv = generate_template_bytes(dtype, fmt="csv")
            self.assertTrue(fname_csv.endswith(".csv"))
            self.assertGreater(len(raw_csv), 20)

            fname_xl, _, raw_xl = generate_template_bytes(dtype, fmt="xlsx")
            self.assertTrue(fname_xl.endswith(".xlsx"))
            self.assertTrue(raw_xl.startswith(b"PK"))

        dd_json = generate_data_dictionary(fmt="json")
        self.assertIsInstance(dd_json, dict)
        self.assertGreater(len(dd_json["fields"]), 30)
        dd_name, _, dd_csv = generate_data_dictionary(fmt="csv")
        self.assertEqual(dd_name, "stockwise_data_dictionary.csv")
        self.assertIn(b"dataset_type,column_name", dd_csv)

    def test_02_reject_malformed_empty_oversized_and_unsafe_files(self) -> None:
        with self.assertRaises(ValueError):
            stage_uploaded_file(filename="empty.csv", raw_bytes=b"", dataset_type="inventory")
        with self.assertRaises(ValueError):
            stage_uploaded_file(
                filename="huge.csv",
                raw_bytes=b"a" * (MAX_IMPORT_BYTES + 1),
                dataset_type="inventory",
            )
        with self.assertRaises(ValueError):
            stage_uploaded_file(filename="bad.exe", raw_bytes=b"MZ...", dataset_type="inventory")
        with self.assertRaises(ValueError):
            stage_uploaded_file(
                filename="fake.xlsx", raw_bytes=b"NOT_A_ZIP_HEADER", dataset_type="inventory"
            )

    def test_03_csv_validation_errors_duplicates_and_error_report(self) -> None:
        bad_csv = (
            "snapshot_date,warehouse_code,sku,quantity_on_hand,quantity_reserved,unit_cost,unit_price\n"
            "2026-01-15,WH-T1,SKU-T1,100,10,50.0,80.0\n"
            "2026-01-15,WH-T1,SKU-T1,100,10,50.0,80.0\n"  # Duplicate key
            "BAD-DATE,WH-T1,SKU-T2,-5,10,50.0,40.0\n"       # Bad date, neg qty, res > oh, price < cost
        ).encode("utf-8")

        staged = stage_uploaded_file(
            filename="mixed_inventory.csv", raw_bytes=bad_csv, dataset_type="inventory"
        )
        val = validate_staged_import(
            stage_id=staged["stage_id"],
            dataset_type="inventory",
            sheet_name=None,
            mapping=staged["suggested_mapping"],
        )
        self.assertEqual(val["total_rows"], 3)
        self.assertEqual(val["valid_rows"], 1)
        self.assertEqual(val["rejected_rows"], 2)
        self.assertEqual(val["duplicates_count"], 1)
        err_csv = build_validation_error_csv(val["validation_id"]).decode("utf-8")
        self.assertIn("Duplicate snapshot key", err_csv)
        self.assertIn("snapshot_date must be a valid YYYY-MM-DD", err_csv)

    def test_04_end_to_end_xlsx_and_csv_import_analytics_and_exports(self) -> None:
        # 1. Import Suppliers via XLSX with custom aliased column headers
        wb = Workbook()
        ws = wb.active
        ws.title = "Vendors"
        ws.append(["code", "name", "country", "lead_time_days"])
        ws.append(["SUP-IMP-1", "Polaris Supply Co", "India", 4])
        buf = io.BytesIO()
        wb.save(buf)

        st_sup = stage_uploaded_file(
            filename="vendors.xlsx", raw_bytes=buf.getvalue(), dataset_type="suppliers"
        )
        self.assertEqual(st_sup["sheet_names"], ["Vendors"])
        val_sup = validate_staged_import(
            stage_id=st_sup["stage_id"],
            dataset_type="suppliers",
            sheet_name="Vendors",
            mapping=st_sup["suggested_mapping"],
        )
        self.assertEqual(val_sup["valid_rows"], 1)
        commit_staged_import(stage_id=st_sup["stage_id"], validation_id=val_sup["validation_id"])

        # 2. Import Inventory via CSV (without sales/movements yet -> verify partial completeness)
        _, _, inv_tpl = generate_template_bytes("inventory", fmt="csv")
        st_inv = stage_uploaded_file(
            filename="inv.csv", raw_bytes=inv_tpl, dataset_type="inventory"
        )
        val_inv = validate_staged_import(
            stage_id=st_inv["stage_id"],
            dataset_type="inventory",
            sheet_name=None,
            mapping=st_inv["suggested_mapping"],
        )
        self.assertEqual(val_inv["valid_rows"], 2)
        com_inv = commit_staged_import(
            stage_id=st_inv["stage_id"], validation_id=val_inv["validation_id"]
        )
        self.assertEqual(com_inv["imported_rows"], 2)

        # Partial dataset checks (sales=False, fifo_ageing=False, inventory=True)
        ov_partial = get_executive_overview_payload(dataset_source="imported")
        self.assertEqual(ov_partial["dataset_source"], "imported")
        self.assertTrue(ov_partial["availability"]["inventory"])
        self.assertFalse(ov_partial["availability"]["sales"])
        # Expected valuation: 120 * 450 + 18 * 1200 = 54000 + 21600 = 75600.0
        self.assertEqual(ov_partial["kpis"]["inventory_value"], 75600.0)
        self.assertEqual(ov_partial["kpis"]["on_hand_units"], 138)

        inv_partial = get_inventory_intelligence_payload(dataset_source="imported")
        self.assertFalse(inv_partial["availability"]["fifo_ageing"])
        self.assertEqual(inv_partial["sku_table"]["total"], 2)

        # 3. Verify FK rejection when Sales references non-existent SKU
        bad_sale = (
            "transaction_ref,sale_date,warehouse_code,sku,requested_qty,shipped_qty,unfulfilled_qty,unit_price,unit_cost,fulfillment_status\n"
            "S-ERR-1,2026-01-15,WH-EAST,MISSING-SKU,5,5,0,100,60,SHIPPED\n"
        ).encode("utf-8")
        st_bad_s = stage_uploaded_file(
            filename="bad_sales.csv", raw_bytes=bad_sale, dataset_type="sales"
        )
        val_bad_s = validate_staged_import(
            stage_id=st_bad_s["stage_id"],
            dataset_type="sales",
            sheet_name=None,
            mapping=st_bad_s["suggested_mapping"],
        )
        self.assertEqual(val_bad_s["valid_rows"], 0)
        self.assertEqual(val_bad_s["rejected_rows"], 1)

        # 4. Import Valid Sales & Movements -> verify analytics + exports on imported dataset
        _, _, sales_tpl = generate_template_bytes("sales", fmt="csv")
        st_s = stage_uploaded_file(
            filename="sales.csv", raw_bytes=sales_tpl, dataset_type="sales"
        )
        val_s = validate_staged_import(
            stage_id=st_s["stage_id"],
            dataset_type="sales",
            sheet_name=None,
            mapping=st_s["suggested_mapping"],
        )
        self.assertEqual(val_s["valid_rows"], 2)
        commit_staged_import(stage_id=st_s["stage_id"], validation_id=val_s["validation_id"])

        sup_pay = get_suppliers_payload(dataset_source="imported")
        self.assertEqual(len(sup_pay["suppliers"]), 1)
        self.assertEqual(sup_pay["suppliers"][0]["supplier_code"], "SUP-IMP-1")
        self.assertEqual(sup_pay["suppliers"][0]["performance_tier"], "INSUFFICIENT_HISTORY")

        # Export CSV & Excel strictly from Imported dataset
        csv_name, csv_bytes = build_csv_export(dataset="inventory", dataset_source="imported")
        self.assertIn("imported_inventory", csv_name)
        self.assertIn(b"IMP-SKU-101", csv_bytes)

        xl_name, xl_bytes = build_excel_export_bytes(dataset_source="imported")
        self.assertTrue(xl_name.startswith("imported_"))
        self.assertEqual(xl_bytes[:2], b"PK")

        # Dataset status & history tracking
        status = get_dataset_status()
        self.assertTrue(status["imported"]["available"])
        self.assertEqual(len(status["history"]), 3)

        # Reset returns imported state cleanly to empty
        reset_imported_dataset()
        self.assertFalse(get_dataset_status()["imported"]["available"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
