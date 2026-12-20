@echo off
title MOTORGUARD Launcher
echo Starting MOTORGUARD Backend (motorguard-backend on http://localhost:8000)...
start "MOTORGUARD Backend" cmd /k "cd /d "%~dp0..\motorguard-backend" && .venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000"

timeout /t 2 /nobreak >nul

echo Starting MOTORGUARD Frontend (Vite on http://localhost:5173)...
start "MOTORGUARD Frontend" cmd /k "cd /d "%~dp0frontend" && npm.cmd run dev -- --host --port 5173"

timeout /t 3 /nobreak >nul
start "" http://localhost:5173
