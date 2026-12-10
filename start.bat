@echo off
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (echo Docker Desktop is not running. Start it and run this file again. & pause & exit /b 1)
if not exist .env copy .env.example .env >nul
docker compose up -d --build --wait
if errorlevel 1 (pause & exit /b 1)
start http://localhost:8000
echo Site: http://localhost:8000
echo Operator panel: http://localhost:8000/operator
pause
