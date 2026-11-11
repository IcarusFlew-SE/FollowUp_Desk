@echo off
rem Demo with made-up customers. Nothing is ever sent to anyone.
cd /d "%~dp0"
start "" venv\Scripts\pythonw.exe -m followup_desk --demo
