@echo off
setlocal
title FollowUp Desk - Setup
rem One-time setup. Safe to run again: it repairs or updates the installation and never touches your
rem customer file, your settings file or the app's send history.
cd /d "%~dp0"
set "APPDIR=%~dp0"

echo.
echo  ============================================================
echo    FollowUp Desk - Setup
echo  ============================================================
echo.

echo  [1 of 5] Checking Python...
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo.
    echo  PROBLEM: Python 3.11 or newer was not found on this PC.
    echo  FIX:     Install Python from https://www.python.org/downloads/
    echo           On the first screen tick "Add python.exe to PATH", then run this setup again.
    goto :failed
)
for /f "delims=" %%v in ('%PY% -c "import platform; print(platform.python_version())"') do echo           Found Python %%v. OK.

echo  [2 of 5] Checking Microsoft Edge...
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    echo           Found. OK.
) else if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    echo           Found. OK.
) else (
    echo           WARNING: Microsoft Edge was not found. The app needs Edge to send WhatsApp messages.
    echo           Install Edge from https://www.microsoft.com/edge before using the app.
)

echo  [3 of 5] Preparing the app's private Python folder (venv)...
rem A venv copied from another PC (for example on a USB drive) points at that PC's Python: rebuild it.
if exist "venv\Scripts\python.exe" venv\Scripts\python.exe -c "" >nul 2>&1 || rmdir /s /q venv
if not exist "venv\Scripts\python.exe" (
    if exist venv rmdir /s /q venv
    %PY% -m venv venv
    if errorlevel 1 (
        echo.
        echo  PROBLEM: The app's Python folder could not be created.
        echo  FIX:     Make sure this folder is not read-only, then run this setup again.
        goto :failed
    )
)
echo           OK.

echo  [4 of 5] Downloading the app's components (needs internet, about 1 minute)...
venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo.
    echo  PROBLEM: The components could not be downloaded.
    echo  FIX:     Check the internet connection, then run this setup again.
    goto :failed
)
echo           OK.

echo  [5 of 5] Creating shortcuts...
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\FollowUp Desk.lnk'); $s.TargetPath=$env:APPDIR+'Start FollowUp Desk.bat'; $s.WorkingDirectory=$env:APPDIR; $s.WindowStyle=7; $s.Description='FollowUp Desk'; $s.Save()" && echo           Desktop shortcut "FollowUp Desk" created.

echo.
echo  Should FollowUp Desk open by itself every time Windows starts?
echo  Choose Y on the shop PC, so messages go out without anyone opening the app.
echo  Choose N if you are only trying it out on your own computer.
choice /c YN /n /m "  Start with Windows? [Y/N] "
if errorlevel 2 (
    if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FollowUp Desk.lnk" del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FollowUp Desk.lnk"
    echo           OK, it will NOT start with Windows. Run this setup again to change that.
) else (
    powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\FollowUp Desk.lnk'); $s.TargetPath=$env:APPDIR+'Start FollowUp Desk.bat'; $s.WorkingDirectory=$env:APPDIR; $s.WindowStyle=7; $s.Save()" && echo           OK, it will start with Windows.
)

echo.
echo  ============================================================
echo    Setup finished.
echo  ============================================================
echo    Next: double-click "Try Demo.bat" to see how it works (nothing is sent),
echo          then open "FollowUp Desk" from the desktop.
echo    Full instructions: docs\GUIDE.md
echo.
pause
exit /b 0

:failed
echo.
echo  Setup did NOT finish. Nothing was changed on this PC apart from the app folder.
echo.
pause
exit /b 1
