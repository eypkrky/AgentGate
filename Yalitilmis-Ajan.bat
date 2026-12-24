@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Once Kurulum.bat ile yerel ortami kurun.
  pause
  exit /b 1
)
where node.exe >nul 2>&1
if errorlevel 1 (
  echo Yalitilmis ajan icin Node.js ve npm gerekli.
  pause
  exit /b 1
)
if not exist "isolated\node_modules\quickjs-emscripten\package.json" (
  echo Yalitilmis calistirici icin kilitli npm paketleri kuruluyor.
  call npm.cmd ci --prefix isolated --ignore-scripts --no-audit --no-fund
  if errorlevel 1 (
    echo Bagimliliklar kurulamadi.
    pause
    exit /b 1
  )
)
if /i "%~1"=="--check" (
  ".venv\Scripts\python.exe" -B -m examples.isolated_agent --check
) else (
  echo Windows AppContainer zorunlu. AgentGate.bat ve yerel model acik olmali.
  ".venv\Scripts\python.exe" -B -m examples.isolated_agent
)
set "result=%errorlevel%"
if /i not "%~1"=="--check" pause
exit /b %result%
