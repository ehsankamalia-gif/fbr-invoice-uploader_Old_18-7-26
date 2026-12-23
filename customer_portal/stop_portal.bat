@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo Stopping process listening on port 8000...
set "KILLED=0"
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":8000 .*LISTENING"') do (
    if not "%%P"=="0" (
        taskkill /PID %%P /F >nul 2>&1
        if not errorlevel 1 (
            echo Stopped PID %%P
            set "KILLED=1"
        )
    )
)

if "!KILLED!"=="0" (
    echo No listener on port 8000.
)
exit /b 0
