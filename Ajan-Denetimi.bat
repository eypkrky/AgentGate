@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Once AgentGate kurulumunu tamamlayin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -B -m app.product.guard_setup
if errorlevel 1 (
  pause
  exit /b 1
)
pause
