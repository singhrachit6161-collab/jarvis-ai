@echo off
rem Starts the JARVIS server (FastAPI).
rem   run_backend.bat         - this PC only (http://127.0.0.1:8000)
rem   run_backend.bat lan     - reachable from phones on your Wi-Fi (http://<this-PC-IP>:8000)
rem For use outside your home network, deploy behind HTTPS (see docs\INSTALL.md); never expose plain HTTP.
setlocal
cd /d "%~dp0backend\fastapi"
if not exist .venv\Scripts\python.exe (
  echo Run setup_windows.bat first.
  exit /b 1
)
if not exist .env (
  echo backend\fastapi\.env is missing. Run setup_windows.bat first.
  exit /b 1
)
set "HOST=127.0.0.1"
if /I "%~1"=="lan" (
  set "HOST=0.0.0.0"
  echo WARNING: plain HTTP on your local network. Use this only on a trusted home Wi-Fi.
  echo Windows Firewall will ask to allow Python: allow "Private networks" only.
)
echo JARVIS server on http://%HOST%:8000   (Ctrl+C to stop)
.venv\Scripts\python -m uvicorn app.main:app --host %HOST% --port 8000 --proxy-headers
