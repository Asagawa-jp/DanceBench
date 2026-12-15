@echo off
setlocal
cd /d "%~dp0"
if not defined FLOWHMR_HOME set "FLOWHMR_HOME=%~dp0support\Flow\FlowHMR"
if not exist "%FLOWHMR_HOME%\runtime\python.exe" (
  echo Choose the FlowHMR-Windows folder containing runtime and run_v2m_demo_generation.py
  set /p "FLOWHMR_HOME=Folder: "
)
set "FLOWHMR_HOME=%FLOWHMR_HOME:"=%"
if not exist "%FLOWHMR_HOME%\runtime\python.exe" (
  echo FlowHMR runtime not found. See README.md
  pause
  exit /b 1
)
"%FLOWHMR_HOME%\runtime\python.exe" -B studio.py
if errorlevel 1 pause
