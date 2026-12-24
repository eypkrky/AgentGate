@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set AGENTGATE_TEST_POSTGRES=
set AGENTGATE_RISK_MODULE=
set AGENTGATE_MODELS=
set AGENTGATE_DB=
set AGENTGATE_STORE=
set AGENTGATE_ISSUER=
set AGENTGATE_WOO_URL=
set AGENTGATE_ORDERS_FILE=
set DATABASE_URL=sqlite://
echo AgentGate - yerel testler. Kullanici verileri degistirilmez.
".venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider --tb=short
if errorlevel 1 (
  echo Testlerde hata var.
  pause
  exit /b 1
)
echo Testler basarili.
pause
endlocal
