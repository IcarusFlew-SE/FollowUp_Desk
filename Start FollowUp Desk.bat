@echo off
rem Opens FollowUp Desk (no console window). The desktop and Windows Startup shortcuts made by install.bat point here.
cd /d "%~dp0"
if not exist "venv\Scripts\pythonw.exe" (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('FollowUp Desk is not set up on this PC yet.' + [Environment]::NewLine + [Environment]::NewLine + 'Open the FollowUp Desk folder and double-click install.bat first.', 'FollowUp Desk', 'OK', 'Information')"
    exit /b 1
)
start "" "venv\Scripts\pythonw.exe" -m followup_desk
