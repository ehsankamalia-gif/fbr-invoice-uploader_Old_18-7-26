@echo off
chcp 65001 >nul
echo ========================================
echo   Starting Waitress live server
echo ========================================
echo.

cd /d "%~dp0"
call venv\Scripts\activate

echo Current directory: %cd%
echo.
echo Checking Python installation...
python --version
if errorlevel 1 (
    echo ERROR: Python not found! Make sure Python is installed and in PATH.
    pause
    exit /b 1
)
echo.

echo Running Django system checks first...
python manage.py check
if errorlevel 1 (
    echo.
    echo ERROR: Django system checks failed! Please check the errors above.
    pause
    exit /b 1
)
echo.
echo Django system checks passed!
echo.
echo ========================================
echo Starting Waitress on all interfaces (port 8000)
echo   Local:  http://127.0.0.1:8000
echo   Remote: http://100.65.124.111:8000
echo   Public: http://223.123.76.14:8000
echo Press Ctrl+C to stop the server
echo ========================================
echo.

python -m waitress --listen=0.0.0.0:8000 --threads=6 --channel-timeout=120 customer_portal.wsgi:application

pause
