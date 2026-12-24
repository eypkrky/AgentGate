@echo off
setlocal
cd /d "%~dp0"
set "AGENTGATE_GGUF="
for /d %%M in ("%USERPROFILE%\.cache\huggingface\hub\models--lmstudio-community--gemma-4-12B-it-QAT-GGUF\snapshots\*") do if exist "%%M\gemma-4-12B-it-QAT-Q4_0.gguf" set "AGENTGATE_GGUF=%%M\gemma-4-12B-it-QAT-Q4_0.gguf"
if not defined AGENTGATE_GGUF (
  echo Gemma QAT dosyasi bulunamadi. AgentGate.bat ile varsayilan modeli kullanin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import socket,sys;sys.exit(1 if socket.socket().connect_ex(('127.0.0.1',8080))==0 else 0)"
if errorlevel 1 (
  echo Model portu dolu. Calisan sunucuyu kontrol edin.
  pause
  exit /b 1
)
set "AGENTGATE_MODEL_URL=http://127.0.0.1:8080/v1"
set "AGENTGATE_MODEL_NAME="
set "AGENTGATE_AUTOSTART_MODEL=1"
call AgentGate.bat
endlocal
