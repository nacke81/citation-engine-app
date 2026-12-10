@echo off
rem Verify Now bridge pass (Task Scheduler, EVERY 60 s, task CitationEngineVerifyBridge). Each tick runs passes every 15 s for 50 s (t_4ee21e60), so a click waits <= 15 s, not <= 60 s. One pass = sweep, first-use cards, claim, start the send run.
rem Runs from the runtime clone only. No overlap: the task is registered with MultipleInstancesPolicy IgnoreNew, so a tick that lands while a pass runs is dropped.
rem Runs under the citation-submitter env: HERMES_HOME points at that profile and BW_ENV_FILE stays unset, so the vault helpers read the seat login from HERMES_HOME\bw-seat.env themselves (.env only as their legacy fallback).
rem No credential is copied, parsed or echoed here. The log holds request ids and outcomes only (job\verify_bridge.py never prints a code).
setlocal enabledelayedexpansion
(
set "PY=%LOCALAPPDATA%\hermes\hermes-agent\venv\Scripts\python.exe"
set "APP=%LOCALAPPDATA%\citation-engine\app"
set "HERMES_HOME=%LOCALAPPDATA%\hermes\profiles\citation-submitter"
set "PYTHONIOENCODING=utf-8"
if not exist "%LOCALAPPDATA%\citation-engine\logs" mkdir "%LOCALAPPDATA%\citation-engine\logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "LOG=%LOCALAPPDATA%\citation-engine\logs\verify-bridge-!TS:~0,8!.log"
echo !TS! pass start >> "!LOG!"
"!PY!" "!APP!\job\verify_bridge.py" --loop-s 50 --every-s 15 >> "!LOG!" 2>&1
set "RC=!ERRORLEVEL!"
echo !TS! pass end rc=!RC! >> "!LOG!"
exit /b !RC!
)
