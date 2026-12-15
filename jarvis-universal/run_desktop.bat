@echo off
rem Starts the JARVIS desktop agent (local brain, voice, automation) and the desktop app.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
if not exist desktop_agent\python_agent\.venv\Scripts\python.exe (
  echo Run setup_windows.bat first.
  exit /b 1
)
rem The agent listens on 127.0.0.1 only and writes a private access token to %%APPDATA%%\JARVIS\agent.json
start "JARVIS agent" /MIN cmd /c "cd /d desktop_agent\python_agent && .venv\Scripts\python run_agent.py"

set "EXE=desktop\flutter_app\build\windows\x64\runner\Release\jarvis_desktop.exe"
if not exist "%EXE%" (
  where flutter >nul 2>&1
  if errorlevel 1 (
    echo The desktop app is not built yet and Flutter is not installed.
    echo Install Flutter ^(docs\INSTALL.md^), then run this again. The agent is already running.
    exit /b 1
  )
  echo Building the desktop app once ^(a few minutes^)...
  pushd desktop\flutter_app
  set "DEF="
  if defined JARVIS_SERVER set "DEF=--dart-define=JARVIS_SERVER=%JARVIS_SERVER%"
  call flutter build windows --release !DEF!
  popd
)
start "" "%EXE%"
