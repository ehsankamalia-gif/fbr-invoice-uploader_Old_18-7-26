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
python manage.py runserver 127.0.0.1:8000
pause
