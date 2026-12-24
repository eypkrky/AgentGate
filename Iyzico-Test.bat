@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Once Kurulum.bat dosyasini calistirin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m app.product.sandbox local
if errorlevel 1 pause
endlocal
