"""Tests for Phase 6 Power BI Star-Schema export, Excel/CSV MIS export, and main pipeline."""

from __future__ import annotations

import csv
from datetime import date
import hashlib
import inspect
import os
from pathlib import Path
import py_compile
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from config.settings import DATABASE_PATH, MIS_REPORTS_DIR, POWERBI_DATA_DIR
from main import run_pipeline
from src.data_generation.synthetic_generator import generate_synthetic_data
from src.reporting.mis_exporter import export_mis_reports
from src.reporting.powerbi_exporter import export_powerbi_star_schema


class TestPhase6ReportingAndStarSchema(unittest.TestCase):
    """Verifies Star-Schema CSV integrity, Excel/CSV MIS exports, and pipeline execution."""

    tmpdir: tempfile.TemporaryDirectory[str]
    db_path: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmpdir.name)
        cls.db_path = cls.base / "phase6_fixture.db"
        generate_synthetic_data(
            db_path=cls.db_path,
            seed=42,
            start_date=date(2025, 11, 1),
            num_days=61,  # through 2025-12-31
            overwrite=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    @staticmethod
    def _read_csv(path: Path) -> list[dict[str, str]]:
        with path.open("r", encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_powerbi_star_schema_export_and_referential_integrity(self) -> None:
        pbi_dir = self.base / "powerbi_out"
        counts = export_powerbi_star_schema(db_path=self.db_path, output_dir=pbi_dir)

        expected_files = {
            "dim_date.csv",
            "dim_warehouse.csv",
            "dim_product.csv",
            "dim_supplier.csv",
            "fact_inventory_snapshots.csv",
            "fact_sales.csv",
            "fact_purchase_orders.csv",
            "fact_reorder_recommendations.csv",
        }
        self.assertEqual(set(counts.keys()), expected_files)
        for fname in expected_files:
            self.assertTrue((pbi_dir / fname).exists(), f"Missing {fname}")
            self.assertGreater(counts[fname], 0, f"Empty {fname}")

        dim_dates = {r["date_key"] for r in self._read_csv(pbi_dir / "dim_date.csv")}
        dim_whs = {r["warehouse_id"] for r in self._read_csv(pbi_dir / "dim_warehouse.csv")}
        dim_prods = {r["product_id"] for r in self._read_csv(pbi_dir / "dim_product.csv")}
        dim_sups = {r["supplier_id"] for r in self._read_csv(pbi_dir / "dim_supplier.csv")}

        # Unique primary keys in dimensions
        self.assertEqual(len(dim_whs), 3)
        self.assertEqual(len(dim_prods), 90)
        self.assertEqual(len(dim_sups), 10)

        # Verify 1-to-Many foreign keys in fact_sales and shipped_qty accounting
        for row in self._read_csv(pbi_dir / "fact_sales.csv"):
            self.assertIn(row["date_key"], dim_dates)
            self.assertIn(row["warehouse_id"], dim_whs)
            self.assertIn(row["product_id"], dim_prods)
            shipped = int(row["shipped_qty"])
            price = float(row["unit_price"])
            cost = float(row["unit_cost"])
            self.assertAlmostEqual(float(row["shipped_revenue"]), round(shipped * price, 2), places=2)
            self.assertAlmostEqual(float(row["shipped_cogs"]), round(shipped * cost, 2), places=2)

        # Verify 1-to-Many foreign keys in fact_purchase_orders & fact_reorder_recommendations
        po_rows = self._read_csv(pbi_dir / "fact_purchase_orders.csv")
        self.assertGreater(len(po_rows), 0)
        for row in po_rows:
            self.assertIn(row["order_date_key"], dim_dates)
            self.assertIn(row["supplier_id"], dim_sups)
            self.assertIn(row["warehouse_id"], dim_whs)
            self.assertIn(row["product_id"], dim_prods)
            self.assertIn("is_overdue_open", row)
            self.assertIn("is_fill_evaluated", row)
            self.assertIn(row["is_overdue_open"], {"0", "1"})
            self.assertIn(row["is_fill_evaluated"], {"0", "1"})
            expected_fill_eval = (
                "1"
                if (
                    row["status"] in {"RECEIVED", "SHORT_CLOSED"}
                    or (row["status"] == "PARTIAL" and row["is_overdue_open"] == "1")
                )
                else "0"
            )
            self.assertEqual(row["is_fill_evaluated"], expected_fill_eval)

        for row in self._read_csv(pbi_dir / "fact_reorder_recommendations.csv"):
            self.assertIn(row["date_key"], dim_dates)
            self.assertIn(row["warehouse_id"], dim_whs)
            self.assertIn(row["product_id"], dim_prods)
            self.assertIn(row["primary_supplier_id"], dim_sups)

    def test_mis_excel_and_csv_export(self) -> None:
        mis_dir = self.base / "mis_out"
        res = export_mis_reports(db_path=self.db_path, output_dir=mis_dir, lookback_days=30)

        xlsx_path = res["excel_path"]
        self.assertTrue(xlsx_path.exists())
        wb = load_workbook(xlsx_path, data_only=False)
        self.assertEqual(
            wb.sheetnames,
            [
                "Executive Summary",
                "Reorder Action Plan",
                "Stock Ageing",
                "ABC & Demand Trends",
                "Supplier Scorecard",
                "Warehouse & Turnover",
            ],
        )

        # Verify freeze panes, auto_filters, formulas, conditional formatting, charts & disclaimer
        expected_freeze = {
            "Executive Summary": "A4",
            "Reorder Action Plan": "A4",
            "Stock Ageing": "A4",
            "ABC & Demand Trends": "A3",
            "Supplier Scorecard": "A4",
            "Warehouse & Turnover": "A3",
        }
        for sheet_name, freeze_cell in expected_freeze.items():
            ws = wb[sheet_name]
            self.assertEqual(ws.freeze_panes, freeze_cell, f"Unexpected freeze_panes on {sheet_name}")
            self.assertIsNotNone(ws.auto_filter.ref, f"Missing AutoFilter on {sheet_name}")
            formulas = sum(
                1 for row in ws.iter_rows() for cell in row
                if isinstance(cell.value, str) and cell.value.startswith("=")
            )
            self.assertGreater(formulas, 0, f"Expected Excel formulas on {sheet_name}")

        self.assertIn("SYNTHETIC DATA NOTICE", str(wb["Executive Summary"]["A2"].value))
        self.assertEqual(wb["Executive Summary"]["B14"].number_format, "0.00%")
        self.assertEqual(wb["Executive Summary"]["B4"].number_format, "yyyy-mm-dd")

        # Conditional formatting & charts checks
        self.assertGreater(len(wb["Reorder Action Plan"].conditional_formatting), 0)
        self.assertGreater(len(wb["Stock Ageing"].conditional_formatting), 0)
        self.assertGreater(len(wb["ABC & Demand Trends"].conditional_formatting), 0)
        self.assertGreater(len(wb["Supplier Scorecard"].conditional_formatting), 0)

        self.assertEqual(len(wb["Executive Summary"]._charts), 1)
        self.assertEqual(len(wb["Stock Ageing"]._charts), 1)
        self.assertEqual(len(wb["ABC & Demand Trends"]._charts), 1)
        self.assertEqual(len(wb["Supplier Scorecard"]._charts), 1)
        self.assertEqual(len(wb["Warehouse & Turnover"]._charts), 1)

        # Verify Demand Trends summary & detail tables are present on ABC & Demand Trends
        abc_text = [
            str(wb["ABC & Demand Trends"].cell(r, 1).value)
            for r in range(1, wb["ABC & Demand Trends"].max_row + 1)
            if wb["ABC & Demand Trends"].cell(r, 1).value is not None
        ]
        self.assertTrue(any("Demand Trends & Slow-Moving Summary" in t for t in abc_text))
        self.assertTrue(any("Demand Trends & Slow-Moving Detail" in t for t in abc_text))
        wb.close()

        self.assertEqual(len(res["csv_counts"]), 11)
        for fname in res["csv_counts"]:
            self.assertTrue((res["csv_dir"] / fname).exists(), f"Missing MIS CSV {fname}")

    @staticmethod
    def _snapshot_dir_state(directory: Path) -> dict[str, tuple[int, int, str]]:
        """Capture relative path -> (size, mtime_ns, sha256) for all files in a directory."""
        if not directory.exists():
            return {}
        state: dict[str, tuple[int, int, str]] = {}
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                stat = path.stat()
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                state[str(path.relative_to(directory))] = (stat.st_size, stat.st_mtime_ns, digest)
        return state

    def test_end_to_end_pipeline_and_dashboard_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_out:
            out_root = Path(tmp_out)
            pbi_dir = out_root / "powerbi"
            mis_dir = out_root / "mis"
            res = run_pipeline(
                db_path=self.db_path,
                regenerate=False,
                lookback_days=30,
                powerbi_output_dir=pbi_dir,
                mis_output_dir=mis_dir,
            )
            self.assertTrue(res["validation_passed"])
            self.assertEqual(res["powerbi_output_dir"], pbi_dir)
            self.assertEqual(res["mis_output_dir"], mis_dir)
            self.assertTrue((pbi_dir / "dim_date.csv").exists())
            self.assertTrue(res["mis_result"]["excel_path"].exists())
            self.assertEqual(res["mis_result"]["excel_path"].parent, mis_dir)

        # Verify optional Streamlit dashboard compiles and renders cleanly via AppTest on fixture DB
        app_path = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"
        py_compile.compile(str(app_path), doraise=True)
        from streamlit.testing.v1 import AppTest

        with patch("config.settings.DATABASE_PATH", self.db_path):
            at = AppTest.from_file(app_path, default_timeout=60).run()
            self.assertEqual(len(at.exception), 0, f"Streamlit exceptions: {at.exception}")
            self.assertEqual(len(at.error), 0, f"Streamlit errors: {at.error}")
            self.assertEqual(len(at.tabs), 6)
            self.assertEqual(len(at.dataframe), 10)
            self.assertTrue(any("SYNTHETIC DATA NOTICE" in i.value for i in at.info))
            initial_inv_val = at.metric[0].value

            # Test Date filter interaction
            at.sidebar.selectbox[0].select("2025-11-15").run()
            self.assertEqual(len(at.exception), 0)
            self.assertTrue(any("2025-11-15" in sh.value for sh in at.subheader))
            date_filtered_val = at.metric[0].value
            self.assertNotEqual(date_filtered_val, initial_inv_val)

            # Test Warehouse & Category scope filters
            at.sidebar.multiselect[0].set_value(["WH-NORTH"]).run()
            self.assertEqual(len(at.exception), 0)
            wh_filtered_val = at.metric[0].value
            self.assertNotEqual(wh_filtered_val, date_filtered_val)

            at.sidebar.multiselect[1].set_value(["Electronics"]).run()
            self.assertEqual(len(at.exception), 0)
            cat_filtered_val = at.metric[0].value
            self.assertNotEqual(cat_filtered_val, wh_filtered_val)

            # Test Export action in isolated temp dirs (never touching production outputs/)
            with tempfile.TemporaryDirectory() as isolated_export:
                exp_root = Path(isolated_export)
                exp_pbi = exp_root / "pbi"
                exp_mis = exp_root / "mis"
                with (
                    patch(
                        "src.reporting.powerbi_exporter.export_powerbi_star_schema",
                        side_effect=lambda **kw: export_powerbi_star_schema(
                            db_path=kw.get("db_path", self.db_path),
                            output_dir=exp_pbi,
                            as_of_date=kw.get("as_of_date"),
                        ),
                    ),
                    patch(
                        "src.reporting.mis_exporter.export_mis_reports",
                        side_effect=lambda **kw: export_mis_reports(
                            db_path=kw.get("db_path", self.db_path),
                            output_dir=exp_mis,
                            as_of_date=kw.get("as_of_date"),
                            lookback_days=kw.get("lookback_days", 90),
                        ),
                    ),
                ):
                    at.button[0].click().run()
                    self.assertEqual(len(at.exception), 0)
                    self.assertTrue(any("Exported MIS" in s.value for s in at.success))
                    self.assertTrue((exp_pbi / "dim_date.csv").exists())
                    self.assertTrue(any(exp_mis.glob("*.xlsx")))

        # Test Missing Database handling when local DB requirement flag is active
        missing_db = self.base / "does_not_exist.db"
        with (
            patch("config.settings.DATABASE_PATH", missing_db),
            patch.dict(os.environ, {"STOCKWISE_REQUIRE_LOCAL_DB": "1"}),
        ):
            at_missing = AppTest.from_file(app_path, default_timeout=30).run()
            self.assertEqual(len(at_missing.exception), 0)
            self.assertGreater(len(at_missing.error), 0)
            self.assertTrue(any("SQLite database not found" in e.value for e in at_missing.error))

    def test_pipeline_isolation_preserves_production_outputs_and_defaults(self) -> None:
        # Backward-compatibility check on run_pipeline defaults
        sig = inspect.signature(run_pipeline)
        self.assertEqual(sig.parameters["db_path"].default, DATABASE_PATH)
        self.assertEqual(sig.parameters["powerbi_output_dir"].default, POWERBI_DATA_DIR)
        self.assertEqual(sig.parameters["mis_output_dir"].default, MIS_REPORTS_DIR)

        before_pbi = self._snapshot_dir_state(POWERBI_DATA_DIR)
        before_mis = self._snapshot_dir_state(MIS_REPORTS_DIR)

        with tempfile.TemporaryDirectory() as tmp_out:
            out_root = Path(tmp_out)
            run_pipeline(
                db_path=self.db_path,
                regenerate=False,
                lookback_days=30,
                powerbi_output_dir=out_root / "isolated_pbi",
                mis_output_dir=out_root / "isolated_mis",
            )

        after_pbi = self._snapshot_dir_state(POWERBI_DATA_DIR)
        after_mis = self._snapshot_dir_state(MIS_REPORTS_DIR)

        self.assertEqual(before_pbi, after_pbi, "Test run modified production outputs/powerbi_data/ files!")
        self.assertEqual(before_mis, after_mis, "Test run modified production outputs/mis_reports/ files!")


if __name__ == "__main__":
    unittest.main(verbosity=2)
