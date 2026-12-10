@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
docker compose up -d --build --wait
if errorlevel 1 (pause & exit /b 1)
start http://localhost:8000
echo Operator panel: http://localhost:8000/operator
pause
