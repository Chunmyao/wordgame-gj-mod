@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" "http://127.0.0.1:8782"
"..\gamejack-protocol\.venv\Scripts\python.exe" "wordgame_spectator_web.py" --sample --port 8782
pause
