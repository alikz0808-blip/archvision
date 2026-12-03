@echo off
rem ArchVision AI: build the frontend and start the API on http://127.0.0.1:8000
cd /d "%~dp0frontend"
call npm.cmd run build || exit /b 1
cd /d "%~dp0backend"
echo.
echo ArchVision AI: http://127.0.0.1:8000
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
