@echo off
chcp 65001 > nul
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo [J.A.R.V.I.S.] Launching Dual-Monitor HUD + Mission Control...
start "J.A.R.V.I.S. Server" /min "%PY%" server.py
timeout /t 2 /nobreak > nul

set "BROWSER="
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" set "BROWSER=C:\Program Files\Google\Chrome\Application\chrome.exe"
if "%BROWSER%"=="" if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" set "BROWSER=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

if not "%BROWSER%"=="" (
  start "" "%BROWSER%" --app=http://127.0.0.1:8765 --window-size=1280,760 --window-position=40,40
  start "" "%BROWSER%" --app=http://127.0.0.1:8765/mission --window-size=1200,760 --window-position=1360,40
) else (
  start "" "http://127.0.0.1:8765"
  start "" "http://127.0.0.1:8765/mission"
)
