@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not defined FLOWHMR_HOME set "FLOWHMR_HOME=%~dp0support\Flow\FlowHMR"
if not exist "%FLOWHMR_HOME%\runtime\python.exe" (
 echo Run Setup.cmd first.
 exit /b 1
)
if "%~1"=="" (
 "%FLOWHMR_HOME%\runtime\python.exe" -B app.py
) else (
 "%FLOWHMR_HOME%\runtime\python.exe" -B dance.py %*
)
exit /b %ERRORLEVEL%
