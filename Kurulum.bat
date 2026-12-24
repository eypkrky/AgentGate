@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt -r requirements-mcp.txt -r requirements-ml.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failed
echo Kurulum tamamlandi. AgentGate.bat ile baslatin. Ornek magaza icin Magaza.bat kullanin.
pause
exit /b 0
:failed
echo Kurulum tamamlanamadi. Python 3.11 ve internet baglantisini kontrol edin.
pause
exit /b 1
