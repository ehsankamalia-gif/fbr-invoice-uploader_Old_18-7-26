@echo off
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Customer portal virtual environment is missing.
    echo Create it with:
    echo   python -m venv venv
    echo   venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)
call venv\Scripts\activate
echo.
echo Waitress live server
echo Local:  http://127.0.0.1:8000
echo Extra hosts: set PORTAL_* in .env (not in source)
echo (Windows Firewall must allow inbound TCP 8000)
echo.
python -m waitress --listen=0.0.0.0:8000 --threads=6 --channel-timeout=120 customer_portal.wsgi:application
pause
