@echo off
rem One-time setup on the client's PC. Requires Python 3.11+ from python.org (tick "Add to PATH").
cd /d "%~dp0"
py -3 --version >nul 2>&1 || (echo Python 3 was not found. Install it from python.org first. & pause & exit /b 1)
if not exist venv py -3 -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt || (echo Install failed. & pause & exit /b 1)
rem Start automatically when Windows starts, so scheduled messages go out without anyone opening the app.
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\FollowUp Desk.lnk'); $s.TargetPath='%~dp0Start FollowUp Desk.bat'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.Save()"
echo.
echo Setup finished. FollowUp Desk will now start by itself when Windows starts. Start the app with "Start FollowUp Desk.bat".
pause
