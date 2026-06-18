@echo off
set PY=C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe
set ZAVOD_CONTROL_PASSWORD=ПОМЕНЯЙ_МЕНЯ
set ZAVOD_CONTROL_SECRET=ПОМЕНЯЙ_СЛУЧАЙНОЙ_СТРОКОЙ
cd /d "%~dp0"
"%PY%" -m control.seed_niches
"%PY%" -m uvicorn control.app:app --host 127.0.0.1 --port 8766
