@echo off
rem Demo with made-up customers. Nothing is ever sent to anyone, and your real settings and history are not touched.
cd /d "%~dp0"
if not exist "venv\Scripts\pythonw.exe" (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('FollowUp Desk is not set up on this PC yet.' + [Environment]::NewLine + [Environment]::NewLine + 'Double-click install.bat first, then try the demo again.', 'FollowUp Desk demo', 'OK', 'Information')"
    exit /b 1
)
start "" "venv\Scripts\pythonw.exe" -m followup_desk --demo
