@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
echo Installing VERSEFORGE from this checkout...
echo Repository: https://github.com/ChenJiasen-123/VERSEFORGE
if not exist "%~dp0scripts\install-verseforge-cli.ps1" (
  echo Installation failed. Extract the complete repository and run this file again.
  if /i not "%~1"=="--no-pause" pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-verseforge-cli.ps1"
set "INSTALL_EXIT=%ERRORLEVEL%"
if not "%INSTALL_EXIT%"=="0" (
  echo Installation failed. Check the message above. Python 3.11+ is required.
) else (
  echo Done. Open a NEW terminal and run: verseforge
)
if /i not "%~1"=="--no-pause" pause
exit /b %INSTALL_EXIT%
