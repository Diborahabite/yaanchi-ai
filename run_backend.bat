@echo off
title Yanchi AI - Backend Server (port 8000)
echo.
echo ============================================================
echo  Yanchi AI Backend - Ethiopian Labour Proclamation 1156/2019
echo  Web App     : http://localhost:8000/app
echo  Audio Test  : http://localhost:8000/test-audio
echo  API Docs    : http://localhost:8000/docs
echo  Health      : http://localhost:8000/api/v1/health
echo ============================================================
echo.

cd /d "%~dp0"

REM Check if venv exists
if not exist "backend\venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found at backend\venv\
    echo Run:  cd backend ^&^& python -m venv venv ^&^& venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

REM Kill anything already on port 8000
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000 "') do (
    taskkill /PID %%a /F >nul 2>&1
)

echo Starting FastAPI server...
echo (Press Ctrl+C to stop)
echo.

backend\venv\Scripts\python.exe backend\main.py

echo.
echo Server stopped. Press any key to exit.
pause
