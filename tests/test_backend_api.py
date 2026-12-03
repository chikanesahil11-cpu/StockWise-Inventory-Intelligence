"""Integration & reconciliation tests for StockWise FastAPI backend and built SPA."""

from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import requests

import config.settings as settings
from src.data_generation.synthetic_generator import generate_synthetic_data
from src.database.connection import get_connection
from src.analytics.inventory_overview import get_inventory_overview_summary
from src.analytics.reorder_comparison import compare_reorder_scenarios


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestFastApiBackendAndReconciliation(unittest.TestCase):
    """End-to-end HTTP verification of FastAPI endpoints, filters, exports & parity."""

    tmpdir: tempfile.TemporaryDirectory[str]
    db_path: Path
    proc: subprocess.Popen[str]
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "api_fixture.db"
        generate_synthetic_data(
            db_path=cls.db_path,
            seed=42,
            start_date=date(2025, 11, 1),
            num_days=61,
            overwrite=True,
        )

        port = _free_port()
        cls.base_url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env["STOCKWISE_REQUIRE_LOCAL_DB"] = "1"
        repo_root = Path(__file__).resolve().parent.parent
        # Point uvicorn subprocess directly at the isolated fixture DB & DATA_DIR
        script = (
            "import config.settings as s, uvicorn; "
            f"s.DATA_DIR = __import__('pathlib').Path(r'{cls.tmpdir.name}'); "
            f"s.DATABASE_PATH = __import__('pathlib').Path(r'{cls.db_path}'); "
            "from backend.app import app; "
            f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='warning')"
        )
        cls.log_path = Path(cls.tmpdir.name) / "uvicorn_test.log"
        cls.log_fh = cls.log_path.open("w", encoding="utf-8")
        cls.proc = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=str(repo_root),
            env=env,
            stdout=cls.log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )

        deadline = time.time() + 25.0
        while time.time() < deadline:
            try:
                r = requests.get(f"{cls.base_url}/api/health", timeout=2)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("FastAPI test server failed to become ready in time.")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        cls.log_fh.close()
        cls.tmpdir.cleanup()

    def test_01_health_filters_and_spa_root(self) -> None:
        health = requests.get(f"{self.base_url}/api/health", timeout=10)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")

        flt = requests.get(f"{self.base_url}/api/filters", timeout=10)
        self.assertEqual(flt.status_code, 200)
        meta = flt.json()
        self.assertEqual(len(meta["warehouses"]), 3)
        self.assertEqual(len(meta["categories"]), 5)
        self.assertEqual(len(meta["as_of_dates"]), 61)

        root = requests.get(f"{self.base_url}/", timeout=10)
        self.assertEqual(root.status_code, 200)
        self.assertIn("StockWise", root.text)

    def test_02_executive_overview_reconciles_with_python_analytics_and_filters(self) -> None:
        conn = get_connection(self.db_path)
        try:
            py_ov = get_inventory_overview_summary(conn)
        finally:
            conn.close()

        resp = requests.get(f"{self.base_url}/api/executive-overview", timeout=15)
        self.assertEqual(resp.status_code, 200)
        k = resp.json()["kpis"]
        self.assertEqual(k["inventory_value"], py_ov.total_inventory_value)
        self.assertEqual(k["on_hand_units"], py_ov.total_on_hand_units)
        self.assertEqual(k["available_units"], py_ov.total_available_units)
        self.assertEqual(k["reserved_units"], py_ov.total_reserved_units)
        self.assertEqual(k["open_po_units"], py_ov.total_open_po_units)
        self.assertEqual(k["inventory_position_units"], py_ov.total_inventory_position_units)

        # Scope filter must genuinely narrow totals
        scoped = requests.get(
            f"{self.base_url}/api/executive-overview?warehouses=WH-NORTH&categories=Electronics",
            timeout=15,
        )
        self.assertEqual(scoped.status_code, 200)
        sk = scoped.json()["kpis"]
        self.assertTrue(sk["scoped"])
        self.assertLess(sk["inventory_value"], k["inventory_value"])
        self.assertLess(sk["active_pairs"], k["active_pairs"])

    def test_03_inventory_drilldown_pagination_and_sku_404(self) -> None:
        inv = requests.get(
            f"{self.base_url}/api/inventory-intelligence?page=1&page_size=10&sort_by=inventory_value&sort_dir=desc",
            timeout=15,
        )
        self.assertEqual(inv.status_code, 200)
        body = inv.json()
        self.assertEqual(len(body["sku_table"]["items"]), 10)
        self.assertEqual(body["sku_table"]["total"], 270)
        self.assertTrue(body["fifo_reconciliation"]["reconciliation_passed"])

        sku = requests.get(f"{self.base_url}/api/inventory-intelligence/sku/SKU-001", timeout=10)
        self.assertEqual(sku.status_code, 200)
        self.assertEqual(sku.json()["sku"], "SKU-001")
        self.assertEqual(len(sku.json()["warehouse_positions"]), 3)

        bad_sku = requests.get(f"{self.base_url}/api/inventory-intelligence/sku/NO_SUCH_SKU", timeout=10)
        self.assertEqual(bad_sku.status_code, 404)

    def test_04_replenishment_suppliers_and_rule_insights(self) -> None:
        conn = get_connection(self.db_path)
        try:
            py_reord = compare_reorder_scenarios(conn, lookback_days=90)["summary"]
        finally:
            conn.close()

        rep = requests.get(f"{self.base_url}/api/replenishment?page=1&page_size=10", timeout=15)
        self.assertEqual(rep.status_code, 200)
        rjson = rep.json()
        self.assertEqual(rjson["summary"]["mvp_total_order_units"], py_reord["mvp_total_order_units"])
        self.assertEqual(rjson["summary"]["adv_total_order_units"], py_reord["adv_total_order_units"])
        self.assertTrue(all("reason" in row and row["reason"] for row in rjson["recommendations_table"]["items"]))

        sup = requests.get(f"{self.base_url}/api/suppliers", timeout=15)
        self.assertEqual(sup.status_code, 200)
        sjson = sup.json()
        self.assertEqual(len(sjson["suppliers"]), 10)
        sup010 = next(s for s in sjson["suppliers"] if s["supplier_code"] == "SUP-010")
        self.assertIsNone(sup010["composite_score"])
        self.assertEqual(sup010["performance_tier"], "INSUFFICIENT_HISTORY")

        ins = requests.get(f"{self.base_url}/api/insights", timeout=15)
        self.assertEqual(ins.status_code, 200)
        ijson = ins.json()
        self.assertGreater(len(ijson["insights"]), 0)
        self.assertIn("Rule-Based", ijson["methodology_label"])
        for card in ijson["insights"]:
            self.assertIn("observation", card)
            self.assertIn("evidence", card)
            self.assertIn("business_impact", card)
            self.assertIn("recommended_action", card)

    def test_05_exports_and_invalid_inputs(self) -> None:
        csv_resp = requests.get(f"{self.base_url}/api/exports/csv?dataset=inventory", timeout=15)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("warehouse_code,warehouse_name", csv_resp.text)

        xlsx_resp = requests.get(f"{self.base_url}/api/exports/excel?lookback_days=30", timeout=90)
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertEqual(xlsx_resp.content[:2], b"PK")  # Valid OOXML zip header

        pdf_resp = requests.get(f"{self.base_url}/api/exports/pdf", timeout=15)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertTrue(pdf_resp.content.startswith(b"%PDF"))

        bad_lookback = requests.get(f"{self.base_url}/api/executive-overview?lookback_days=2", timeout=10)
        self.assertEqual(bad_lookback.status_code, 422)

    def test_06_missing_db_returns_503_when_auto_init_disabled(self) -> None:
        from backend.services import ensure_database

        missing = Path(self.tmpdir.name) / "nonexistent.db"
        with (
            patch.object(settings, "DATABASE_PATH", missing),
            patch.dict(os.environ, {"STOCKWISE_REQUIRE_LOCAL_DB": "1"}),
        ):
            with self.assertRaises(FileNotFoundError):
                ensure_database()

    def test_07_http_import_workflow_dataset_switch_and_sku_supplier_filters(self) -> None:
        # 1. Verify global SKU & Supplier filters on demo dataset
        unfiltered = requests.get(
            f"{self.base_url}/api/executive-overview",
            params={"dataset": "demo"},
            timeout=15,
        ).json()
        filtered_sku = requests.get(
            f"{self.base_url}/api/executive-overview",
            params={"dataset": "demo", "skus": "SKU-001,SKU-002"},
            timeout=15,
        )
        self.assertEqual(filtered_sku.status_code, 200)
        fsku = filtered_sku.json()
        self.assertEqual(fsku["dataset_source"], "demo")
        self.assertTrue(fsku["kpis"]["scoped"])
        self.assertLess(fsku["kpis"]["active_pairs"], unfiltered["kpis"]["active_pairs"])

        filtered_sup = requests.get(
            f"{self.base_url}/api/executive-overview",
            params={"dataset": "demo", "suppliers": "SUP-001"},
            timeout=15,
        )
        self.assertEqual(filtered_sup.status_code, 200)
        fsup = filtered_sup.json()
        self.assertTrue(fsup["kpis"]["scoped"])
        self.assertLess(fsup["kpis"]["active_pairs"], unfiltered["kpis"]["active_pairs"])

        # 2. Verify Import schema & CSV template endpoints
        schema_resp = requests.get(f"{self.base_url}/api/import/schema", timeout=10)
        self.assertEqual(schema_resp.status_code, 200)
        sdata = schema_resp.json()
        self.assertIn("inventory", sdata["dataset_types"])
        self.assertIn("stock_movements", sdata["dataset_types"])

        tpl_resp = requests.get(f"{self.base_url}/api/import/template/inventory?fmt=csv", timeout=10)
        self.assertEqual(tpl_resp.status_code, 200)
        self.assertIn("snapshot_date", tpl_resp.text)

        dict_resp = requests.get(f"{self.base_url}/api/import/data-dictionary?fmt=json", timeout=10)
        self.assertEqual(dict_resp.status_code, 200)
        self.assertIn("fields", dict_resp.json())

        # 3. Stage, validate, and commit CSV template via multipart HTTP endpoints
        stage_resp = requests.post(
            f"{self.base_url}/api/import/stage",
            data={"dataset_type": "inventory"},
            files={"file": ("http_inventory.csv", tpl_resp.content, "text/csv")},
            timeout=15,
        )
        self.assertEqual(stage_resp.status_code, 200)
        staged = stage_resp.json()
        self.assertIn("stage_id", staged)
        self.assertIn("suggested_mapping", staged)

        val_resp = requests.post(
            f"{self.base_url}/api/import/validate",
            json={
                "stage_id": staged["stage_id"],
                "dataset_type": "inventory",
                "mapping": staged["suggested_mapping"],
            },
            timeout=15,
        )
        self.assertEqual(val_resp.status_code, 200)
        val_json = val_resp.json()
        self.assertGreater(val_json["valid_rows"], 0)
        self.assertEqual(val_json["rejected_rows"], 0)

        commit_resp = requests.post(
            f"{self.base_url}/api/import/commit",
            json={"stage_id": staged["stage_id"], "validation_id": val_json["validation_id"]},
            timeout=15,
        )
        self.assertEqual(commit_resp.status_code, 200)
        self.assertGreater(commit_resp.json()["imported_rows"], 0)

        # 4. Query imported dataset + verify completeness & reset back to demo-only
        ds_resp = requests.get(f"{self.base_url}/api/datasets", timeout=10)
        self.assertEqual(ds_resp.status_code, 200)
        self.assertTrue(ds_resp.json()["imported"]["available"])

        imp_ov = requests.get(f"{self.base_url}/api/executive-overview?dataset=imported", timeout=15)
        self.assertEqual(imp_ov.status_code, 200)
        self.assertEqual(imp_ov.json()["dataset_source"], "imported")
        self.assertFalse(imp_ov.json()["availability"]["stock_movements"])

        reset_resp = requests.post(f"{self.base_url}/api/datasets/reset", timeout=10)
        self.assertEqual(reset_resp.status_code, 200)
        self.assertFalse(reset_resp.json()["status"]["imported"]["available"])

    def test_08_auth_login_success_and_invalid_credentials(self) -> None:
        ok = requests.post(
            f"{self.base_url}/api/auth/login",
            json={"email": "analyst@stockwise.demo", "password": "StockWise2025!"},
            timeout=10,
        )
        self.assertEqual(ok.status_code, 200)
        body = ok.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["user"]["initials"], "DA")

        bad = requests.post(
            f"{self.base_url}/api/auth/login",
            json={"email": "analyst@stockwise.demo", "password": "wrong-password"},
            timeout=10,
        )
        self.assertEqual(bad.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
