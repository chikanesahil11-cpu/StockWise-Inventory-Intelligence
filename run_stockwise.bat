@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"
echo ============================================================================
echo   StockWise - Inventory Intelligence ^& Replenishment
echo ============================================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not available on PATH.
    echo         Install Python 3.10+ and re-run this script.
    pause
    exit /b 1
)

python -c "import pandas, numpy, openpyxl, streamlit, plotly" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Required Python packages are missing.
    echo         Run: pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "data\stockwise.db" (
    echo [ERROR] SQLite database not found at data\stockwise.db.
    echo         StockWise will NOT silently overwrite or regenerate production data.
    echo         Initialize the synthetic database and exports first by running:
    echo             python main.py
    echo.
    pause
    exit /b 1
)

echo [OK] Environment verified. Launching StockWise Executive Web App...
python -m streamlit run dashboard/app.py
endlocal
