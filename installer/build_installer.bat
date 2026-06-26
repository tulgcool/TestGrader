@echo off
REM Double-click helper: builds the TestGrader Windows installer.
REM Runs the PowerShell pipeline (PyInstaller -> WebView2 -> Inno Setup).
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_installer.ps1" %*
echo.
pause
