@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo  Update live website (Office PC)
echo  Database is backed up first. Git never
echo  touches MySQL records or .env files.
echo ========================================
echo.

if not exist "customer_portal\venv\Scripts\python.exe" (
    echo [ERROR] customer_portal\venv is missing.
    pause
    exit /b 1
)

echo [1/6] Backing up database...
customer_portal\venv\Scripts\python.exe customer_portal\backup_mysql.py
if errorlevel 1 (
    echo.
    echo [ERROR] Backup failed. Live site was NOT updated.
    pause
    exit /b 1
)
echo.

echo [2/6] Downloading code from GitHub (master)...
git pull origin master
if errorlevel 1 (
    echo.
    echo [ERROR] git pull failed. Resolve this in SourceTree, then run update_live.bat again.
    echo Database was not changed.
    pause
    exit /b 1
)
echo.

echo [3/6] Installing Python packages...
customer_portal\venv\Scripts\python.exe -m pip install -r customer_portal\requirements.txt
if errorlevel 1 (
    echo.
    echo [ERROR] pip install failed. Live site was not restarted.
    pause
    exit /b 1
)
echo.

echo [4/6] Applying Django migrations (portal tables only)...
cd customer_portal
venv\Scripts\python.exe manage.py migrate --noinput
if errorlevel 1 (
    echo.
    echo [ERROR] migrate failed. Restore from customer_portal\mysql_backups if needed.
    cd /d "%~dp0"
    pause
    exit /b 1
)
echo Collecting static files for Waitress/WhiteNoise...
venv\Scripts\python.exe manage.py collectstatic --noinput
if errorlevel 1 (
    echo [WARN] collectstatic failed. WhiteNoise can still serve files from static\.
)
cd /d "%~dp0"
echo.

echo [5/6] Restarting Waitress...
call customer_portal\stop_portal.bat
timeout /t 2 /nobreak >nul
echo.

echo [6/6] Starting Waitress...
start "EhsanTrader Portal" /MIN "%~dp0customer_portal\start_portal_live.bat"
echo Waitress is starting in a minimized window.
echo.
echo ========================================
echo  Live update finished.
echo  Local:  http://127.0.0.1:8000
echo  Admin:  http://127.0.0.1:8000/custom-admin/
echo  Backups: customer_portal\mysql_backups
echo ========================================
echo.
pause
