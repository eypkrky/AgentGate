@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Once Kurulum.bat ile yerel ortami kurun.
  if "%~1"=="" pause
  exit /b 1
)
if not "%~2"=="" goto usage
if /i "%~1"=="--check" goto check
if /i "%~1"=="--check-exe" goto checkexe
if /i "%~1"=="--codex" goto codex
if /i "%~1"=="--claude" goto claude
if not "%~1"=="" goto usage
".venv\Scripts\python.exe" -B -m examples.external_agent
set "result=%errorlevel%"
pause
exit /b %result%
:check
".venv\Scripts\python.exe" -B -m examples.external_agent --check
exit /b %errorlevel%
:checkexe
".venv\Scripts\python.exe" -B -m examples.external_agent --check --agent ".local\external\FileAgent.exe"
exit /b %errorlevel%
:codex
".venv\Scripts\python.exe" -B -m examples.external_agent --probe codex
exit /b %errorlevel%
:claude
".venv\Scripts\python.exe" -B -m examples.external_agent --probe claude
exit /b %errorlevel%
:usage
echo Harici-Ajan.bat [--check ^| --check-exe ^| --codex ^| --claude]
exit /b 2
