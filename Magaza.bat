@echo off
setlocal
cd /d "%~dp0"
set "AGENTGATE_STORE=kiyi"
set "AGENTGATE_SHOP_START=1"
set "AGENTGATE_ORDERS_FILE="
set "AGENTGATE_WOO_URL="
set "AGENTGATE_DB="
call AgentGate.bat
endlocal
