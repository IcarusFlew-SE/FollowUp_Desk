@echo off
rem Starts the app without a console window. Put a shortcut to this file in the Startup folder
rem (press Win+R, type shell:startup) so it starts with Windows.
cd /d "%~dp0"
start "" venv\Scripts\pythonw.exe -m followup_desk
