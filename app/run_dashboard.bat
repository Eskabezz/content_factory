@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONPATH=%cd%
start "" http://127.0.0.1:8765
"C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" "%cd%\photo\dashboard_web.py"
pause
