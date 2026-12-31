@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 launcher.py %*
) else (
  python launcher.py %*
)
set "RESULT=%errorlevel%"
if "%~1"=="" pause
exit /b %RESULT%
