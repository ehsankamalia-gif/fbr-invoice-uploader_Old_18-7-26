@echo off
setlocal
cd /d "%~dp0"

set "ROOT_DIR=%~dp0"
set "VBS_PATH=%ROOT_DIR%customer_portal\start_portal_silent.vbs"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT_PATH=%STARTUP_DIR%\EhsanTrader Customer Portal.lnk"
set "TASK_NAME=EhsanTrader Customer Portal"

if not exist "%VBS_PATH%" (
    echo [ERROR] Missing %VBS_PATH%
    exit /b 1
)

if not exist "%ROOT_DIR%customer_portal\venv\Scripts\python.exe" (
    echo [ERROR] customer_portal\venv is missing.
    echo Create it, then run this script again.
    exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command ^
  "$shell = New-Object -ComObject WScript.Shell; " ^
  "$shortcut = $shell.CreateShortcut('%SHORTCUT_PATH%'); " ^
  "$shortcut.TargetPath = 'wscript.exe'; " ^
  "$shortcut.Arguments = '""%VBS_PATH%""'; " ^
  "$shortcut.WorkingDirectory = '%ROOT_DIR%customer_portal'; " ^
  "$shortcut.IconLocation = '%SystemRoot%\System32\SHELL32.dll,13'; " ^
  "$shortcut.Description = 'Auto-start EhsanTrader customer portal at Windows sign-in'; " ^
  "$shortcut.Save()"

if errorlevel 1 (
    echo [ERROR] Failed to create Startup shortcut.
    exit /b 1
)

schtasks /Create /TN "%TASK_NAME%" /TR "wscript.exe \"%VBS_PATH%\"" /SC ONLOGON /DELAY 0001:00 /RL LIMITED /F >nul
if errorlevel 1 (
    echo [WARN] Scheduled task was not created. Startup shortcut is still in place.
) else (
    echo [OK] Scheduled task: %TASK_NAME%
)

echo [OK] Auto-start enabled.
echo [OK] Django will start about 1-2 minutes after you sign in to Windows.
echo [INFO] Shortcut: %SHORTCUT_PATH%
echo [INFO] Site: http://127.0.0.1:8000
echo [INFO] Admin: http://127.0.0.1:8000/custom-admin/
exit /b 0
