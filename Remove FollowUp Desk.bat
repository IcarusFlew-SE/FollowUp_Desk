@echo off
setlocal
title FollowUp Desk - Remove
rem Removes the shortcuts so the app no longer starts with Windows. Asks before deleting anything else.
rem Your customer file and FollowUp Settings.xlsx are never deleted.
cd /d "%~dp0"
echo.
echo  This removes the FollowUp Desk shortcuts, so the app no longer opens by itself.
echo  Your customer file and FollowUp Settings.xlsx are NOT touched.
echo  Close FollowUp Desk first if it is open.
echo.
choice /c YN /n /m "  Remove the shortcuts now? [Y/N] "
if errorlevel 2 goto :done

if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FollowUp Desk.lnk" del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FollowUp Desk.lnk"
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop')+'\FollowUp Desk.lnk'; if (Test-Path $d) { Remove-Item $d }"
echo           Shortcuts removed. FollowUp Desk will no longer start with Windows.

echo.
echo  The app also keeps its own memory on this PC: what was sent (state.db), the WhatsApp login and the log.
echo  ON THE SHOP PC, KEEP IT: without it the app forgets who already received a message.
echo  Delete it only when testing on your own computer, or when the app is no longer used.
echo.
set "ANSWER=keep"
set /p "ANSWER=  To delete the app's memory and WhatsApp login, type DELETE. To keep them, just press Enter: "
if not "%ANSWER:"=%"=="DELETE" goto :kept
rmdir /s /q "%LOCALAPPDATA%\FollowUpDesk"
echo           Deleted. On the phone, also remove this PC under WhatsApp, Linked devices.
goto :done
:kept
echo           Kept, in %LOCALAPPDATA%\FollowUpDesk

:done
echo.
echo  To remove the app completely, delete this folder after closing this window.
echo.
pause
