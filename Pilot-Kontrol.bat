@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set AGENTGATE_ORIGIN=
set AGENTGATE_RISK_MODULE=
set AGENTGATE_ISSUER=
set AGENTGATE_MODELS=
set AGENTGATE_STORE=
set AGENTGATE_DB=
set DATABASE_URL=sqlite://
echo Kiyi Kahve - 120 istek ve yedek kontrolu. Yalnizca gecici veriler kullanilir.
".venv\Scripts\python.exe" -B -m checks.pilot
if errorlevel 1 (
  echo Kontrol tamamlanamadi.
  pause
  exit /b 1
)
echo Kontrol basarili.
pause
endlocal
