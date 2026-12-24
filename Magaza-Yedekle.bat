@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".local\kiyi.db" (
  echo Magaza veritabani bulunamadi.
  pause
  exit /b 1
)
if not exist ".local\backups" mkdir ".local\backups"
".venv\Scripts\python.exe" -m app.product.backup shop
if errorlevel 1 echo Yedekleme tamamlanamadi.
pause
endlocal
