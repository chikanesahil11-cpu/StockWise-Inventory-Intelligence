"""StockWise end-to-end CLI pipeline.

Runs data validation, executes core & advanced analytics, exports Power BI
Star-Schema datasets + SQLite views, and generates Excel/CSV MIS reports.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import DATABASE_PATH, DEFAULT_DEMAND_LOOKBACK_DAYS, MIS_REPORTS_DIR, POWERBI_DATA_DIR
from src.data_generation.synthetic_generator import generate_synthetic_data
from src.reporting.mis_exporter import export_mis_reports
from src.reporting.powerbi_exporter import export_powerbi_star_schema
from src.utils.logger import get_logger
from src.validation.data_validator import validate_database

logger = get_logger(__name__)


def run_pipeline(
    db_path: Path | str = DATABASE_PATH,
    regenerate: bool = False,
    as_of_date: str | None = None,
    lookback_days: int = DEFAULT_DEMAND_LOOKBACK_DAYS,
    powerbi_output_dir: Path | str | None = POWERBI_DATA_DIR,
    mis_output_dir: Path | str | None = MIS_REPORTS_DIR,
) -> dict:
    """Execute validation gate, Power BI star-schema export, and MIS reporting."""
    resolved_db = Path(db_path)
    resolved_pbi_dir = Path(powerbi_output_dir) if powerbi_output_dir is not None else POWERBI_DATA_DIR
    resolved_mis_dir = Path(mis_output_dir) if mis_output_dir is not None else MIS_REPORTS_DIR

    if regenerate or not resolved_db.exists():
        logger.info("Generating synthetic dataset at %s (overwrite=%s)", resolved_db, regenerate)
        generate_synthetic_data(db_path=resolved_db, overwrite=regenerate)

    report = validate_database(resolved_db)
    print(report.format_report())
    if not report.passed:
        raise RuntimeError("Data validation gate failed; aborting MIS & Power BI export.")

    pbi_counts = export_powerbi_star_schema(
        db_path=resolved_db,
        output_dir=resolved_pbi_dir,
        as_of_date=as_of_date,
    )
    mis_result = export_mis_reports(
        db_path=resolved_db,
        output_dir=resolved_mis_dir,
        as_of_date=as_of_date,
        lookback_days=lookback_days,
    )

    return {
        "validation_passed": report.passed,
        "powerbi_output_dir": resolved_pbi_dir,
        "mis_output_dir": resolved_mis_dir,
        "powerbi_counts": pbi_counts,
        "mis_result": mis_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="StockWise End-to-End MIS & BI Pipeline")
    parser.add_argument("--db", type=str, default=str(DATABASE_PATH), help="Path to SQLite database")
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="Reset and regenerate the synthetic database before exporting",
    )
    parser.add_argument("--as-of", type=str, default=None, help="As-of date (YYYY-MM-DD)")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=DEFAULT_DEMAND_LOOKBACK_DAYS,
        help="Rolling lookback window in days",
    )
    parser.add_argument(
        "--powerbi-dir",
        type=str,
        default=str(POWERBI_DATA_DIR),
        help="Target directory for Power BI Star-Schema CSV exports",
    )
    parser.add_argument(
        "--mis-dir",
        type=str,
        default=str(MIS_REPORTS_DIR),
        help="Target directory for Excel/CSV MIS exports",
    )
    args = parser.parse_args()

    res = run_pipeline(
        db_path=args.db,
        regenerate=args.regenerate,
        as_of_date=args.as_of,
        lookback_days=args.lookback_days,
        powerbi_output_dir=args.powerbi_dir,
        mis_output_dir=args.mis_dir,
    )
    print("\nPower BI Star-Schema CSVs exported:", res["powerbi_counts"])
    print("Excel MIS Report:", res["mis_result"]["excel_path"])
    print("CSV MIS Directory:", res["mis_result"]["csv_dir"])


if __name__ == "__main__":
    main()
