@echo off
setlocal
cd /d "%~dp0"
where pwsh.exe >nul 2>nul
if errorlevel 1 (
    echo PowerShell 7 is required. Install it and reopen this launcher.
    echo See docs\DEMO.md for host preparation.
    pause
    exit /b 1
)
if not exist "%~dp0secrets\demo-host.json" (
    echo Demo host configuration is missing: secrets\demo-host.json
    echo Follow docs\DEMO.md before starting the hosted demo.
    pause
    exit /b 1
)
echo Starting the hosted BRON demo. Keep this window open until the checks finish.
echo.
pwsh.exe -NoLogo -NoProfile -File "%~dp0scripts\Start-Demo.ps1"
set "demoExitCode=%ERRORLEVEL%"
echo.
if not "%demoExitCode%"=="0" (
    echo Demo startup did not complete. Read the error above.
    echo See docs\DEMO.md and var\logs for recovery details.
) else (
    echo Startup checks completed. Sign in and verify a question and cited source.
)
pause
exit /b %demoExitCode%
