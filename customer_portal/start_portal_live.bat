@echo off
setlocal
cd /d "%~dp0"

if not exist "logs" mkdir logs
echo.>> "logs\portal.log"
echo ===== %date% %time% start_portal_live =====>> "logs\portal.log"

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] customer_portal\venv is missing.>> "logs\portal.log"
    echo Customer portal virtual environment is missing.
    echo Create it with:
    echo   cd customer_portal
    echo   python -m venv venv
    echo   venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul
if not errorlevel 1 (
    echo [INFO] Port 8000 already in use - portal is already running.>> "logs\portal.log"
    echo Portal already running on port 8000.
    exit /b 0
)

echo Waiting for MySQL on port 3306...>> "logs\portal.log"
venv\Scripts\python.exe wait_for_mysql.py >> "logs\portal.log" 2>&1

echo Starting Waitress on 0.0.0.0:8000>> "logs\portal.log"
venv\Scripts\python.exe -m waitress --listen=0.0.0.0:8000 --threads=6 --channel-timeout=120 customer_portal.wsgi:application >> "logs\portal.log" 2>&1
echo Django process exited %errorlevel% at %date% %time%>> "logs\portal.log"
exit /b %errorlevel%
