@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"
echo ============================================================================
echo   StockWise - Inventory ^& Supply Chain Intelligence
echo ============================================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python is not installed or not available on PATH.
    pause
    exit /b 1
)

python -c "import pandas, numpy, openpyxl, fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Required Python packages are missing.
    echo         Run: pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist "data\stockwise.db" (
    echo [ERROR] SQLite database not found at data\stockwise.db.
    echo         StockWise will NOT silently overwrite or regenerate production data.
    echo         Initialize the synthetic database first by running:
    echo             python main.py
    echo.
    pause
    exit /b 1
)

echo [OK] Launching StockWise BI Platform at http://127.0.0.1:8000/ ...
start "" "http://127.0.0.1:8000/"
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
endlocal
