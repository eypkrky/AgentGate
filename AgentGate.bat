@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not defined AGENTGATE_DESKTOP set "AGENTGATE_DESKTOP=1"
if not exist ".venv\Scripts\python.exe" (
  echo Python 3.11 ortam bulunamadi. README.md kurulum adimlarini izleyin.
  pause
  exit /b 1
)
if not defined AGENTGATE_STORE if not defined AGENTGATE_WOO_URL if not defined AGENTGATE_ORDERS_FILE if exist ".local\orders.csv" set "AGENTGATE_ORDERS_FILE=%CD%\.local\orders.csv"
".venv\Scripts\python.exe" -m app.product.manage local
if errorlevel 1 pause
endlocal
