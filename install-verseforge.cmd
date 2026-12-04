@echo off
chcp 65001 >nul
setlocal
echo Installing the VERSEFORGE terminal command...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-verseforge-cli.ps1"
set "INSTALL_EXIT=%ERRORLEVEL%"
if not "%INSTALL_EXIT%"=="0" (
  echo Installation failed. Check the message above. Python 3.11+ is required.
) else (
  echo Done. Open a NEW terminal and run: verseforge
)
if /i not "%~1"=="--no-pause" pause
exit /b %INSTALL_EXIT%
