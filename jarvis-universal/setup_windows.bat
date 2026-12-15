@echo off
setlocal EnableExtensions
title JARVIS setup
cd /d "%~dp0"
echo ============================================================
echo  JARVIS - Windows setup
echo  Installs Python packages for the backend and the desktop agent,
echo  creates the backend configuration and the database tables (PostgreSQL on this PC).
echo  Nothing large is downloaded without asking you first.
echo ============================================================
echo.

rem ---- Python 3.11 / 3.12 ----
set "PY="
py -3.12 --version >nul 2>&1 && set "PY=py -3.12"
if not defined PY py -3.11 --version >nul 2>&1 && set "PY=py -3.11"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.12 was not found. Install it from https://www.python.org/downloads/ ^(tick "Add to PATH"^), then run this again.
  exit /b 1
)
echo Using %PY%

rem ---- backend ----
echo.
echo [1/5] Backend packages (about 80 MB)...
if not exist backend\fastapi\.venv %PY% -m venv backend\fastapi\.venv || goto :fail
call backend\fastapi\.venv\Scripts\python -m pip install --upgrade pip -q
call backend\fastapi\.venv\Scripts\python -m pip install -q -r backend\fastapi\requirements.txt || goto :fail

rem ---- desktop agent ----
echo.
echo [2/5] Desktop agent packages (about 400 MB: speech, automation)...
if not exist desktop_agent\python_agent\.venv %PY% -m venv desktop_agent\python_agent\.venv || goto :fail
call desktop_agent\python_agent\.venv\Scripts\python -m pip install --upgrade pip -q
call desktop_agent\python_agent\.venv\Scripts\python -m pip install -q -r desktop_agent\python_agent\requirements.txt || goto :fail

rem ---- PostgreSQL (the database runs on this PC) ----
echo.
echo Checking for PostgreSQL...
set "PGOK="
sc query state= all | findstr /I /C:"SERVICE_NAME: postgresql" >nul 2>&1 && set "PGOK=1"
if not defined PGOK where psql >nul 2>&1 && set "PGOK=1"
if not defined PGOK (
  echo PostgreSQL was not found on this PC. JARVIS keeps your account, chats and memories in it.
  echo   1. Download PostgreSQL 16 or 17 for Windows: https://www.postgresql.org/download/windows/
  echo   2. Run the installer, keep port 5432, and choose a password for the user "postgres". Remember it.
  echo      Stack Builder at the end is not needed.
  echo   3. Come back here.
  choice /C YN /M "Is PostgreSQL installed now"
  if errorlevel 2 (
    echo Run setup_windows.bat again after installing PostgreSQL.
    exit /b 1
  )
) else (
  echo PostgreSQL found.
)

rem ---- configuration + database ----
echo.
echo [3/5] Backend configuration
call backend\fastapi\.venv\Scripts\python scripts\setup_env.py || goto :fail
echo.
echo [4/5] Database tables
call backend\fastapi\.venv\Scripts\python scripts\apply_migrations.py
if errorlevel 1 (
  echo Could not reach the database. Check DATABASE_URL in backend\fastapi\.env, then run:
  echo    backend\fastapi\.venv\Scripts\python scripts\apply_migrations.py
)

rem ---- optional downloads (asked, never silent) ----
echo.
echo [5/5] Optional downloads
where ollama >nul 2>&1
if errorlevel 1 (
  echo  - Ollama is not installed. For the free local brain install it from https://ollama.com/download
  echo    then run:  ollama pull qwen3:4b      ^(about 2.5 GB; use qwen3:1.7b on PCs with 8 GB RAM^)
) else (
  choice /C YN /M " - Download the local AI model qwen3:4b (about 2.5 GB) now"
  if not errorlevel 2 ollama pull qwen3:4b
)
choice /C YN /M " - Download voice models (speech recognition + English/Hindi voices, about 610 MB) now"
if not errorlevel 2 (
  pushd desktop_agent\python_agent
  call .venv\Scripts\python install_models.py --yes
  popd
)
choice /C YN /M " - Download Chromium for browser automation (about 150 MB) now"
if not errorlevel 2 call desktop_agent\python_agent\.venv\Scripts\python -m playwright install chromium

echo.
echo Setup finished.
echo   Start the server:      run_backend.bat
echo   Start JARVIS desktop:  run_desktop.bat
echo   Build the Android app: build_android.bat https://your-server-address
echo   Back up your data:     backup_db.bat
exit /b 0

:fail
echo.
echo Setup failed. Read the message above, fix it, and run setup_windows.bat again.
exit /b 1
