@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONPATH=%cd%
echo --- Раскладываю значения из ЗАПОЛНИ_ТУТ.txt в конфиг ---
"C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" "%cd%\photo\apply_channels.py"
echo.
echo --- Настраиваю каналы (аватарки, названия, описания) ---
"C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" "%cd%\photo\setup_channels.py"
echo.
echo ==== done ====
pause
