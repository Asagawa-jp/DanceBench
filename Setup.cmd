@echo off
setlocal
cd /d "%~dp0"
echo This downloads FlowHMR, Blender, MMD Tools and public motion weights into support.
echo For offline setup, see README.md.
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0setup.ps1" %*
if errorlevel 1 (
  echo Setup incomplete. Check the error above.
  pause
  exit /b 1
)
pause
