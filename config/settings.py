"""Central configuration settings for StockWise."""

from pathlib import Path

# Project root directory
BASE_DIR: Path = Path(__file__).resolve().parent.parent

# Core directories
DATA_DIR: Path = BASE_DIR / "data"
SQL_DIR: Path = BASE_DIR / "sql"
DOCS_DIR: Path = BASE_DIR / "docs"
OUTPUTS_DIR: Path = BASE_DIR / "outputs"
MIS_REPORTS_DIR: Path = OUTPUTS_DIR / "mis_reports"
POWERBI_DATA_DIR: Path = OUTPUTS_DIR / "powerbi_data"
LOG_DIR: Path = OUTPUTS_DIR / "logs"

# SQLite database configuration (initial implementation target)
DATABASE_PATH: Path = DATA_DIR / "stockwise.db"
SCHEMA_PATH: Path = SQL_DIR / "schema.sql"

# Synthetic data configuration
SYNTHETIC_RANDOM_SEED: int = 42
SIMULATION_DAYS: int = 365

# Reorder engine defaults
DEFAULT_DEMAND_LOOKBACK_DAYS: int = 90
DEFAULT_TARGET_COVER_DAYS: int = 30
DEFAULT_MVP_SAFETY_STOCK_DAYS: int = 7
DEFAULT_SERVICE_LEVEL_Z: float = 1.65  # ~95% cycle service level (Advanced)
MIN_PO_HISTORY_FOR_ACTUAL_LEAD_TIME: int = 3

# Composite supplier scorecard weights (Advanced; must sum to 1.0)
SUPPLIER_SCORE_WEIGHTS: dict[str, float] = {
    "otd": 0.50,
    "fill_rate": 0.35,
    "delay_penalty": 0.15,
}

# Approximate stock ageing buckets (days since last receipt)
AGEING_BUCKETS: list[tuple[int, int | None, str]] = [
    (0, 30, "0-30 Days (Fresh)"),
    (31, 60, "31-60 Days (Moderate)"),
    (61, 90, "61-90 Days (Ageing)"),
    (91, 180, "91-180 Days (High Risk)"),
    (181, None, "180+ Days (Critical)"),
]

# Phase 5 Advanced Analytics Defaults
DEFAULT_ABC_LOOKBACK_DAYS: int = 365
DEFAULT_ABC_A_THRESHOLD_PCT: float = 80.0
DEFAULT_ABC_B_THRESHOLD_PCT: float = 95.0
DEFAULT_TREND_WINDOW_DAYS: int = 90
DEFAULT_SLOW_MOVING_DAILY_THRESHOLD: float = 0.35
DEFAULT_DECLINE_THRESHOLD_PCT: float = -20.0
DEFAULT_MIN_TREND_BASELINE_UNITS: int = 10
DEFAULT_STOCKOUT_CONSTRAINT_SHARE: float = 0.10

# Logging
LOG_FILE: Path = LOG_DIR / "stockwise.log"
LOG_LEVEL: str = "INFO"
