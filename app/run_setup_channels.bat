@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONPATH=%cd%
"C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" "%cd%\photo\setup_channels.py"
echo.
echo ==== setup done ====
pause
