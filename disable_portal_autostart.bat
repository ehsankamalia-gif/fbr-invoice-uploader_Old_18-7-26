@echo off
setlocal

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT_PATH=%STARTUP_DIR%\EhsanTrader Customer Portal.lnk"
set "TASK_NAME=EhsanTrader Customer Portal"

if exist "%SHORTCUT_PATH%" (
    del /f /q "%SHORTCUT_PATH%"
    echo [OK] Removed Startup shortcut.
) else (
    echo [INFO] Startup shortcut was not present.
)

schtasks /Query /TN "%TASK_NAME%" >nul 2>&1
if not errorlevel 1 (
    schtasks /Delete /TN "%TASK_NAME%" /F >nul
    echo [OK] Removed scheduled task.
) else (
    echo [INFO] Scheduled task was not present.
)

echo [OK] Portal auto-start disabled.
exit /b 0
