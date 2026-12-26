@echo off
setlocal DisableDelayedExpansion
set "root=%~dp0..\.."
if "%~1"=="codex" goto invoke
if "%~1"=="antigravity" goto invoke
exit /b 2
:invoke
"%root%\.venv\Scripts\python.exe" -I -S -B "%~dp0guard_hook.py" %1
if not errorlevel 1 exit /b 0
if "%~1"=="antigravity" (
  echo {"decision":"deny","reason":"AgentGate: guard unavailable."}
) else (
  echo {"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"AgentGate: guard unavailable."}}
)
exit /b 0
