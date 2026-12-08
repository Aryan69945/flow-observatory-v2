@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m banking.send_requests %*
