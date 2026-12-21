@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title AgentGate - Final
set "PYTHONUTF8=1"
set "DEMO_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%DEMO_PYTHON%" set "DEMO_PYTHON=%USERPROFILE%\AgentGate\.venv\Scripts\python.exe"
if not exist "%DEMO_PYTHON%" (
    echo AgentGate Python ortami bulunamadi.
    echo Bu bilgisayarda kurulum icin README.md dosyasindaki adimlari izleyin.
    pause
    exit /b 1
)
"%DEMO_PYTHON%" "%~dp0demo.py"
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0
