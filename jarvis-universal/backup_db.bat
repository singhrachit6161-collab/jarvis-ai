@echo off
rem Back up the JARVIS database to backups\  (or restore one).
rem   backup_db.bat                     - new backup, keeps the newest 14
rem   backup_db.bat restore FILE.dump   - replace the database with a backup (stop run_backend.bat first)
rem Schedule a daily backup:  schtasks /Create /SC DAILY /ST 21:00 /TN "JARVIS backup" /TR "\"%~f0\""
setlocal
cd /d "%~dp0"
if not exist backend\fastapi\.venv\Scripts\python.exe (
  echo Run setup_windows.bat first.
  exit /b 1
)
if /I "%~1"=="restore" (
  if "%~2"=="" (
    echo Usage: backup_db.bat restore backups\jarvis-YYYYMMDD-HHMMSS.dump
    exit /b 1
  )
  backend\fastapi\.venv\Scripts\python scripts\backup_db.py --restore "%~2"
) else (
  backend\fastapi\.venv\Scripts\python scripts\backup_db.py --keep 14
)
exit /b %errorlevel%
